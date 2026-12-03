#!/usr/bin/env python3
"""Conservative, evidence-linked metadata extraction for scientific PDFs."""
from __future__ import annotations

import re
from collections import Counter

ABSTRACT = re.compile(r"^(?:abstract|摘要)(?=$|\s|[:：.\-–—])\s*[:：.\-–—]?\s*(.*)$", re.I)
KEYWORDS = re.compile(r"^(?:key\s*words?|index terms|关键词|关键字)\s*[:：.\-–—]?\s*(.*)$", re.I)
AUTHOR = re.compile(r"^(?:authors?|作者)\s*[:：]\s*(.+)$", re.I)
VENUE = re.compile(r"^(?:journal|conference|published in|期刊|会议)\s*[:：]\s*(.+)$", re.I)
STOP = re.compile(r"^(?:(?:\d+(?:\.\d+)*|[IVX]+)[.)]?\s+)?(?:introduction|background|related work|literature review|methods?|materials and methods|methodology|results|discussion|conclusions?|references|引言|绪论|研究背景|研究方法|方法|结果|讨论|结论|参考文献)\s*[:：.]?$", re.I)
AFFILIATION = re.compile(r"(?:university|institute|department|laborator|school of|faculty|college|@|orcid|https?://|copyright|received|accepted|correspond|affiliation|大学|学院|研究所|实验室|通讯作者)", re.I)
GENERIC = re.compile(r"^(?:untitled|unknown|microsoft word.*|document\d*|anonymous|none|admin|user|author|administrator|\d+|arxiv.*|.*\.pdf)$", re.I)
NAME = re.compile(r"^(?:[A-ZÀ-ÖØ-Þ][\w’'\-]*\.?)(?:\s+(?:(?:de|van|von|da|del|di|al)\s+)?[A-ZÀ-ÖØ-Þ][\w’'\-]*\.?){1,4}$")


def tidy(s):
    return re.sub(r"\s+", " ", s).strip()


def split_authors(s, explicit=False):
    s = re.sub(r"[¹²³⁴⁵⁶⁷⁸⁹⁰*†‡]+", "", s)
    s = re.sub(r"(?<=[A-Za-z\u4e00-\u9fff])\d+(?=\s*[,;，；、]|\s|$)", "", s)
    parts = [tidy(x) for x in re.split(r"\s*(?:[,;，；、]|\band\b|&|\s{2,})\s*", s) if tidy(x)]
    if not parts or AFFILIATION.search(s) or len(s) > 250:
        return []
    if explicit or all(NAME.fullmatch(p) or re.fullmatch(r"[\u4e00-\u9fff]{2,4}", p) for p in parts):
        return parts
    return []


def usable(s):
    return isinstance(s, str) and bool(s.strip()) and not GENERIC.fullmatch(s.strip())


def extract_from_document(pages, raw, warnings):
    """Return only detected candidates; missing fields are null or empty arrays."""
    out = {"title": None, "authors": [], "abstract": None, "keywords": [], "venue": None}
    evidence = {k: [] for k in out}
    def note(code, message, page=None):
        warnings.append({"code": code, "message": message, "page": page})
    def add(key, value, source, rows=()):
        out[key] = value
        if rows:
            grouped = {}
            for p, l in rows:
                grouped.setdefault(p, []).append(l["line"])
            evidence[key].extend({"source": source, "page": p, "lines": ids} for p, ids in grouped.items())
        else:
            evidence[key].append({"source": source, "page": None, "lines": []})
    first = [(p["page"], l) for p in pages[:2] for l in p["lines"]]
    page1 = [(p, l) for p, l in first if p == 1]
    # First-page title: largest nearby lines before abstract / body headings.
    front = []
    for p, l in page1:
        t = l["text"]
        if ABSTRACT.match(t) or STOP.match(t) or KEYWORDS.match(t):
            break
        front.append((p, l))
    sizes = Counter(l["size"] for _, l in first if len(l["text"]) >= 35)
    body = sizes.most_common(1)[0][0] if sizes else 10
    candidates = [(p, l) for p, l in front[:30] if len(l["text"]) >= 5 and not AFFILIATION.search(l["text"])
                  and not AUTHOR.match(l["text"]) and not VENUE.match(l["text"])
                  and not re.match(r"^(?:doi|arxiv|preprint|vol\.|proceedings of)\b", l["text"], re.I)]
    title_rows = []
    if candidates:
        max_size = max(l["size"] for _, l in candidates)
        if max_size >= body + 1.5 or max_size >= 15:
            for p, l in candidates:
                if l["size"] >= max_size - .5:
                    if title_rows and l["line"] != title_rows[-1][1]["line"] + 1:
                        break
                    if title_rows and l["bbox"][1] - title_rows[-1][1]["bbox"][3] > max_size * 1.2:
                        break
                    title_rows.append((p, l))
            if title_rows:
                add("title", tidy(" ".join(l["text"] for _, l in title_rows)), "first_page_typography", title_rows)
    embedded_title = tidy(raw.get("title") or "")
    if not out["title"] and usable(embedded_title):
        add("title", embedded_title, "embedded_pdf_metadata")
        note("TITLE_METADATA_ONLY", "Title comes from embedded PDF metadata; verify against visible paper.")
    elif out["title"] and usable(embedded_title) and out["title"].casefold() != embedded_title.casefold():
        note("TITLE_METADATA_CONFLICT", "Visible title candidate differs from embedded PDF metadata; verify.", 1)
    # Explicit author and venue labels have priority. No journal inference from publisher or DOI.
    for p, l in front:
        t = l["text"]
        m = AUTHOR.match(t)
        if m and not out["authors"]:
            names = split_authors(m.group(1), True)
            if names:
                add("authors", names, "explicit_author_label", [(p, l)])
        v = VENUE.match(t)
        if v and not out["venue"]:
            add("venue", tidy(v.group(1)), "explicit_venue_label", [(p, l)])
    if not out["authors"] and title_rows:
        rows, names = [], []
        end = title_rows[-1][1]["line"]
        for p, l in front:
            if not end < l["line"] <= end + 6:
                continue
            if AFFILIATION.search(l["text"]) or VENUE.match(l["text"]):
                break
            found = split_authors(l["text"])
            if found:
                rows.append((p, l)); names.extend(found)
            elif rows:
                break
        if names:
            add("authors", names, "first_page_name_heuristic", rows)
            note("AUTHORS_HEURISTIC", "Author candidates inferred from first-page name patterns; verify order and completeness.", 1)
    if not out["authors"] and usable(raw.get("author")):
        names = split_authors(raw["author"], True)
        if names:
            add("authors", names, "embedded_pdf_metadata")
            note("AUTHORS_METADATA_ONLY", "Authors come from embedded PDF metadata; verify against paper.")
    # Abstract can span two pages. Inline and standalone headings are supported.
    for idx, (p, l) in enumerate(first):
        m = ABSTRACT.match(l["text"])
        if not m:
            continue
        rows, parts = [(p, l)], [m.group(1)] if m.group(1) else []
        stopped = False
        for pp, ll in first[idx + 1:]:
            t = ll["text"]
            numbered = re.match(r"^(?:\d+(?:\.\d+)*|[IVX]+)[.)]?\s+\D", t)
            if KEYWORDS.match(t) or STOP.match(t) or (numbered and ll["bold"]) or VENUE.match(t):
                stopped = True; break
            if re.fullmatch(r"\d+", t):
                continue
            rows.append((pp, ll)); parts.append(t)
            if sum(map(len, parts)) > 8000:
                break
        if parts:
            add("abstract", tidy(" ".join(parts)), "abstract_heading", rows)
            if not stopped:
                note("ABSTRACT_BOUNDARY_UNCERTAIN", "No clear end marker detected within first two pages; verify abstract boundary.", p)
        break
    for idx, (p, l) in enumerate(first):
        m = KEYWORDS.match(l["text"])
        if not m:
            continue
        value = m.group(1)
        rows = [(p, l)]
        if not value and idx + 1 < len(first):
            pp, ll = first[idx + 1]
            if not STOP.match(ll["text"]) and not ll["bold"] and pp == p:
                value = ll["text"]; rows.append((pp, ll))
        if value:
            vals = [tidy(v).rstrip(".") for v in re.split(r"[,;，；、]", value) if tidy(v)]
            add("keywords", vals, "keyword_heading", rows)
        break
    for key, value in out.items():
        if not value:
            note("MISSING_" + key.upper(), f"Could not reliably detect {key}; do not invent missing information.")
    return {**out, "metadata_evidence": evidence}


def extract_metadata(path):
    """Python API, returns the same fields as the metadata CLI."""
    if __package__:
        from .extract_pdf import collect_document, SCHEMA_VERSION
    else:
        from extract_pdf import collect_document, SCHEMA_VERSION
    from pathlib import Path
    pages, raw, _, warnings = collect_document(path)
    result = extract_from_document(pages, raw, warnings)
    status = "no_text" if not any(p["text"].strip() for p in pages) else "partial" if any(p["status"] != "ok" for p in pages) else "ok"
    return {"schema_version": SCHEMA_VERSION, "source_file": Path(path).name, "status": status,
            **result, "page_numbers": [p["page"] for p in pages], "pdf_metadata": raw, "extraction_warnings": warnings}


if __name__ == "__main__":
    if __package__:
        from .extract_pdf import run_cli
    else:
        from extract_pdf import run_cli
    raise SystemExit(run_cli(metadata_only=True))
