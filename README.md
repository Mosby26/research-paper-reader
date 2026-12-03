# Research Paper Reader

一个用于科研论文精读的 Agent Skill：读取可检索的论文 PDF，生成中文 Markdown 精读笔记，涵盖论文信息、研究问题、方法与公式、实验结果、创新与局限，关键结论标注原文页码。也可以只解读某个实验或公式。

本 Skill 采用通用的 SKILL.md 格式，已在 OpenAI Codex 中测试通过。其他支持同一格式的 Agent（如 Claude Code）理论上也能加载，但未经测试。

需要：Python 3.10+、PyMuPDF 1.26.7（见 requirements.txt）。不含 OCR，扫描版 PDF 需先转为可检索版本。

## 安装到一个项目

在你的项目根目录执行（Windows PowerShell）：

```powershell
git clone https://github.com/Mosby26/research-paper-reader.git .agents/skills/research-paper-reader
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .agents/skills/research-paper-reader/requirements.txt
```

macOS / Linux：

```bash
git clone https://github.com/Mosby26/research-paper-reader.git .agents/skills/research-paper-reader
python3 -m venv .venv
.venv/bin/python -m pip install -r .agents/skills/research-paper-reader/requirements.txt
```

装好后先用解析脚本检查环境（以 Windows 为例，把论文放在项目根目录并命名为 paper.pdf）：

```powershell
.\.venv\Scripts\python.exe .agents/skills/research-paper-reader/scripts/extract_pdf.py paper.pdf -o smoke.json
```

退出码为 0、smoke.json 中 `status` 为 `ok` 即可用。然后在该项目中打开新的 Codex 会话。

## 使用

显式调用：

```
$research-paper-reader 请精读 paper.pdf，使用本项目 .venv 中的 Python，生成完整中文笔记 note.md。
```

也可以直接用自然语言请求，例如“请深度阅读 paper.pdf，解释方法与实验，保存带原文页码的阅读笔记”，Codex 会根据 Skill 描述自动选用。

## 核查输出

先看解析脚本的退出码，再看 JSON 中的 `status`（`ok` / `partial` / `no_text`）、`extraction_warnings` 和 `pages`。页码按 PDF 物理页从 1 开始计。只需要题录时可用同目录的 `scripts/extract_metadata.py`，参数相同。双栏排版、表格和公式有疑义时请回看原页。

`tests/PDF解析测试样例/` 中有四个用于检查解析器的样例 PDF：单栏正文、中文、缺元数据、部分页无文本。

## 目录

```
SKILL.md                 Skill 入口与工作流程
requirements.txt         固定依赖
scripts/extract_pdf.py   全文解析（页码、章节、元数据、警告）
scripts/extract_metadata.py  仅题录
references/              阅读规范与分析方法
assets/note-template.md  十一节笔记模板
tests/                   解析样例
```

## 许可证

MIT，见 [LICENSE](LICENSE)。
