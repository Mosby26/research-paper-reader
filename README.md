# Research Paper Reader

将普通可检索科研论文 PDF 整理为带原文定位的中文 Markdown 精读笔记。完整笔记沿用十一节模板，也支持只解读一个实验或公式。需要可运行的 Codex、Python 3.10+ 和 PyMuPDF 1.26.7。

## 在一个新项目中安装

把发布包 research-paper-reader.zip 放到新项目根目录，在该目录运行以下 PowerShell 命令。若同名技能已安装，请选择新的测试项目。

```powershell
New-Item -ItemType Directory -Force .agents/skills | Out-Null
Expand-Archive -LiteralPath research-paper-reader.zip -DestinationPath .agents/skills
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .agents/skills/research-paper-reader/requirements.txt
.\.venv\Scripts\python.exe -c "import sys,pymupdf; print(sys.executable,pymupdf.VersionBind)"
```

将目标论文存为项目根目录下的 paper.pdf。先运行主脚本检查环境，再在同一项目打开新 Codex 会话。

```powershell
.\.venv\Scripts\python.exe .agents/skills/research-paper-reader/scripts/extract_pdf.py paper.pdf -o smoke.json
```

显式提示示例：`$research-paper-reader 请精读 paper.pdf，使用本项目 .venv/Scripts/python.exe，生成完整中文笔记 note.md，并将本次主脚本 JSON 保存为 parsed.json。`

自然语言示例：“请深度阅读 paper.pdf，解释方法与实验，使用本项目的虚拟环境，保存带原文页码的阅读笔记。”

## 核查输出

先看主脚本退出码，再看 JSON 的 status、extraction_warnings 和 pages。页码从 PDF 的第一张物理页算起。仅查题录可用同目录下的 extract_metadata.py，参数相同。双栏、表格和公式有疑义时回看原页。无检索文本需要可检索版本；本包没有 OCR。

发布 ZIP 含入口、固定依赖、两个 CLI、两份阅读规范和一份模板。课程工程另外保存夹具、系统验收、论文语料和实验输出，位置见课程工程根目录 README.md。
