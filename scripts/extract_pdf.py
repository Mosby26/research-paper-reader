#!/usr/bin/env python3
"""PDF -> structured JSON for Research Reader Skill. Python 3.10+."""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

import pymupdf

if __package__:
    from .extract_metadata import extract_from_document
else:
    from extract_metadata import extract_from_document

SCHEMA_VERSION = "1.0.0"


class PDFError(Exception):
    """Expected input or document failure with a stable code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def warn(warnings, code, message, page=None):
    warnings.append({"code": code, "message": message, "page": page})


def clean(text):
    # Do not dehyphenate or normalize mathematical symbols: preserve evidence.
    return re.sub(r"[\t\u00a0 ]+", " ", text).strip()


def page_lines(page):
    """Extract lines and typography without loading embedded image bytes."""
    data = page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)
    lines = []
    for block in data["blocks"]:
        if block["type"] != 0:
            continue
        for line in block["lines"]:
            spans = line["spans"]
            text = clean("".join(s["text"] for s in spans))
            if not text:
                continue
            lines.append({"text": text, "bbox": [round(x, 2) for x in line["bbox"]],
                          "size": round(max(s["size"] for s in spans), 2),
                          "bold": any(s["flags"] & 16 for s in spans),
                          "direction": list(line["dir"])})
    return lines


def reading_order(lines, width):
    """Conservative two-column heuristic; spanning lines delimit column bands."""
    mid = width / 2
    def left(l): return l["bbox"][0] < mid - width * .12 and l["bbox"][2] <= mid + 2
    def right(l): return l["bbox"][0] >= mid - 2 and l["bbox"][0] < width * .72
    def key(l): return (round(l["bbox"][1] / 3), l["bbox"][0])
    L, R = [l for l in lines if left(l)], [l for l in lines if right(l)]
    if len(L) < 4 or len(R) < 4:
        return sorted(lines, key=key), "top_to_bottom"
    overlap = min(max(l["bbox"][3] for l in L), max(l["bbox"][3] for l in R)) - max(min(l["bbox"][1] for l in L), min(l["bbox"][1] for l in R))
    if overlap < 40:
        return sorted(lines, key=key), "top_to_bottom"
    ordered, band = [], []
    def flush():
        ordered.extend(sorted([l for l in band if left(l)], key=key))
        ordered.extend(sorted([l for l in band if right(l) and not left(l)], key=key))
        band.clear()
    ordered_input = sorted(lines, key=key)
    for index, l in enumerate(ordered_input):
        # A left-aligned heading immediately above a full-width paragraph may
        # begin a new spanning section after both columns have finished.
        if band and (left(l) or right(l)) and index + 1 < len(ordered_input):
            nxt = ordered_input[index + 1]
            previous_other = [x for x in band if (right(x) if left(l) else left(x))]
            if (l["bold"] and not left(nxt) and not right(nxt)
                    and 0 <= nxt["bbox"][1] - l["bbox"][3] <= 30
                    and previous_other and l["bbox"][1] - max(x["bbox"][3] for x in previous_other) > 35):
                flush()
        if left(l) or right(l):
            band.append(l)
        else:
            flush()
            ordered.append(l)
    flush()
    return ordered, "two_column_heuristic"


def collect_document(path):
    """Read pages, preserve original extraction, and attach stable physical page indices."""
    path = Path(path)
    if not path.is_file():
        raise PDFError("FILE_NOT_FOUND", f"Input file not found: {path}")
    try:
        doc = pymupdf.open(path)
    except Exception as e:
        raise PDFError("PDF_OPEN_FAILED", f"Cannot open document: {e}") from e
    warnings, pages = [], []
    with doc:
        if not doc.is_pdf:
            raise PDFError("NOT_PDF", "Input is not a PDF document.")
        if doc.needs_pass:
            raise PDFError("PASSWORD_REQUIRED", "Encrypted PDF requires a password; decrypt locally first.")
        if doc.page_count == 0:
            raise PDFError("EMPTY_DOCUMENT", "PDF has no pages.")
        if doc.is_repaired:
            warn(warnings, "PDF_REPAIRED", "MuPDF repaired the document; verify extraction against original.")
        try:
            metadata = dict(doc.metadata or {})
            outline = [{"level": a, "title": b, "page": c if c > 0 else None} for a, b, c in doc.get_toc()]
        except Exception as e:
            metadata, outline = {}, []
            warn(warnings, "DOCUMENT_INFO_FAILED", str(e))
        for i in range(doc.page_count):
            n = i + 1
            item = {"page": n, "page_label": None, "text": "", "raw_text": "", "lines": [], "layout": "unknown", "status": "ok"}
            try:
                page = doc[i]
                item["page_label"] = page.get_label() or None
                item["raw_text"] = page.get_text("text", sort=False)
                lines, layout = reading_order(page_lines(page), page.rect.width)
                item["layout"] = layout
                if layout == "two_column_heuristic":
                    warn(warnings, "COLUMN_ORDER_HEURISTIC", "Two-column reading order inferred; verify complex layouts.", n)
                if page.rotation or any(abs(l["direction"][1]) > .1 for l in lines):
                    warn(warnings, "ROTATED_TEXT", "Rotated page or text may affect reading order.", n)
                for j, line in enumerate(lines, 1):
                    line["line"] = j
                item["lines"] = lines
                item["text"] = "\n".join(l["text"] for l in lines)
                if not item["text"].strip():
                    item["status"] = "no_text"
                    warn(warnings, "NO_TEXT_PAGE", "No searchable text; page may be blank or scanned. OCR not performed.", n)
                elif len(item["text"].strip()) < 40:
                    warn(warnings, "SPARSE_TEXT", "Very little extracted text; check figures or scanned content.", n)
                if "\ufffd" in item["text"] or "\x00" in item["text"]:
                    warn(warnings, "ENCODING_SUSPECT", "Replacement or null characters detected.", n)
            except Exception as e:
                item["status"] = "error"
                warn(warnings, "PAGE_EXTRACTION_FAILED", str(e), n)
            pages.append(item)
    return pages, metadata, outline, warnings


# Recognize common scientific headings, not arbitrary short lines.
KNOWN = re.compile(r"^(?:abstract|summary|introduction|background|related work|literature review|materials and methods|methods? and materials|methodology|methods?|proposed (?:method|approach|framework)|system (?:design|model)|experimental (?:setup|results|evaluation|design)|experiments?|evaluation|results(?: and discussion)?|discussion|conclusions?(?: and future work)?|future work|limitations?|acknowledg(?:e)?ments?|references|bibliography|appendix(?:\s+[A-Z])?|supplementary materials?|摘要|引言|绪论|相关工作|研究背景|研究方法|材料与方法|方法|实验(?:设计|结果|分析)?|结果(?:与讨论)?|讨论|结论(?:与展望)?|局限性|参考文献|致谢|附录)$", re.I)
NUMBERED = re.compile(r"^((?:\d{1,2}(?:\.\d{1,2})*|[IVX]{1,6})[.)]?)\s+(.+)$")
CHINESE_NUMBERED = re.compile(r"^[一二三四五六七八九十]+[、.]\s*(.+)$")


def heading(line, body_size, outline_titles):
    t = line["text"].strip().rstrip(":：")
    if len(t) > 120 or len(t.split()) > 15:
        return None
    m = NUMBERED.match(t)
    cn = CHINESE_NUMBERED.match(t)
    name = m.group(2) if m else cn.group(1) if cn else t
    styled = line["bold"] or line["size"] > body_size + .7
    if t.casefold() in outline_titles or name.casefold() in outline_titles:
        return (len(m.group(1).rstrip(".)").split(".")) if m else 1, "outline_match")
    if KNOWN.fullmatch(name):
        return (len(m.group(1).rstrip(".)").split(".")) if m else 1, "known_heading")
    if (m or cn) and styled and not re.search(r"[.!?。；;]$", name) and re.search(r"[A-Za-z\u4e00-\u9fff]", name):
        return (len(m.group(1).rstrip(".)").split(".")) if m else 1, "numbered_styled")
    return None


def build_sections(pages, outline, warnings, metadata_evidence):
    sizes = [l["size"] for p in pages for l in p["lines"] if len(l["text"]) > 35]
    body = statistics.median(sizes) if sizes else 10
    titles = {o["title"].strip().casefold() for o in outline}
    excluded = set()
    for field in ("title", "authors", "keywords", "venue"):
        for e in metadata_evidence.get(field, []):
            if e.get("page") is not None:
                excluded.update((e["page"], i) for i in e.get("lines", []))
    sections = []
    current = None
    def start(name, level, source, p, l):
        return {"heading": name, "level": level, "source": source, "start_page": p,
                "end_page": p, "heading_line": l, "page_numbers": [], "fragments": [], "text": ""}
    for p in pages:
        n = p["page"]
        for line in p["lines"]:
            i, t = line["line"], line["text"]
            if (n, i) in excluded:
                continue
            # Keep page text intact; heading detection only changes grouping.
            h = heading(line, body, titles)
            inline = re.match(r"^(Abstract|摘要)\s*[:：.\-–—]\s*(.+)$", t, re.I)
            if h or inline:
                if current is not None:
                    sections.append(current)
                level, source = h if h else (1, "inline_abstract")
                current = start(t if h else inline.group(1), level, source, n, i)
                current["page_numbers"].append(n)
                if not inline:
                    continue
                t = inline.group(2)
            if current is None:
                current = start("Unclassified", 0, "fallback", n, None)
            if n not in current["page_numbers"]:
                current["page_numbers"].append(n)
            current["end_page"] = n
            fragments = current["fragments"]
            if fragments and fragments[-1]["page"] == n:
                f = fragments[-1]
                f["lines"].append(i)
                f["text"] += "\n" + t
            else:
                fragments.append({"page": n, "lines": [i], "text": t})
    if current is not None:
        sections.append(current)
    for s in sections:
        s["text"] = "\n\n".join(f["text"] for f in s["fragments"])
    if not any(s["source"] != "fallback" for s in sections):
        warn(warnings, "NO_SECTIONS_RECOGNIZED", "No reliable headings detected; consult page text.")
    return sections


def extract_pdf(path):
    pages, raw_metadata, outline, warnings = collect_document(path)
    meta = extract_from_document(pages, raw_metadata, warnings)
    sections = build_sections(pages, outline, warnings, meta["metadata_evidence"])
    usable = sum(bool(p["text"].strip()) for p in pages)
    status = "no_text" if not usable else "partial" if any(p["status"] != "ok" for p in pages) else "ok"
    return {"schema_version": SCHEMA_VERSION, "source_file": Path(path).name,
            "status": status, **meta, "sections": sections,
            "page_numbers": [p["page"] for p in pages], "page_count": len(pages),
            "pages": pages, "outline": outline, "pdf_metadata": raw_metadata,
            "extraction_warnings": warnings}


def write_result(result, output, source):
    text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if output:
        p = Path(output)
        if p.resolve() == Path(source).resolve():
            raise PDFError("OUTPUT_IS_INPUT", "Output must not overwrite source PDF.")
        if p.exists() and Path(source).samefile(p):
            raise PDFError("OUTPUT_IS_INPUT", "Output must not overwrite source PDF.")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    else:
        # Explicit UTF-8 even on Windows consoles / redirected stdout.
        if hasattr(sys.stdout, "buffer"):
            sys.stdout.buffer.write(text.encode("utf-8"))
        else:
            sys.stdout.write(text)


def run_cli(metadata_only=False):
    parser = argparse.ArgumentParser(description="Extract PDF metadata" if metadata_only else "Extract structured scientific PDF JSON")
    parser.add_argument("pdf", help="PDF input path")
    parser.add_argument("-o", "--output", help="JSON output path (default: UTF-8 stdout)")
    args = parser.parse_args()
    try:
        if metadata_only:
            pages, raw, _, warnings = collect_document(args.pdf)
            meta = extract_from_document(pages, raw, warnings)
            status = "no_text" if not any(p["text"].strip() for p in pages) else "partial" if any(p["status"] != "ok" for p in pages) else "ok"
            result = {"schema_version": SCHEMA_VERSION, "source_file": Path(args.pdf).name, "status": status,
                      **meta, "page_numbers": [p["page"] for p in pages], "pdf_metadata": raw, "extraction_warnings": warnings}
        else:
            result = extract_pdf(args.pdf)
        write_result(result, args.output, args.pdf)
        return 0
    except (PDFError, OSError) as e:
        error = {"status": "error", "code": getattr(e, "code", "IO_ERROR"), "message": str(e)}
        sys.stderr.write(json.dumps(error, ensure_ascii=True) + "\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(run_cli())
