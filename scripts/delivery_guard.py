#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""去AI味 2.1（小鱼人味）· 交付前“零 Markdown 残留”守门员（纯 Python 标准库）。

为什么要有它：
    给作者看的成品如果存成 .md 再被当纯文本打开，**重点**、# 标题、`代码`、[链接](url)
    会原样露出控制符，看着像乱码。.md 只能是工作稿；成品要么是真正排版的 .docx，
    要么是清洗干净的 .txt。本脚本在交付前检查可见文本，发现残留就亮红灯（exit 1）。

用法：
    python delivery_guard.py 交付文件.(docx|txt|md)
    python delivery_guard.py 工作稿.md --fix-out D:/.../clean.txt   # 清洗为纯文本再复查
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

GUARD_VERSION = "2.1.0"
TEXT_EXTS = {".txt", ".text"}
MARKDOWN_EXTS = {".md", ".markdown"}
DOCX_EXTS = {".docx"}
SUPPORTED = TEXT_EXTS | MARKDOWN_EXTS | DOCX_EXTS

# 这些是给“纯文本/可见文本”用的检查：命中的是读者会直接看到的 Markdown 控制符。
_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    ("bold_asterisk", "成对星号加粗标记 **…**", re.compile(r"\*\*[^*\n]+\*\*")),
    ("bold_underscore", "成对下划线加粗标记 __…__", re.compile(r"(?<![\w])__[^_\n]+__(?![\w])")),
    ("italic_single", "单个星号斜体标记 *…*", re.compile(r"(?<![\w*])\*[^*\s\n][^*\n]*?\*(?![\w*])")),
    ("strike", "删除线标记 ~~…~~", re.compile(r"~~[^~\n]+~~")),
    ("heading", "行首 # 标题标记", re.compile(r"(?m)^[ \t]{0,3}#{1,6}[ \t]+\S")),
    ("blockquote", "行首 > 引用标记", re.compile(r"(?m)^[ \t]{0,3}>[ \t]?\S")),
    ("bullet_star", "行首 * / + 列表标记", re.compile(r"(?m)^[ \t]{0,3}[*+][ \t]+\S")),
    ("fenced_code", "代码围栏 ``` / ~~~", re.compile(r"(?m)^[ \t]*(```|~~~)")),
    ("inline_code", "反引号行内代码标记", re.compile(r"`[^`\n]+`")),
    ("markdown_link", "Markdown 链接或图片 [文字](地址)", re.compile(r"!?\[[^\]\n]+\]\([^\)\n]+\)")),
    ("table_separator", "Markdown 表格分隔行 |---|", re.compile(r"(?m)^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$")),
    ("html_tag", "可见 HTML 标签（如 <br>、<b>）", re.compile(r"</?(?:b|strong|i|em|u|br|p|div|span|h[1-6])\b[^>]*>", re.I)),
    ("html_comment", "未渲染的 HTML 注释", re.compile(r"<!--.*?-->", re.S)),
]

DOCX_TEXT_PART = re.compile(r"word/(?:document|header\d*|footer\d*|footnotes|endnotes)\.xml$")
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def read_text_file(path: Path) -> str:
    data = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def extract_docx_text(path: Path) -> str:
    """只用 zipfile + ElementTree 抽取 docx 里读者可见的文字，保持段落换行。"""
    parts: list[str] = []
    with zipfile.ZipFile(path) as zf:
        names = sorted(n for n in zf.namelist() if DOCX_TEXT_PART.match(n))
        if "word/document.xml" not in names:
            raise ValueError("不是有效的 .docx（缺少 word/document.xml）")
        for name in names:
            root = ET.fromstring(zf.read(name))
            for p in root.iter(f"{{{W_NS}}}p"):
                buf: list[str] = []
                for node in p.iter():
                    tag = node.tag.rsplit("}", 1)[-1]
                    if tag == "t" and node.text:
                        buf.append(node.text)
                    elif tag == "tab":
                        buf.append("\t")
                    elif tag in ("br", "cr"):
                        buf.append("\n")
                parts.append("".join(buf))
    return "\n".join(parts)


def _line_col(text: str, idx: int) -> tuple[int, int]:
    line = text.count("\n", 0, idx) + 1
    last_nl = text.rfind("\n", 0, idx)
    col = idx - last_nl
    return line, col


def inspect_text(text: str) -> list[dict[str, Any]]:
    """返回纯文本里仍可见的 Markdown / HTML 控制符命中。"""
    hits: list[dict[str, Any]] = []
    spans: list[tuple[int, int]] = []
    for kind, label, rx in _PATTERNS:
        for m in rx.finditer(text):
            start, end = m.start(), m.end()
            # 同一段文本已被较长规则命中（如 **…** 与单星号规则），不重复报。
            if kind == "italic_single" and any(s <= start and end <= e for s, e in spans):
                continue
            spans.append((start, end))
            line, col = _line_col(text, start)
            raw = m.group(0).replace("\n", " ")
            snippet = raw if len(raw) <= 48 else raw[:46] + "…"
            hits.append({"kind": kind, "label": label, "line": line, "column": col, "excerpt": snippet})
    hits.sort(key=lambda h: (h["line"], h["column"], h["kind"]))
    return hits


def inspect_file(path: Path) -> dict[str, Any]:
    """检查一个交付文件。.md/.markdown 作为最终成品直接拦截；.docx 抽可见文字再查。"""
    result: dict[str, Any] = {"path": str(path), "kind": path.suffix.lower(), "ok": False, "file_issue": None, "hits": []}
    if not path.exists() or not path.is_file():
        result["file_issue"] = "文件不存在"
        return result
    ext = path.suffix.lower()
    if ext in MARKDOWN_EXTS:
        result["file_issue"] = ".md/.markdown 只是工作稿格式，不能当最终成品交付；请用 --fix-out 清洗为 .txt，或重建为真正的 .docx"
    if ext not in SUPPORTED:
        result["file_issue"] = f"不支持的交付文件类型 {ext or '(无扩展名)'}；只接受 .docx / .txt（.md 仅作工作稿检查）"
        return result
    if any(ord(ch) >= 0xF0000 for ch in path.name):
        pass
    if len(path.name.encode("utf-8")) > 240:
        result["file_issue"] = "文件名过长，容易触发路径问题；请缩短新文档名称"
    try:
        if ext in DOCX_EXTS:
            text = extract_docx_text(path)
        else:
            text = read_text_file(path)
    except Exception as exc:
        result["file_issue"] = f"读取失败：{type(exc).__name__}: {exc}"
        return result
    result["hits"] = inspect_text(text)
    result["ok"] = result["file_issue"] is None and not result["hits"]
    return result


def clean_markdown(text: str) -> str:
    """把 Markdown 工作稿清洗成读者可直接读的纯文本；不改变文字内容，不生产星号装饰。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # 去掉开头 YAML front matter（如有）
    if text.startswith("---\n"):
        m = re.match(r"^---\n.*?\n---\n", text, flags=re.S)
        if m:
            text = text[m.end():]

    lines = text.split("\n")
    out: list[str] = []
    in_fence = False
    fence_marker = ""
    for raw in lines:
        s = raw.strip()
        fence = re.match(r"^\s*(```|~~~)", raw)
        if fence:
            if not in_fence:
                in_fence = True
                fence_marker = fence.group(1)
            elif fence.group(1) == fence_marker:
                in_fence = False
                fence_marker = ""
            continue
        if in_fence:
            out.append(raw.rstrip())
            continue

        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            out.append("")
            continue

        # HTML 注释整行去掉；行内 HTML 标签去掉。
        line = re.sub(r"<!--.*?-->", "", line)
        line = re.sub(r"</?(?:b|strong|i|em|u|br|span|p|div|h[1-6])\b[^>]*>", "", line, flags=re.I)

        # 表格分隔行整行去掉；普通表格行把首尾竖线去掉，保留单元内容。
        if re.match(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$", line):
            continue
        if re.match(r"^\s*\|.*\|\s*$", line):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            line = " ｜ ".join(cells)

        # 分割线
        if re.match(r"^\s*([-*_])\1{2,}\s*$", line):
            out.append("")
            continue

        # 标题：去 # 壳，保留标题文字
        line = re.sub(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$", r"\1", line)
        # 引用块 / 列表
        line = re.sub(r"^\s{0,3}>\s?", "", line)
        line = re.sub(r"^(\s*)[-*+]\s+\[[ xX]\]\s+", r"\1☐ ", line)
        line = re.sub(r"^(\s*)[-*+]\s+", r"\1• ", line)
        # 图片去壳为替代文字；链接保留文字和地址的纯文本
        line = re.sub(r"!\[([^\]\n]*)\]\(([^\)\n]+)\)", lambda m: m.group(1) or "", line)
        line = re.sub(r"\[([^\]\n]+)\]\(([^\)\n]+)\)", lambda m: m.group(1) if m.group(1).strip() == m.group(2).strip() else f"{m.group(1)}（{m.group(2)}）", line)
        # 行内代码去反引号
        line = re.sub(r"`([^`\n]+)`", r"\1", line)
        # 强调：成对标记去壳
        line = re.sub(r"\*\*([^*\n]+)\*\*", r"\1", line)
        line = re.sub(r"(?<![\w])__([^_\n]+)__(?![\w])", r"\1", line)
        line = re.sub(r"~~([^~\n]+)~~", r"\1", line)
        line = re.sub(r"(?<![\w*])\*([^*\s\n][^*\n]*?)\*(?![\w*])", r"\1", line)
        line = re.sub(r"(?<![\w])_([^_\n\s][^_\n]*?)_?!?(?=\s|[，。；：！？、）】》]|$)", lambda m: m.group(1) if len(m.group(0)) >= 3 else m.group(0), line)
        line = html.unescape(line).rstrip()
        out.append(line)

    plain = "\n".join(out)
    plain = re.sub(r"\n{3,}", "\n\n", plain).strip()
    return plain + ("\n" if plain else "")


def render_report(results: list[dict[str, Any]]) -> str:
    lines = [f"# 小鱼人味交付前格式检查（delivery_guard v{GUARD_VERSION}）", ""]
    all_ok = True
    for r in results:
        if r["ok"]:
            lines.append(f"- 通过：`{r['path']}` — 没有可见的 Markdown/HTML 控制符。")
            continue
        all_ok = False
        lines.append(f"- 拦截：`{r['path']}` — 成品里发现未渲染标记或文件类型不合格。")
        if r.get("file_issue"):
            lines.append(f"  - 文件问题：{r['file_issue']}")
        for h in r.get("hits", [])[:12]:
            lines.append(f"  - 第 {h['line']} 行第 {h['column']} 列 [{h['label']}]：{h['excerpt']}")
        if len(r.get("hits", [])) > 12:
            lines.append(f"  - ……另有 {len(r['hits']) - 12} 处")
    lines.append("")
    if all_ok:
        lines.append("结论：通过。读者打开成品不会看到 **、#、` 这类源码记号。")
    else:
        lines.append("结论：不通过。请不要交付这份文件：.md 用 --fix-out 清洗成纯文本；Word 请用真正的加粗/标题格式重建，不要把 ** 写进正文。")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="去AI味 2.1 · 交付前零 Markdown 残留检查/清洗")
    parser.add_argument("target", nargs="+", help="要检查的成品文件（.docx / .txt；.md 会被拦截提醒只是工作稿）")
    parser.add_argument("--fix-out", metavar="OUT.txt", help="仅对单个 .md/.markdown/.txt 工作稿：清洗为纯文本并写到新文件")
    parser.add_argument("--json", action="store_true", help="输出 JSON 给程序读")
    args = parser.parse_args(argv)

    if args.fix_out:
        if len(args.target) != 1:
            print("--fix-out 只接受一个输入稿", file=sys.stderr)
            return 2
        src = Path(args.target[0])
        if src.suffix.lower() not in (MARKDOWN_EXTS | TEXT_EXTS):
            print("--fix-out 只用于 Markdown/纯文本工作稿；Word 请用真实格式重建", file=sys.stderr)
            return 2
        out = Path(args.fix_out)
        if out.suffix.lower() not in TEXT_EXTS:
            print("--fix-out 输出必须是 .txt（成品不接受 .md）", file=sys.stderr)
            return 2
        if out.resolve() == src.resolve():
            print("为保护原工作稿，不接受原地覆盖；请输出到新文件", file=sys.stderr)
            return 2
        clean = clean_markdown(read_text_file(src))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(clean, encoding="utf-8")
        res = inspect_file(out)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"已清洗为纯文本：{out}")
            print(render_report([res]))
        return 0 if res["ok"] else 1

    results = [inspect_file(Path(t)) for t in args.target]
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        print(render_report(results))
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
