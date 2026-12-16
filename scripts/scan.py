#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""去AI味 2.0（小鱼人味）· 中文成稿分文体体检（原创实现，仅用 Python 标准库）。

做三件事：
1. 先分文类（叙事 / 学术 / 议论汇报 / 通用），显式打印用了哪套尺子和保护项；
2. 数表面特征，但红签只留给机械杂讯，黄签一律是“待功能复核”的线索，灰签只观察；
3. 留下改前指纹（数字、引语、网址、引文、术语、hedge、强断言词、口吻词），供 compare.py 做改动损益表。

它不是 AI 检测器，不能判断作者是谁，也不能替你判断有没有“人味”。
正面的五问（可替换 / 锚点 / 推进 / 分寸 / 声口）和“缺料停手”由会话里的模型按 SKILL.md 完成。
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

TOOL_NAME = "qu-ai-wei-xiaoyu.scan"
TOOL_VERSION = "2.0.0"
SUPPORTED_EXTS = {".md", ".markdown", ".txt"}
SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}
GENRES = ("narrative", "academic", "opinion", "general")
GENRE_LABELS = {
    "narrative": "叙事（小说 / 故事）",
    "academic": "学术（论文 / 综述）",
    "opinion": "议论 / 汇报 / 申论",
    "general": "通用",
}
GENRE_PROTECTIONS = {
    "narrative": [
        "对白与引语", "潜台词与留白", "口癖、复吸与语气词", "短句 / 单句成段",
        "类型术语与题材词", "粗话、方言与年代物件", "刻意的比喻 / 对举 / 大词", "章节钩子",
    ],
    "academic": [
        "被动语态、名词化与程序化 Methods", "第一人称复数与主动语态（we show / we provide 等，视学科惯例）",
        "术语 / 缩写首次定义后统一复用", "带条件、带数字与单位的证据句", "hedge、限定范围与谨慎展望",
        "真实让步 / 转折 / 因果路标及步骤词", "结构化小标题（叙事式摘要与 IMRaD 均可）",
        "图表调用、统计值、区间、版本号与引用编号", "严谨的编号与并列清单",
        "参考文献、作者贡献、利益声明、数据 / 代码可用性、报告清单等模板元数据（不改写）",
    ],
    "opinion": [
        "真实次序路标", "作者自述口吻", "被具体信息撑起的用词", "真对比 / 真排比", "作者刻意声调",
    ],
    "general": ["作者刻意声口", "引语原话", "承担意义的大词、对举与路标"],
}

HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
VISIBLE_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fffA-Za-z0-9]")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
LIST_MARK_RE = re.compile(r"^(?:[-*+]|\d+[.)])\s+")
HR_RE = re.compile(r"^\s*(?:[-*_]\s*){3,}$")
INLINE_CODE_RE = re.compile(r"(`+)(.+?)\1")
URL_RE = re.compile(r"https?://[^\s)\]>\"']+|www\.[^\s)\]>\"']+")
TAG_RE = re.compile(r"<[^>]+>")
QUOTED_SPAN_RE = re.compile(r"“([^”\n]{1,200})”|「([^」\n]{1,200})」|『([^』\n]{1,200})』|\"([^\"\n]{1,200})\"")

CN_TOP_HEADING_RE = re.compile(
    r"^(?:第[一二三四五六七八九十百零〇两\d]+[章节部分篇]|[一二三四五六七八九十百]+[、.．]|（[一二三四五六七八九十百]+）|\([一二三四五六七八九十百]+\))\s*\S"
)
NUM_COMPOUND_HEAD_RE = re.compile(r"^(\d+(?:\.\d+)+)\s*(\S.*)$")
NUM_SIMPLE_HEAD_RE = re.compile(r"^(\d+)[、.．]\s*([^\d\s].*)$")
BACK_MATTER_RE = re.compile(
    r"^(?:参考文献|References?|Bibliography|致谢|Acknowledg(?:e)?ments?|附录|Appendix|"
    r"作者贡献(?:声明)?|Author Contributions?|利益冲突(?:声明)?|Conflict of Interest|Competing Interests?|"
    r"数据可用性(?:声明)?|Data Availability|代码可用性(?:声明)?|Code Availability|"
    r"基金资助(?:信息)?|Funding|资助信息|伦理(?:声明|审批)|Ethics (?:Statement|Approval)|"
    r"补充材料|Supplementary (?:Information|Materials?|Data)|Reporting Summary|Extended Data|"
    r"审稿意见|Peer Review|收稿日期|引用本文)\b",
    re.I,
)
ABSTRACT_RE = re.compile(r"^(?:摘\s*要|Abstract)\s*[:：]?", re.I)
METADATA_RE = re.compile(
    r"^(?:关键词|Key\s*words?|中图分类号|文献标志码|文章编号|作者简介|基金项目|资助项目|收稿日期|"
    r"修回日期|接受日期|DOI|ORCID|通讯作者|通信作者|作者贡献|利益冲突|数据可用性|基金资助|开放科学(?:资源服务)?标识码|OSID)\s*[:：]?",
    re.I,
)

# ---------------------------------------------------------------------------
# 指纹与词表（scan / compare 共用）
# ---------------------------------------------------------------------------

HEDGE_WORDS = [
    "可能相关", "不完全", "多数情况下", "据估计", "倾向于", "可能", "也许", "或许", "大概", "大约",
    "似乎", "好像", "初步", "尚未", "尚不", "有待", "提示", "暗示", "大致", "不一定", "往往", "通常",
    "部分", "相关", "估计", "未必", "有待进一步",
]
HEDGE_RE = re.compile("|".join(re.escape(w) for w in sorted(HEDGE_WORDS, key=len, reverse=True)))
BOOSTER_WORDS = [
    "毫无疑问", "根本改变", "完全取代", "前所未有", "填补空白", "无一例外", "必然导致", "充分证明",
    "证明", "证实", "必然", "彻底", "根本", "唯一", "首次", "颠覆性", "革命性", "总是", "从不",
]
BOOSTER_RE = re.compile("|".join(re.escape(w) for w in sorted(BOOSTER_WORDS, key=len, reverse=True)))
TONE_WORDS = [
    "哎呀", "哎哟", "哈哈", "嘿嘿", "呵呵", "哼哼", "嗯嗯", "啊", "呀", "呢", "吧", "嘛", "啦", "哦",
    "咯", "喽", "嘞", "呗", "哈", "嘿", "哼", "嗯", "哎", "唉", "咦", "哟", "呵", "喂",
]
TONE_RE = re.compile("|".join(re.escape(w) for w in sorted(TONE_WORDS, key=len, reverse=True)))
CITATION_RE = re.compile(
    r"\[\d+(?:\s*[-–—,，]\s*\d+)*\]|（[^（）\n]{0,28}(?:19|20)\d{2}[a-z]?[^（）\n]{0,14}）|\([^()\n]{0,28}(?:19|20)\d{2}[a-z]?[^()\n]{0,14}\)"
)
LATIN_TERM_RE = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z][A-Za-z0-9+]+(?:[-.][A-Za-z0-9+]+)*")


def mask_quotes(text: str) -> str:
    """把引号片段替换成等长空格：可用于“非叙事文类”的表面匹配，原文本身仍保留。"""
    return QUOTED_SPAN_RE.sub(lambda m: " " * len(m.group(0)), text)


def count_hedges(text: str) -> list[str]:
    return HEDGE_RE.findall(text)


def count_boosters(text: str) -> list[str]:
    return BOOSTER_RE.findall(text)


def fingerprints(raw_text: str, prose_text: str | None = None) -> dict[str, list[str]]:
    clean = raw_text if prose_text is None else prose_text
    numbers = re.findall(r"(?<![A-Za-z0-9_])\d+(?:[.,]\d+)?%?", raw_text)
    urls = URL_RE.findall(raw_text)
    quotes: list[str] = []
    for m in QUOTED_SPAN_RE.finditer(raw_text):
        val = next((g for g in m.groups() if g is not None), "")
        val = re.sub(r"\s+", " ", val).strip()
        if val:
            quotes.append(val)
    return {
        "numbers": sorted(numbers),
        "urls": sorted(urls),
        "quotes": sorted(quotes),
        "citations": sorted(CITATION_RE.findall(raw_text)),
        "latin_terms": sorted(LATIN_TERM_RE.findall(clean)),
        "hedges": sorted(count_hedges(clean)),
        "boosters": sorted(count_boosters(clean)),
        "tone_particles": sorted(TONE_RE.findall(clean)),
    }


# ---------------------------------------------------------------------------
# 文本读取、分区与标题识别
# ---------------------------------------------------------------------------

def read_text_file(path: Path) -> str:
    data = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def visible_len(text: str) -> int:
    return len(VISIBLE_RE.findall(text))


LATIN_LETTER_RE = re.compile(r"[A-Za-z]")
KANA_HANGUL_RE = re.compile(r"[\u3040-\u30ff\uac00-\ud7af]")


def detect_language(prose: str) -> dict[str, Any]:
    """语言闸门：本技能只体检简体中文成稿，不能把中文词表套到英文/日文/韩文论文上。"""
    han = len(HAN_RE.findall(prose))
    latin = len(LATIN_LETTER_RE.findall(prose))
    kana_hangul = len(KANA_HANGUL_RE.findall(prose))
    letters = han + latin + kana_hangul
    cjk_share = round(han / (han + latin), 3) if (han + latin) else 0.0
    eligible = True
    reason_code = ""
    label = "简体中文"
    if kana_hangul >= 20 and kana_hangul / max(1, han + kana_hangul) >= 0.2:
        eligible = False
        reason_code = "kana_hangul"
        label = "含大量日文假名 / 韩文谚文（超出范围）"
    elif latin >= 40 and han / max(1, han + latin) < 0.12:
        eligible = False
        reason_code = "latin"
        label = "拉丁字母正文（如英语，超出范围）"
    elif han == 0:
        eligible = False
        reason_code = "no_chinese"
        label = "没有检测到中文正文（超出范围）"
    return {
        "eligible": eligible,
        "reason_code": reason_code,
        "label": label,
        "han": han,
        "latin_letters": latin,
        "kana_hangul": kana_hangul,
        "cjk_share_among_han_latin": cjk_share,
    }


def _drop_html_comments(raw: str, in_comment: bool) -> tuple[str, bool]:
    while True:
        if in_comment:
            pos = raw.find("-->")
            if pos == -1:
                return "", True
            raw = raw[pos + 3:]
            in_comment = False
        pos = raw.find("<!--")
        if pos == -1:
            break
        end = raw.find("-->", pos + 4)
        if end == -1:
            raw = raw[:pos]
            in_comment = True
            break
        raw = raw[:pos] + raw[end + 3:]
    return raw, in_comment


def detect_plain_heading(text: str) -> int | None:
    """识别“一、引言”“1. 引言”“1.1 研究背景”这类非 Markdown 编号标题。返回层级。"""
    s = text.strip()
    if not s or len(s) > 48 or s[-1] in "。！？!?；;，,、":
        return None
    if CN_TOP_HEADING_RE.match(s):
        # 排除把一整段长句误当标题；标题通常没有句号，且不超过 48 字
        if s.count("，") + s.count(",") <= 2:
            return 2
    m = NUM_COMPOUND_HEAD_RE.match(s)
    if m:
        if s.count("，") + s.count(",") <= 2:
            return 2 + m.group(1).count(".")
    m = NUM_SIMPLE_HEAD_RE.match(s)
    if m and len(s) <= 42 and s.count("，") + s.count(",") <= 1:
        return 2
    return None


def heading_zone(text: str, current_zone: str) -> str:
    t = re.sub(r"^[#\s]+", "", text).strip()
    if BACK_MATTER_RE.match(t):
        return "back_matter"
    if current_zone == "back_matter":
        return "back_matter"
    if re.match(r"^(?:摘\s*要|Abstract)\b", t, re.I) or re.match(r"^摘\s*要$", t):
        return "abstract"
    return "body"


def strip_markup(text: str, is_markdown: bool) -> dict[str, Any]:
    """拆出正文段落、标题、分区与保护区。引号内容保留；非叙事文类只在表面匹配时遮蔽。"""
    raw_lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    paragraphs: list[dict[str, Any]] = []
    headings: list[dict[str, Any]] = []
    protected: dict[str, int] = {
        "inline_code_spans": 0,
        "quoted_spans": 0,
        "quoted_chars": 0,
        "links": 0,
        "blockquote_lines": 0,
        "fenced_code_lines": 0,
        "skipped_table_lines": 0,
        "skipped_back_matter_lines": 0,
        "skipped_metadata_lines": 0,
    }
    start = 0
    if is_markdown and raw_lines and raw_lines[0].strip() == "---":
        for j in range(1, len(raw_lines)):
            if raw_lines[j].strip() in ("---", "..."):
                start = j + 1
                break

    in_fence = False
    in_comment = False
    fence_marker = ""
    zone = "body"
    for i in range(start, len(raw_lines)):
        line_no = i + 1
        raw = raw_lines[i]
        raw, in_comment = _drop_html_comments(raw, in_comment)
        stripped = raw.strip()
        if is_markdown:
            fm = FENCE_RE.match(raw)
            if fm:
                marker = fm.group(1)[0]
                if not in_fence:
                    in_fence = True
                    fence_marker = marker
                    continue
                if marker == fence_marker:
                    in_fence = False
                    fence_marker = ""
                    continue
            if in_fence:
                protected["fenced_code_lines"] += 1
                continue
        if not stripped:
            continue

        level: int | None = None
        heading_text = ""
        if is_markdown:
            hm = HEADING_RE.match(stripped)
            if hm:
                level = len(hm.group(1))
                heading_text = hm.group(2).strip()
        if level is None:
            lv = detect_plain_heading(stripped)
            if lv is not None:
                level = lv
                heading_text = stripped
            elif (
                BACK_MATTER_RE.match(stripped)
                or re.fullmatch(r"摘\s*要", stripped)
                or re.fullmatch(r"Abstract", stripped, re.I)
            ) and len(stripped) <= 24:
                # 非 Markdown / 纯文本里单独成行的“摘要”“参考文献”等也应当作标题分区
                level = 1
                heading_text = stripped
        if level is not None:
            new_zone = heading_zone(heading_text, zone)
            # “摘要”“Abstract”单独成行：当标题记账，并进入 abstract 区
            if zone == "back_matter":
                new_zone = "back_matter"
            zone = new_zone
            if zone != "back_matter":
                headings.append({"line": line_no, "level": level, "text": heading_text, "zone": zone})
            continue

        if zone == "back_matter":
            protected["skipped_back_matter_lines"] += 1
            continue
        if not is_markdown and ABSTRACT_RE.match(stripped):
            zone = "abstract"
        if METADATA_RE.match(stripped):
            protected["skipped_metadata_lines"] += 1
            continue

        if is_markdown:
            if HR_RE.match(stripped):
                continue
            if stripped.startswith("|"):
                protected["skipped_table_lines"] += 1
                continue
            if stripped.startswith(">"):
                protected["blockquote_lines"] += 1
                continue
            if LIST_MARK_RE.match(stripped):
                stripped = LIST_MARK_RE.sub("", stripped, count=1)
            stripped = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", stripped)
            n_links = len(re.findall(r"\[[^\]]+\]\([^)]+\)", stripped))
            protected["links"] += n_links
            stripped = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", stripped)
            pieces: list[str] = []

            def _cut_code(m: re.Match) -> str:
                protected["inline_code_spans"] += 1
                pieces.append(m.group(2))
                return ""

            stripped = INLINE_CODE_RE.sub(_cut_code, stripped)
            stripped = re.sub(r"(\*\*|__|~~)(.+?)\1", r"\2", stripped)
            stripped = stripped.replace("**", "").replace("__", "").replace("~~", "")
            stripped = re.sub(r"(?<![\w*])\*(?!\s)([^*]+?)\*(?!\w)", r"\1", stripped)
            stripped = TAG_RE.sub("", stripped)
            n_urls = len(URL_RE.findall(stripped))
            protected["links"] += n_urls
            stripped = URL_RE.sub("", stripped)
        else:
            n_urls = len(URL_RE.findall(stripped))
            protected["links"] += n_urls
            stripped = URL_RE.sub("", stripped)

        # 引号内容保留在正文里！这里只计数。
        for qm in QUOTED_SPAN_RE.finditer(stripped):
            protected["quoted_spans"] += 1
            inner = next((g for g in qm.groups() if g is not None), "")
            protected["quoted_chars"] += visible_len(inner)
        stripped = re.sub(r"[ \t\u3000]+", " ", stripped).strip()
        if not stripped or not VISIBLE_RE.search(stripped):
            continue
        paragraphs.append({"line": line_no, "text": stripped, "zone": zone})
    return {"paragraphs": paragraphs, "headings": headings, "protected": protected}


# ---------------------------------------------------------------------------
# 分句：同时认全角与半角句末标点，不拆小数
# ---------------------------------------------------------------------------

END_CHARS = "。！？!?…"
CLOSERS = "”’」』\"'）)]】"


def _split_one_paragraph(text: str) -> list[str]:
    out: list[str] = []
    buf: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        buf.append(ch)
        is_end = ch in END_CHARS
        if ch == ".":
            prev = text[i - 1] if i > 0 else ""
            nxt = text[i + 1] if i + 1 < n else ""
            if prev.isdigit() and nxt.isdigit():
                is_end = False                       # 小数点：0.96
            elif nxt == ".":
                is_end = False                       # "..." 等最后一个点
            elif nxt and not (nxt.isspace() or nxt in CLOSERS):
                is_end = False                       # 域名/缩写内部，如 e.g.x
            elif prev == ".":
                is_end = False
            else:
                is_end = True
        if is_end:
            while i + 1 < n and text[i + 1] in END_CHARS:
                i += 1
                buf.append(text[i])
            while i + 1 < n and text[i + 1] in CLOSERS:
                i += 1
                buf.append(text[i])
            piece = "".join(buf).strip()
            if piece and VISIBLE_RE.search(piece):
                out.append(piece)
            buf = []
        i += 1
    tail = "".join(buf).strip()
    if tail and VISIBLE_RE.search(tail):
        out.append(tail)
    return out


def split_sentences(paragraphs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sentences: list[dict[str, Any]] = []
    for p in paragraphs:
        for s in _split_one_paragraph(p["text"]):
            s2 = s.strip()
            if not VISIBLE_RE.search(s2):
                continue
            sentences.append({
                "line": p["line"], "text": s2, "length": visible_len(s2),
                "zone": p.get("zone", "body"),
            })
    return sentences


def snippet(text: str, start: int | None = None, end: int | None = None, radius: int = 20, limit: int = 86) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if start is None or end is None:
        piece = text
    else:
        a = max(0, start - radius)
        b = min(len(text), end + radius)
        piece = text[a:b]
        if a > 0:
            piece = "…" + piece
        if b < len(text):
            piece = piece + "…"
    piece = re.sub(r"\s+", " ", piece).strip()
    if len(piece) > limit:
        piece = piece[: limit - 1] + "…"
    return piece


def gather_examples(hits: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for h in hits:
        key = h.get("text", "")
        if key in seen:
            continue
        seen.add(key)
        out.append(h)
        if len(out) >= limit:
            break
    return out


def scan_phrases(paragraphs: list[dict[str, Any]], phrases: list[str]) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for p in paragraphs:
        text = p["text"]
        covered: list[tuple[int, int]] = []
        for phrase in phrases:
            start = 0
            while True:
                pos = text.find(phrase, start)
                if pos == -1:
                    break
                end = pos + len(phrase)
                if not any(a <= pos < b for a, b in covered):
                    hits.append({"line": p["line"], "text": snippet(text, pos, end)})
                    covered.append((pos, end))
                start = end
    return hits


def scan_regex_list(paragraphs: list[dict[str, Any]], patterns: list[tuple[str, re.Pattern]]) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for p in paragraphs:
        text = p["text"]
        covered: list[tuple[int, int]] = []
        for _name, rx in patterns:
            for m in rx.finditer(text):
                a, b = m.span()
                if b <= a:
                    continue
                if any(a < y and b > x for x, y in covered):
                    continue
                hits.append({"line": p["line"], "text": snippet(text, a, b)})
                covered.append((a, b))
    hits.sort(key=lambda x: x["line"])
    return hits


def sentence_hits(sentences: list[dict[str, Any]], patterns: list[re.Pattern]) -> tuple[int, list[dict[str, Any]]]:
    count = 0
    hits: list[dict[str, Any]] = []
    for s in sentences:
        if any(rx.search(s["text"]) for rx in patterns):
            count += 1
            hits.append({"line": s["line"], "text": snippet(s["text"])})
    return count, hits


# ---------------------------------------------------------------------------
# 文类路由
# ---------------------------------------------------------------------------

def detect_genre(text: str, meta: dict[str, Any]) -> dict[str, Any]:
    paras = meta["paragraphs"]
    heads = meta["headings"]
    prot = meta["protected"]
    prose = "\n".join(p["text"] for p in paras)
    all_text = "\n".join(h["text"] for h in heads) + "\n" + prose
    scores: Counter[str] = Counter()
    evidence: dict[str, list[str]] = {g: [] for g in GENRES}

    def add(genre: str, pts: int, why: str) -> None:
        scores[genre] += pts
        evidence[genre].append(f"{why}（+{pts}）")

    if any(h.get("zone") == "abstract" for h in heads) or any(p.get("zone") == "abstract" for p in paras) \
            or re.search(r"(?m)^\s*(?:摘\s*要|Abstract)\s*(?:[:：]|$)", all_text, re.I):
        add("academic", 3, "有摘要/Abstract")
    if prot.get("skipped_back_matter_lines", 0) > 0 or re.search(r"(参考文献|References|Bibliography)", all_text, re.I):
        add("academic", 3, "有参考文献区")
    if re.search(r"(?m)^\s*(?:关键词|Key\s*words?)\s*[:：]", all_text, re.I):
        add("academic", 2, "有关键词栏")
    ac_head = [h["text"] for h in heads if re.search(r"(引言|绪论|方法|结果|讨论|结论|综述|相关工作|实验设计|研究设计|数据分析|研究对象)", h["text"])]
    if ac_head:
        add("academic", 2, "含论文章节名：" + "、".join(ac_head[:2]))
    cite_count = len(CITATION_RE.findall(text))
    if cite_count >= 3:
        add("academic", 2, f"有 {cite_count} 处引文标记")
    elif cite_count >= 1:
        add("academic", 1, "有引文标记")
    ac_terms = re.findall(r"(本研究|本文|实验|样本|数据|置信区间|显著性|假设检验|回归|方差分析|对照组|研究设计)", prose)
    if len(ac_terms) >= 4:
        add("academic", 2, f"出现 {len(ac_terms)} 个研究语境词")

    vis = max(1, visible_len(prose))
    qratio = prot.get("quoted_chars", 0) / vis
    if prot.get("quoted_spans", 0) >= 3:
        add("narrative", 1, f"引号片段 {prot.get('quoted_spans', 0)} 处")
    if prot.get("quoted_spans", 0) >= 2 and qratio >= 0.12:
        add("narrative", 2, f"对白/引语占比约 {qratio:.0%}")
    dialog = re.findall(r"(说道|笑道|低声说|喝道|问道|答道|喊道|嘀咕|喃喃|叹了口气|笑着说|点了点头)", prose)
    if len(dialog) >= 2:
        add("narrative", 2, f"叙事对白动词 {len(dialog)} 次")
    if re.search(r"(第[一二三四五六七八九十百零〇\d]+章|序章|楔子|Chapter\s+\d)", all_text):
        add("narrative", 2, "有章节/章回标记")
    tone_n = len(TONE_RE.findall(prose))
    if prot.get("quoted_spans", 0) >= 1 and tone_n >= 3:
        add("narrative", 1, f"口吻语气词 {tone_n} 次")

    expo_markers = re.findall(
        r"(在当今|随着[^。\n]{0,24}(?:发展|普及|进步|迭代)|众所周知|不可否认|毋庸置疑|"
        r"首先[，,、：:]|其次[，,、：:]|总而言之|综上所述|由此可见|值得注意的是|不难发现|我认为|我们认为|在我看来)",
        prose,
    )
    if len(expo_markers) >= 2:
        add("opinion", 2, f"议论/汇报路标 {len(expo_markers)} 次")
    elif len(expo_markers) == 1:
        add("opinion", 1, "出现议论/汇报路标")
    title_line = all_text.strip().split("\n")[0] if all_text.strip() else ""
    if re.search(r"(观察|思考|启示|浅谈|调研|总结|汇报|评论|随笔|申论|之我见)", title_line) or any(h.get("level", 9) == 1 for h in heads):
        if re.search(r"(观察|思考|启示|浅谈|调研|总结|汇报|评论|随笔|申论|之我见)", all_text[:200]):
            add("opinion", 1, "标题/开头像议论、汇报或随笔")

    order = {"narrative": 0, "academic": 1, "opinion": 2, "general": 3}
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], order[kv[0]]))
    top, top_score = ranked[0] if ranked else ("general", 0)
    second_score = ranked[1][1] if len(ranked) > 1 else 0
    if top_score >= 2 and top_score >= second_score:
        genre = top
    elif top_score == 1 and top_score > second_score and top == "opinion":
        genre = "opinion"
    else:
        genre = "general"
    ev = evidence.get(genre, []) + [f"其他线索：{g}={scores[g]}" for g in GENRES if g != genre and scores[g] > 0]
    confidence = "高" if top_score >= 4 and top_score - second_score >= 2 else ("中" if top_score >= 2 else "低")
    return {
        "genre": genre, "label": GENRE_LABELS[genre], "source": "auto", "confidence": confidence,
        "evidence": ev[:6] or ["没有足够的文类标记，先按通用处理；可用 --profile 指定"],
        "protections": GENRE_PROTECTIONS[genre],
    }


def resolve_genre(text: str, meta: dict[str, Any], requested: str = "auto") -> dict[str, Any]:
    if requested and requested != "auto":
        if requested == "expository":  # 旧别名兼容
            requested = "opinion"
        if requested not in GENRES:
            raise ValueError(f"未知文类：{requested}（可选：{', '.join(GENRES)}）")
        return {
            "genre": requested, "label": GENRE_LABELS[requested], "source": "cli", "confidence": "手动指定",
            "evidence": [f"命令行指定 --profile {requested}"], "protections": GENRE_PROTECTIONS[requested],
        }
    return detect_genre(text, meta)


# ---------------------------------------------------------------------------
# 各检查项（红=机械杂讯；黄=待功能复核；灰=只观察）
# ---------------------------------------------------------------------------

TEMPLATE_PATTERNS = [
    ("在当今……时代", re.compile(r"在当今(?:这个|这样的)?[^。！？!?\n]{0,14}?(?:时代|社会|世界)")),
    ("随着……的发展/普及", re.compile(r"随着[^。！？!?\n]{1,24}?(?:的)?(?:飞速|快速|迅猛|不断)?(?:发展|进步|普及|提升|迭代|到来)")),
    ("众所周知", re.compile(r"众所周知")),
    ("毋庸置疑", re.compile(r"毋庸置疑")),
    ("不可否认", re.compile(r"不可否认(?:的是)?")),
    ("近年来，……", re.compile(r"近年来[，,]")),
    ("纵观……", re.compile(r"纵观[^。！？!?\n]{0,14}?(?:历史|长河|全局|大势)")),
]

ANTITHESIS_PATTERNS = [
    re.compile(r"不是[^。！？!?\n]{1,26}?[，,]\s*(?:就)?(?:而)?是"),
    re.compile(r"并非[^。！？!?\n]{1,26}?[，,]\s*(?:而)?是"),
    re.compile(r"与其说[^。！？!?\n]{1,26}?[，,]\s*不如说?"),
    re.compile(r"不只是[^。！？!?\n]{1,18}?[，,]\s*(?:更|更是|还是|而是)"),
]

# 口号式对仗：成对出现、只顾顺口的口号节奏。尤其容易出现在简介、About、宣传语和短文案里。
# 单独一句“先看题再作答”很自然；同一段里连用两套以上才提示待复核，避免误伤正常说明。
SLOGAN_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("先…再…", re.compile(r"先[^，。；：！？!?\n]{1,8}?[，,]?\s*再[^，。；：！？!?\n]{1,8}")),
    ("有…才…", re.compile(r"有[^，。；：！？!?\n]{1,8}?才[^，。；：！？!?\n]{1,8}")),
    ("没…先/就…", re.compile(r"没[^，。；：！？!?\n]{1,8}?[就先便则][^，。；：！？!?\n]{1,8}")),
    ("越…越…", re.compile(r"越[^，。；：！？!?\n]{1,8}?越[^。；：！？!?\n]{1,8}")),
    ("要…不要…", re.compile(r"要[^，。；：！？!?\n]{1,8}?[，,]\s*不要?[^，。；：！？!?\n]{1,6}")),
    ("不…只…", re.compile(r"不[^，。；：！？!?\n]{1,8}?[，,]\s*只[^，。；：！？!?\n]{1,6}")),
]

SIGNPOST_REGEXES: list[tuple[str, re.Pattern]] = [
    (p, re.compile(p)) for p in [
        r"值得注意的是", r"需要指出的是", r"值得一提的是", r"不可忽视的是", r"更重要的是",
        r"与此同时", r"换句话说", r"换言之", r"也就是说", r"这意味着", r"从这个角度看",
        r"从某种意义上说", r"从某种程度上说", r"由此可见", r"不难发现", r"不难看出",
        r"事实上", r"实际上", r"总的来说", r"总而言之", r"综上所述", r"另一方面", r"除此之外",
        r"首先[，,、：:]", r"其次[，,、：:]", r"再次[，,、：:]", r"最后[，,、：:]",
        r"第一[，,、：:]", r"第二[，,、：:]", r"其一[，,、：:]", r"其二[，,、：:]",
    ]
]

BUZZWORDS = [
    "赋能", "抓手", "闭环", "底层逻辑", "顶层设计", "护城河", "组合拳", "深水区",
    "新篇章", "里程碑", "注脚", "缩影", "试金石", "风向标", "压舱石", "定盘星",
    "星辰大海", "诗和远方", "浪潮", "洪流", "长河", "画卷", "底色", "密码", "钥匙",
    "桥梁", "纽带", "引擎", "沃土", "灯塔", "航标", "强心剂", "及时雨", "指南针",
    "助推器", "加速器", "破局", "出圈", "颠覆性", "革命性", "重塑", "颠覆", "范式",
    "赛道", "生态位", "生态圈", "天花板", "新常态", "落脚点", "着力点",
]

QUESTION_PATTERNS = [
    re.compile(r"为什么[^。？?！!\n]{1,26}[？?]"),
    re.compile(r"你有没有(?:想过|发现|注意过|问过)"),
    re.compile(r"你是否(?:曾经?|也)?(?:想过|发现|注意过|问过)"),
    re.compile(r"不妨(?:想一想|想想|问一句|试想)"),
    re.compile(r"试想一下"),
    re.compile(r"想象一下"),
    re.compile(r"那么问题来了"),
    re.compile(r"你可能会问"),
    re.compile(r"有人可能会问"),
    re.compile(r"如果有人告诉你"),
    re.compile(r"答案(?:是什么|很简单|显而易见|出乎意料)"),
]

COLON_TRIGGER_RE = re.compile(
    r"(?:核心|本质|关键|答案|问题|真相|原因|结论|秘密|秘诀|现实|事实|结果|逻辑|原则|"
    r"方法|规则|要点|区别|特点|痛点|价值|意义|代价|风险|悖论|困境|只有一句话|"
    r"只有三件事|很简单|很残酷|很现实|很不客气)[^。！？：:\n]{0,10}[：:]"
)
STRUCTURED_LABEL_RE = re.compile(
    r"^(?:目的|背景|方法|方法学|对象与方法|资料与方法|材料与方法|结果|结论|讨论|局限|意义|摘要|关键词|"
    r"Objectives?|Background|Methods?|Materials? and methods?|Results?|Conclusions?|Discussion|Limitations?)\s*[:：]",
    re.I,
)

OPENER_RE = re.compile(
    r"^(?:值得注意的是|需要指出的是|值得一提的是|不可忽视的是|更重要的是|与此同时|"
    r"换句话说|换言之|也就是说|事实上|实际上|总之|总而言之|综上所述|由此可见|"
    r"不难发现|不难看出|不可否认|毋庸置疑|当然|首先|其次|再次|最后|另一方面|"
    r"除此之外|曾经|如今|近年来|在这个[^，。]{0,8}(?:时代|社会))[，,：:]?"
)

METAPHOR_PATTERNS = [
    re.compile(r"(?:仿佛|宛如|犹如|好比|恰似|宛若|就像|好像|像是)(?:一|个|名|位|场|座|条|片|束|道|把|颗|种|朵|头|只|群)?[^。，、\n]{1,14}"),
    re.compile(r"像(?:一|个|名|位|场|座|条|片|束|道|把|颗|种|朵|头|只|群)[^。，、\n]{1,14}"),
]

MECHANICAL_PUNCT_RE = re.compile(r"([，,；;：:、])\1+|[。]{2,}")
ATTRIBUTION_RE = re.compile(r"(研究表明|研究发现|研究显示|调查显示|数据显示|据统计|专家指出|有研究(?:表明|发现)|理论认为|实践表明|国内外学者(?:普遍)?认为)")
NOVELTY_RE = re.compile(r"(国内外首次|首次提出|首次发现|首个提出|填补(?:了)?(?:该领域|国内|国际)?空白|尚无研究|鲜有研究|无人研究|未见报道|前所未有|颠覆性|革命性)")


def blank_check(cid: str, name: str, tier: str, category: str = "surface") -> dict[str, Any]:
    return {
        "id": cid, "name": name, "tier": tier, "flagged": False, "applicable": True,
        "category": category, "value": 0, "display": "0", "message": "", "advice": "", "examples": [],
    }


def density(count: int, han: int) -> float:
    return round(count / han * 1000, 2) if han > 0 else 0.0


def _tier_for_soft_signal(strong: bool, genre: str) -> str:
    """叙事不跑这些表面检查；学术一律只记灰签待语境复核；议论/通用才分黄/灰。"""
    if genre in ("opinion", "general"):
        return "yellow" if strong else "gray"
    return "gray"


def build_checks(text: str, meta: dict[str, Any], examples_limit: int, genre: str = "auto") -> tuple[list[dict[str, Any]], dict[str, Any]]:
    route = resolve_genre(text, meta, genre)
    g = route["genre"]
    paragraphs = meta["paragraphs"]
    headings = meta["headings"]
    protected = meta["protected"]
    sentences_all = split_sentences(paragraphs)
    prose = "\n".join(p["text"] for p in paragraphs)
    han = len(HAN_RE.findall(prose))
    vis_total = visible_len(prose)
    subheads = [h for h in headings if h["level"] >= 2 and h.get("zone") != "back_matter"]

    # 表面匹配用的文本：叙事保留引号内对白；其他文类遮蔽引号内引用，避免把别人的话当作者腔调
    if g == "narrative":
        check_paras = [{"line": p["line"], "text": p["text"]} for p in paragraphs]
        check_sents = sentences_all
    else:
        check_paras = [{"line": p["line"], "text": mask_quotes(p["text"])} for p in paragraphs]
        check_sents = split_sentences(check_paras)

    checks: list[dict[str, Any]] = []

    # R01 机械重复标点：唯一保留红签的机械杂讯；叙事不查
    c = blank_check("mechanical_punctuation", "重复标点", "red", "mechanical")
    if g == "narrative":
        c.update(applicable=False, message="叙事里的连续标点可能是语气，不自动报红。")
    else:
        mhits: list[dict[str, Any]] = []
        for p in check_paras:
            for m in MECHANICAL_PUNCT_RE.finditer(p["text"]):
                mhits.append({"line": p["line"], "text": snippet(p["text"], m.start(), m.end())})
        if mhits:
            c.update(flagged=True, value=len(mhits), display=f"{len(mhits)} 处", examples=gather_examples(mhits, examples_limit))
            c["message"] = "同一标点连打（如“。。”“，，”）。这几乎确定是输入手滑或校对遗漏，删到留一个即可。"
            c["advice"] = "只修重复的机械标点；不要顺手改感叹号、省略号等作者有意的语气标点。"
    checks.append(c)

    # R02 中英/数字混排空格不统一：同一篇里两种写法都用，且各出现不止一次
    c = blank_check("mixed_spacing", "中英/数字间空格混排", "red", "mechanical")
    spaced: list[dict[str, Any]] = []
    unspaced: list[dict[str, Any]] = []
    for p in paragraphs:
        t = p["text"]
        for m in re.finditer(r"[A-Za-z0-9][ \t\u3000]+[\u4e00-\u9fff]", t):
            spaced.append({"line": p["line"], "text": snippet(t, m.start(), m.end(), radius=8)})
        for m in re.finditer(r"(?:[A-Za-z0-9][\u4e00-\u9fff]|[\u4e00-\u9fff][A-Za-z0-9])", t):
            unspaced.append({"line": p["line"], "text": snippet(t, m.start(), m.end(), radius=8)})
    if len(spaced) >= 2 and len(unspaced) >= 2:
        examples = gather_examples(spaced[:examples_limit] + unspaced[:examples_limit], examples_limit)
        c.update(flagged=True, value=len(spaced) + len(unspaced),
                 display=f"带空格 {len(spaced)} 处 / 不带空格 {len(unspaced)} 处", examples=examples,
                 message="同一篇里既有“AI 工具”又有“AI工具”两种写法，且都不止一次，像输入或校对时没统一。",
                 advice="选一种本刊/本人习惯统一即可；代码名、品牌名、固定术语里的空格不按手滑改。")
    checks.append(c)

    # R03 中文标点前多余空格
    c = blank_check("space_before_punct", "标点前多余空格", "red", "mechanical")
    sb_hits: list[dict[str, Any]] = []
    for p in paragraphs:
        for m in re.finditer(r"[ \t\u3000]+[，。、；：！？）】》”’]", p["text"]):
            sb_hits.append({"line": p["line"], "text": snippet(p["text"], m.start(), m.end(), radius=8)})
    if sb_hits:
        c.update(flagged=True, value=len(sb_hits), display=f"{len(sb_hits)} 处", examples=gather_examples(sb_hits, examples_limit),
                 message="中文标点前多打了空格，属于排版手滑。",
                 advice="删掉标点前空格；Markdown 链接、代码里的空格不在此列（扫描时已处理）。")
    checks.append(c)

    # R04 空引号 / 空括号
    c = blank_check("empty_delimiters", "空引号 / 空括号", "red", "mechanical")
    ed_hits: list[dict[str, Any]] = []
    EMPTY_DELIM_RE = re.compile(r"“[ \t\u3000]*”|「[ \t\u3000]*」|『[ \t\u3000]*』|（[ \t\u3000]*）|\([ \t\u3000]*\)|【[ \t\u3000]*】|\[[ \t\u3000]*\]")
    for p in paragraphs:
        for m in EMPTY_DELIM_RE.finditer(p["text"]):
            ed_hits.append({"line": p["line"], "text": snippet(p["text"], m.start(), m.end(), radius=10)})
    if ed_hits:
        c.update(flagged=True, value=len(ed_hits), display=f"{len(ed_hits)} 处", examples=gather_examples(ed_hits, examples_limit),
                 message="发现空的成对引号/括号，像没填完或误触留下的。",
                 advice="删掉空壳，或补上本来要写的内容；若是有意的填空占位符则保留。")
    checks.append(c)

    surface_applicable = g != "narrative"

    # C01 模板开场：不再是红签！黄签=待功能复核；学术只记灰
    hits = scan_regex_list(check_paras, TEMPLATE_PATTERNS) if surface_applicable else []
    c = blank_check("template_open", "模板壳开场（待复核）", "yellow")
    if not surface_applicable:
        c.update(applicable=False, message="叙事不按模板开场扣分；套语可能是人物声口或类型反讽。")
    elif hits:
        tier = "gray" if g == "academic" else "yellow"
        c.update(flagged=True, tier=tier, value=len(hits), display=f"{len(hits)} 处", examples=gather_examples(hits, examples_limit))
        if g == "academic":
            c["message"] = "出现了常见开篇套式。学术引言里“随着……发展”有时只是交代背景，不能单凭句式判空；请继续看它是否很快落到具体问题、数据或文献。"
            c["advice"] = "只记录，不自动删。若后文确实落到具体研究对象，保留；若整段只有背景口号，再考虑改为直接起笔。"
        else:
            c["message"] = "出现了常见的“作文开头壳”。但它是待复核线索，不是错：后面如果紧跟具体对象或事实，壳可能不碍事；如果整段只有壳，才优先处理。"
            c["advice"] = "先看删去壳后信息是否减少。只是空转就删掉壳，从真正的主语、事实或问题写起；刻意仿写、反讽或引语保留。"
    checks.append(c)

    # C02 对举骨架：所有文类都是复核线索，绝非红签
    hits_count, hits = sentence_hits(check_sents, ANTITHESIS_PATTERNS) if surface_applicable else (0, [])
    c = blank_check("antithesis_frame", "对举骨架（待复核）", "yellow")
    if not surface_applicable:
        c.update(applicable=False, message="叙事里的对举可能是人物声口、金句或主题回响，不自动当病。")
    elif hits_count:
        dens = density(hits_count, han)
        strong = hits_count >= 2 and dens >= 0.7
        c.update(flagged=True, tier=_tier_for_soft_signal(strong, g), value=hits_count,
                 display=f"{hits_count} 句（{dens}/千字）", examples=gather_examples(hits, examples_limit))
        c["message"] = "出现了“不是……而是……”“与其说……不如说……”一类对比框架。对举本身可以是好修辞，也可以是人物价值观的真冲突或学术辨析，必须看功能。"
        c["advice"] = "逐句问：去掉对比壳后是否少了真信息、真取舍或真区别？只用来撑气势就直陈；真对比、定义、反讽、人物口吻保留。"
    checks.append(c)

    # C02B 口号对仗：一段里连用两套“先…再…”式顺口溜，尤其针对简介/宣传短文案
    slogan_hits: list[dict[str, Any]] = []
    if surface_applicable:
        for p in check_paras:
            t = p["text"]
            matched: list[tuple[int, int, str]] = []
            for label, pattern in SLOGAN_PATTERNS:
                for m in pattern.finditer(t):
                    # 同一段同一位置不重复记；不同句式分别记
                    if not any(abs(m.start() - s) < max(1, m.end() - m.start()) and label == lb for s, _, lb in matched):
                        matched.append((m.start(), m.end(), label))
            if len(matched) >= 2:
                matched.sort(key=lambda x: x[0])
                slogan_hits.append({
                    "line": p["line"],
                    "text": snippet(t, matched[0][0], matched[-1][1], radius=4),
                    "patterns": [x[2] for x in matched],
                })
    c = blank_check("slogan_cadence", "口号式对仗（待复核）", "yellow")
    if not surface_applicable:
        c.update(applicable=False, message="叙事里的顺口句式可能是人物口吻、俗语或反讽，不按口号扣分。")
    elif slogan_hits:
        tier = "gray" if g == "academic" else "yellow"
        c.update(flagged=True, tier=tier, value=len(slogan_hits),
                 display=f"{len(slogan_hits)} 段共 {sum(len(h['patterns']) for h in slogan_hits)} 套对仗",
                 examples=gather_examples(slogan_hits, examples_limit))
        c["message"] = "同一段里连用了两套以上对仗口号（如“先看文体，再动笔；有料才改，没料先补”）。读着顺口，但节奏是凑出来的，信息不一定比一句平常话多。简介、关于页、宣传短文案里最常见。"
        c["advice"] = "先删掉重复的对照节奏，用一句平常话直接说清“是什么、给谁用、跟别人有什么不同”。保留一个真需要步骤先后的说法可以，不要为了响把话凑成对；引语、俗语、人物口吻保留。"
    checks.append(c)

    # C03 路标套话
    hits = scan_regex_list(check_paras, SIGNPOST_REGEXES) if surface_applicable else []
    c = blank_check("signpost_filler", "路标套话偏多（待复核）", "yellow")
    if not surface_applicable:
        c.update(applicable=False, message="叙事不查路标词；这些可能是人物口头禅。")
    elif hits:
        dens = density(len(hits), han)
        strong = len(hits) >= 3 and dens >= 1.5
        c.update(flagged=True, tier=_tier_for_soft_signal(strong, g), value=len(hits),
                 display=f"{len(hits)} 处（{dens}/千字）", examples=gather_examples(hits, examples_limit))
        if g == "academic":
            c["message"] = "记录到路标/承接词。学术写作里“首先/随后/最后”“综上所述/由此可见”常承担真实步骤、推导收束或章节连接，只作观察，不算问题。"
            c["advice"] = "只观察。逐个看它是否连接了真实次序或逻辑：承重就保留，不换同义词交差。"
        else:
            c["message"] = "“值得注意的是 / 事实上 / 这意味着 / 由此可见”这类路标偏多。有的承重，有的只是把话拖长。"
            c["advice"] = "逐个试删：删完关系仍清楚，才可拆；真正转折、因果、举例、步骤才保留。不要换一个同义词继续挂着。"
    checks.append(c)

    # C04 大词/空泛意象
    hits = scan_phrases(check_paras, BUZZWORDS) if surface_applicable else []
    c = blank_check("buzzwords", "大词与空泛意象（待复核）", "yellow")
    if not surface_applicable:
        c.update(applicable=False, message="叙事里的大词可能是题材词、主题回响或反讽；不按词表扣分。")
    elif hits:
        dens = density(len(hits), han)
        strong = (len(hits) >= 3 and dens >= 1.5) or len(hits) >= 4
        c.update(flagged=True, tier=_tier_for_soft_signal(strong, g), value=len(hits),
                 display=f"{len(hits)} 处（{dens}/千字）", examples=gather_examples(hits, examples_limit))
        if g == "academic":
            c["message"] = "记录到一些可能显得宏大的词。学术里“范式”“生态位”“桥梁”等常是学科术语或字面义，单靠词表不能判空。"
            c["advice"] = "只观察，不按词表替换。看它是不是术语/字面义/有具体所指；拿不准就保留并问作者。"
        else:
            c["message"] = "出现了“赋能、底层逻辑、星辰大海、里程碑、浪潮”等容易空泛的词或意象。它们可能是反讽、主题词，也可能只是借来撑气势。"
            c["advice"] = "不要按词表机械替换。先问它在这里是否字面义、学科术语、反讽或有具体所指；有则留，无则换成实际做的事/物或删。"
    checks.append(c)

    # C05 设问带货
    hits_count, hits = sentence_hits(check_sents, QUESTION_PATTERNS) if surface_applicable else (0, [])
    c = blank_check("question_hooks", "设问带货（待复核）", "yellow")
    if not surface_applicable:
        c.update(applicable=False, message="叙事中反问、设问常是声口；不自动报。")
    elif hits_count:
        strong = hits_count >= 2
        c.update(flagged=True, tier=_tier_for_soft_signal(strong, g), value=hits_count,
                 display=f"{hits_count} 句", examples=gather_examples(hits, examples_limit))
        c["message"] = "出现了先抛钩子再自答的设问。有时能拉近距离，连续用会像营销文案；研究问题、科普引导、访谈提问也可能是真问题。"
        c["advice"] = "只在纯装饰、设问后只接空泛口号时改直陈；真问题、教材引导和作者刻意声调保留。"
    checks.append(c)

    # C06 冒号先抛结论（跳过结构化摘要标签）
    hits: list[dict[str, Any]] = []
    if surface_applicable:
        for s in check_sents:
            if STRUCTURED_LABEL_RE.match(s["text"].strip()):
                continue
            m = COLON_TRIGGER_RE.search(s["text"])
            if m:
                hits.append({"line": s["line"], "text": snippet(s["text"])})
    c = blank_check("colon_punchline", "冒号先抛结论（待复核）", "yellow")
    if not surface_applicable:
        c.update(applicable=False, message="叙事不查这一项。")
    elif hits:
        dens = density(len(hits), han)
        strong = (len(hits) >= 2 and dens >= 0.6) or len(hits) >= 3
        c.update(flagged=True, tier=_tier_for_soft_signal(strong, g), value=len(hits),
                 display=f"{len(hits)} 句（{dens}/千字）", examples=gather_examples(hits, examples_limit))
        c["message"] = "出现“核心是：”“答案很简单：”这类先端判断的冒号句。有的确实用于抖包袱，有的只是制造深刻感。"
        c["advice"] = "若只是把普通陈述换个冒号说，改成直陈；若承担强调、清单、术语定义、真正的悬念，保留。结构化摘要的“方法：/结果：”不在此列。"
    checks.append(c)

    # C07 顿号长链 / 分号连珠
    enu_hits: list[dict[str, Any]] = []
    max_dunhao = 0
    if surface_applicable:
        for s in check_sents:
            t = s["text"]
            dun = t.count("、")
            semi = t.count("；") + t.count(";")
            max_dunhao = max(max_dunhao, dun)
            if dun >= 4 or semi >= 2:
                enu_hits.append({"line": s["line"], "text": snippet(t), "dunhao": dun, "semicolon": semi})
    c = blank_check("long_enumeration", "顿号长链 / 分号连珠（待复核）", "yellow")
    if not surface_applicable:
        c.update(applicable=False, message="叙事不查列举密度。")
    elif enu_hits:
        strong = len(enu_hits) >= 2 or max_dunhao >= 6
        c.update(flagged=True, tier=_tier_for_soft_signal(strong, g), value=len(enu_hits),
                 display=f"{len(enu_hits)} 句（最长顿号链 {max_dunhao} 个）", examples=gather_examples(enu_hits, examples_limit))
        c["message"] = "有的句子一口气串了很多并列项或分句。并列本身不是错，学术纳入标准、变量清单、法规条文、技术分类都可能需要。"
        c["advice"] = "先看并列项是否各自带真信息、是否必须完整。空转的同类项可并；有信息增量的清单、术语序列、条件枚举原样保留，别为好看删项。"
    checks.append(c)

    # C08 小标题密度
    c = blank_check("heading_density", "小标题密度", "yellow")
    if subheads:
        han_per_sub = han / len(subheads)
        strong = (len(subheads) >= 3 and han_per_sub < 120) or (len(subheads) >= 2 and han_per_sub < 65)
        examples = [{"line": h["line"], "text": "+" * h["level"] + " " + snippet(h["text"], limit=50)} for h in subheads[:examples_limit]]
        if g == "academic":
            c.update(flagged=True, tier="gray", value=round(han_per_sub, 1),
                     display=f"{len(subheads)} 个下级标题，平均每 {han_per_sub:.0f} 字一个", examples=examples)
            c["message"] = "学术稿常按摘要、引言、方法、结果、讨论、结论分节，标题密度只作分区记录，不判“碎”。"
            c["advice"] = "只观察，不自动并节、删标题；除非作者明确要求整理结构。"
        elif strong and g in ("opinion", "general"):
            c.update(flagged=True, tier="yellow", value=round(han_per_sub, 1),
                     display=f"{len(subheads)} 个下级标题，平均每 {han_per_sub:.0f} 字一个", examples=examples)
            c["message"] = "小标题相对正文偏密，像把短文切成了很多小抽屉。也可能只是操作手册或技术文档，需要先判断文体。"
            c["advice"] = "先过功能判定：操作文档需频繁跳转时保留；只是同类内容被切碎时才可合并相邻小节。"
        elif han >= 120:
            c.update(flagged=True, tier="gray", value=round(han_per_sub, 1),
                     display=f"{len(subheads)} 个下级标题，平均每 {han_per_sub:.0f} 字一个")
            c["message"] = "记录了小标题密度，目前没有到要提醒的程度。"
            c["advice"] = "只观察，不改结构。"
    checks.append(c)

    # C09 段首起手式
    substantive = [p for p in check_paras if visible_len(p["text"]) >= 8]
    opener_hits: list[dict[str, Any]] = []
    if surface_applicable:
        for p in substantive:
            m = OPENER_RE.match(p["text"])
            if m:
                opener_hits.append({"line": p["line"], "text": snippet(p["text"], 0, min(len(p["text"]), 32))})
    c = blank_check("paragraph_openers", "段落起手雷同（待复核）", "yellow")
    if not surface_applicable:
        c.update(applicable=False, message="叙事段首常随人物视角与节奏变化，不查路标起手。")
    elif opener_hits:
        ratio = len(opener_hits) / max(1, len(substantive))
        strong = len(opener_hits) >= 3 and ratio >= 0.35
        c.update(flagged=True, tier=_tier_for_soft_signal(strong, g), value=len(opener_hits),
                 display=f"{len(opener_hits)} 段（占可计段落 {ratio:.0%}）", examples=gather_examples(opener_hits, examples_limit))
        if g == "academic":
            c["message"] = "记录到若干段落以连接词开头。学术段落用路标交代论证层次很常见，是否多余需看它是否真的标示转折/递进。"
            c["advice"] = "只观察，不自动删段首词；真实层次保留。"
        else:
            c["message"] = "偏多的段落用连接词开头，读起来像每段都在套同一个起手动作；步骤说明、分点汇报可能确实需要。"
            c["advice"] = "真需要标明次序或转折的保留；只是把同一段话拆开撑门面的路标才删，让段落从事物本身起头。"
    checks.append(c)

    # 学术专属：来源/创新性宣称线索（黄签=待作者核，不是判罪）
    if g == "academic":
        src_hits: list[dict[str, Any]] = []
        for s in check_sents:
            t = s["text"]
            if ATTRIBUTION_RE.search(t) and not CITATION_RE.search(t):
                src_hits.append({"line": s["line"], "text": snippet(t)})
        c = blank_check("academic_source", "归因句缺引文标记（待核）", "yellow", "academic_risk")
        if src_hits:
            c.update(flagged=True, value=len(src_hits), display=f"{len(src_hits)} 句", examples=gather_examples(src_hits, examples_limit))
            c["message"] = "这些句子声称“研究表明/数据显示/专家指出”，但同一句未见 [n] 或（作者, 年份）式引文标记。可能漏引，也可能引文在上下句；机器不会替你确认。"
            c["advice"] = "逐句核对是否真有必要来源：有就补上对应文献，没有依据就弱化或删去；绝不能替作者编引用。"
        checks.append(c)

        nov_hits: list[dict[str, Any]] = []
        for s in check_sents:
            if NOVELTY_RE.search(s["text"]):
                nov_hits.append({"line": s["line"], "text": snippet(s["text"])})
        c = blank_check("academic_novelty", "创新性/空白宣称（待核）", "yellow", "academic_risk")
        if nov_hits:
            c.update(flagged=True, value=len(nov_hits), display=f"{len(nov_hits)} 句", examples=gather_examples(nov_hits, examples_limit))
            c["message"] = "出现“首次/填补空白/尚无研究/颠覆性”等强创新宣称。真创新当然可以这样写，但必须能指出与前人工作的具体边界。"
            c["advice"] = "问作者：具体哪一项前人没做到？比较对象和依据在哪里？能指出就保留，不能就把宣称收回实际发现的阶段。"
        checks.append(c)

    # G01 句长节拍（灰签）
    lengths = [s["length"] for s in sentences_all if s["length"] >= 2]
    c = blank_check("sentence_rhythm", "句子节拍", "gray", "observation")
    if len(lengths) >= 10:
        mean = statistics.mean(lengths)
        cv = statistics.pstdev(lengths) / mean if mean else 0.0
        if g == "narrative":
            note = "叙事里长句、短句、单句成段常随场景与人物的呼吸变化，CV 只做记录，绝不能拿“均匀”当罪证。"
        elif cv < 0.28:
            note = "长短较齐，读感可能偏平；也可能只是定义、规格、学术表述本来就整齐。"
        elif cv > 0.85:
            note = "句长落差较大，短句很多或长句很长；不一定坏，看是否符合作者语气与文体。"
        else:
            note = "长短有起伏；也只代表节拍分布，不代表内容有人味。"
        c.update(flagged=True, value=round(cv, 3),
                 display=f"CV {cv:.2f}（均值 {mean:.1f} 字，{len(lengths)} 句）")
        c["message"] = note
        c["advice"] = "仅供观察。不要为了追求曲线好看去硬拆句、硬凑长短；读着顺、承担信息比数字重要。"
    checks.append(c)

    # G02 段落形状（灰签）
    para_lengths = [visible_len(p["text"]) for p in paragraphs if visible_len(p["text"]) >= 2]
    c = blank_check("paragraph_shape", "段落形状", "gray", "observation")
    if len(para_lengths) >= 4:
        mean = statistics.mean(para_lengths)
        cv = statistics.pstdev(para_lengths) / mean if mean else 0.0
        c.update(flagged=True, value=round(cv, 3),
                 display=f"{len(para_lengths)} 段，均长 {mean:.0f} 字，CV {cv:.2f}")
        c["message"] = "记录段落数量与长短差异。段落有长有短可能是对话、留白、意识流或正常的结构变化。"
        c["advice"] = "只观察，不自动并段或拆段。"
    checks.append(c)

    # G03 标点节拍（灰签）
    c = blank_check("punctuation_rhythm", "标点偏好", "gray", "observation")
    if han >= 120:
        dash = len(re.findall(r"——|—{2,}", prose))
        semi = prose.count("；") + prose.count(";")
        excl = prose.count("！") + prose.count("!")
        c.update(flagged=True, value={"dash": dash, "semicolon": semi, "exclamation": excl},
                 display=f"破折号 {density(dash, han)}/千字 · 分号 {density(semi, han)}/千字 · 感叹号 {density(excl, han)}/千字")
        c["message"] = "记录破折号、分号、感叹号的使用密度。不同作者、题材、模型习惯差别很大，没有统一标准。"
        c["advice"] = "只观察。除非某个标点密到影响呼吸感，否则不要按数字删；叙事里的标点是声口的一部分。"
    checks.append(c)

    # G04 比喻标记（灰签，只交人审）
    c = blank_check("metaphor_markers", "比喻/明喻标记", "gray", "observation")
    if han >= 120:
        mhits: list[dict[str, Any]] = []
        for p in check_paras:
            covered: list[tuple[int, int]] = []
            for rx in METAPHOR_PATTERNS:
                for m in rx.finditer(p["text"]):
                    a, b = m.span()
                    if any(a < y and b > x for x, y in covered):
                        continue
                    mhits.append({"line": p["line"], "text": snippet(p["text"], a, b)})
                    covered.append((a, b))
        c.update(flagged=True, value=len(mhits), display=f"{len(mhits)} 处（{density(len(mhits), han)}/千字）",
                 examples=gather_examples(mhits, examples_limit))
        c["message"] = "这里只数“像、仿佛、犹如”等比喻标记。比喻贴不贴切、是不是人物脑内联想、要不要留，机器判不了，要人读。"
        c["advice"] = "只列出来供人看，默认不改任何一个比喻；除非作者自己说这个比喻别扭。"
    checks.append(c)

    # G05 对白/引语占比（叙事观察）
    if g == "narrative":
        ratio = protected.get("quoted_chars", 0) / max(1, vis_total)
        c = blank_check("dialogue_share", "对白 / 引语占比", "gray", "observation")
        if han > 0:
            c.update(flagged=True, value=round(ratio, 3),
                     display=f"引号片段 {protected.get('quoted_spans', 0)} 处，内容约占 {ratio:.0%} 的可见字")
            c["message"] = "对白与引语常是人物声口、关系、潜台词的主要载体；占比高或低都不是错。"
            c["advice"] = "只观察。改叙述时先记下对白和口吻词，不能把它们洗成统一的转述。"
        checks.append(c)

    # G06 学术限定词画像（观察）
    if g == "academic":
        hh = len(count_hedges(prose))
        bb = len(count_boosters(prose))
        cc = len(CITATION_RE.findall(text))
        c = blank_check("hedging_profile", "限定词 / 强断言 / 引文画像", "gray", "observation")
        if han > 0:
            c.update(flagged=True, value={"hedges": hh, "boosters": bb, "citations": cc},
                     display=f"限定/缓和词 {hh} 处 · 强断言词 {bb} 处 · 引文标记 {cc} 处")
            c["message"] = "限定词多不等于心虚，强断言多也不自动是错；关键看措辞强度是否匹配研究设计。这里只留底，改后 compare.py 会检查有没有悄悄把话说过头。"
            c["advice"] = "不要为了“简洁有力”删 hedge；不要把“可能相关/提示”升级成“证明/必然”。"
        checks.append(c)

    # G07 材料锚点清单（灰签：只清点，供正面五问核对“有没有具体材料”）
    c = blank_check("materials_ledger", "材料锚点清单", "gray", "observation")
    if han > 0:
        mat_numbers = re.findall(r"(?<![A-Za-z0-9_])\d+(?:[.,]\d+)?%?", prose)
        mat_cites = len(CITATION_RE.findall(text))
        mat_terms = sorted(set(LATIN_TERM_RE.findall(prose)))
        c.update(
            flagged=True,
            value={"numbers": len(mat_numbers), "citations": mat_cites, "latin_terms": mat_terms},
            display=f"数字/百分比 {len(mat_numbers)} 处 · 引文标记 {mat_cites} 个 · 英文术语/缩写 {len(mat_terms)} 种",
            message="这里只清点容易指认的硬锚点：数字、百分比、引文标记、英文术语/缩写。它们不是“有料”的充分条件——数字可能空转，真正的场景、动作、判断也不一定长得像数字。",
            advice="只作正面五问的辅助：如果一篇议论/学术稿连这些也很少，不代表一定空；如果很多，也要看它们是否真的支撑了判断。叙事稿不靠数字堆人味。",
        )
    checks.append(c)

    zones: dict[str, int] = {}
    for p in paragraphs:
        z = p.get("zone", "body")
        zones[z] = zones.get(z, 0) + len(HAN_RE.findall(p["text"]))
    stats = {
        "han": han,
        "visible_chars": vis_total,
        "sentences": len(sentences_all),
        "paragraphs": len(paragraphs),
        "headings_total": len(headings),
        "subheadings": len(subheads),
        "short_sample": han < 120,
        "quoted_spans": protected.get("quoted_spans", 0),
        "quoted_chars": protected.get("quoted_chars", 0),
        "citations": len(CITATION_RE.findall(text)),
        "hedges": len(count_hedges(prose)),
        "boosters": len(count_boosters(prose)),
        "tone_particles": len(TONE_RE.findall(prose)),
        "zones": zones,
    }
    summary = {
        "red": sum(1 for x in checks if x["flagged"] and x["tier"] == "red"),
        "yellow": sum(1 for x in checks if x["flagged"] and x["tier"] == "yellow"),
        "gray": sum(1 for x in checks if x["flagged"] and x["tier"] == "gray"),
    }
    return checks, {
        "stats": stats, "summary": summary, "protected": protected,
        "zones": zones, "route": route,
    }


# ---------------------------------------------------------------------------
# 读稿、输出
# ---------------------------------------------------------------------------

def scan_document(path: Path, examples_limit: int, genre: str = "auto") -> dict[str, Any]:
    raw = read_text_file(path)
    is_md = path.suffix.lower() in (".md", ".markdown")
    meta = strip_markup(raw, is_md)
    prose = "\n".join(p["text"] for p in meta["paragraphs"])
    language = detect_language(prose)
    if not language["eligible"]:
        checks, computed = build_checks(raw, meta, examples_limit, genre)
        stats = computed["stats"]
        stats["short_sample"] = False
        stats["latin_letters"] = language["latin_letters"]
        stats["cjk_share"] = language["cjk_share_among_han_latin"]
        if language["reason_code"] == "latin":
            message = (
                f"检测到正文以拉丁字母为主（汉字 {language['han']} 个、拉丁字母 {language['latin_letters']} 个、"
                f"汉字占二者 {language['cjk_share_among_han_latin']:.1%}）。本技能只体检**简体中文**成稿；"
                "英语等拉丁语种论文有另一套学术修辞规范，套中文词表和阈值会产生假红签。"
                "所以本次不出红黄灰签、不改稿、不评估文风。"
            )
        elif language["reason_code"] == "kana_hangul":
            message = (
                f"检测到大量日文假名 / 韩文谚文（{language['kana_hangul']} 个），超出本技能只处理简体中文的范围。"
                "本次不出红黄灰签、不改稿、不评估文风。"
            )
        else:
            message = "没有检测到足够的简体中文正文，超出本技能范围。本次不出红黄灰签、不改稿、不评估文风。"
        return {
            "path": str(path.resolve()),
            "name": path.name,
            "format": path.suffix.lower().lstrip("."),
            "eligible": False,
            "language": language,
            "out_of_scope": {"code": language["reason_code"], "label": language["label"], "message": message},
            "route": {
                "genre": "out_of_scope", "label": "不适用（非简体中文正文）", "source": "language_guard", "confidence": "高",
                "evidence": [f"汉字 {language['han']}、拉丁字母 {language['latin_letters']}、假名/谚文 {language['kana_hangul']}"],
                "protections": [],
            },
            "zones": computed["zones"],
            "stats": stats,
            "summary": {"red": 0, "yellow": 0, "gray": 0},
            "protected": computed["protected"],
            "checks": [],
            "fingerprints": fingerprints(raw, prose),
        }
    checks, computed = build_checks(raw, meta, examples_limit, genre)
    computed["stats"]["latin_letters"] = language["latin_letters"]
    computed["stats"]["cjk_share"] = language["cjk_share_among_han_latin"]
    return {
        "path": str(path.resolve()),
        "name": path.name,
        "format": path.suffix.lower().lstrip("."),
        "eligible": True,
        "language": language,
        "route": computed["route"],
        "zones": computed["zones"],
        "stats": computed["stats"],
        "summary": computed["summary"],
        "protected": computed["protected"],
        "checks": checks,
        "fingerprints": fingerprints(raw, prose),
    }


TIER_TITLES = {
    "red": ("红签", "机械杂讯：几乎确定可安全处理，只修手滑，不碰语气标点"),
    "yellow": ("黄签", "待功能复核：可能是套路，也可能完全承重；不是错，不得按词表自动改"),
    "gray": ("灰签", "只观察 / 文体记录：不设标准、不自动改"),
}

ZONE_LABELS = {"abstract": "摘要", "body": "正文", "back_matter": "参考文献 / 附录等（不进文风统计）", "metadata": "元数据"}


def render_markdown(doc: dict[str, Any]) -> str:
    if not doc.get("eligible", True):
        oos = doc.get("out_of_scope", {})
        lang = doc.get("language", {})
        lines = [
            "# 去AI味 2.0 · 体检单（语言闸门）",
            "",
            f"- 稿件：`{doc['name']}`",
            f"- **未体检：{oos.get('label', '非简体中文正文')}**",
            f"- 语言画像：汉字 {lang.get('han', 0)} 个 · 拉丁字母 {lang.get('latin_letters', 0)} 个 · 假名/谚文 {lang.get('kana_hangul', 0)} 个",
            "",
            oos.get("message", "本技能只处理简体中文成稿。"),
            "",
            "> 这不是对文稿质量的否定，只是**尺子不匹配**：没有对非中文正文套用中文词表，也没有生成任何可供改写的“去 AI 味”提示。若需要英语论文润色，请改用专门的英文学术编辑流程。",
            "",
        ]
        return "\n".join(lines).rstrip() + "\n"
    st = doc["stats"]
    sm = doc["summary"]
    prot = doc["protected"]
    fp = doc["fingerprints"]
    route = doc.get("route", {"genre": "general", "label": "通用", "source": "legacy", "confidence": "未知", "evidence": [], "protections": GENRE_PROTECTIONS["general"]})
    lines: list[str] = []
    lines.append("# 去AI味 2.0 · 体检单（分文体）")
    lines.append("")
    lines.append(f"- 稿件：`{doc['name']}`")
    lines.append(f"- **文类路由：{route['label']}**（{route['confidence']}；来源：{'自动识别' if route['source'] == 'auto' else '手动指定'}）")
    if route.get("evidence"):
        lines.append(f"- 路由依据：{'；'.join(route['evidence'])}")
    lines.append(f"- 本稿保护项：{'、'.join(route.get('protections', []))}")
    if st.get("zones"):
        zparts = [f"{ZONE_LABELS.get(k, k)} {v} 字" for k, v in st["zones"].items() if v]
        lines.append(f"- 分区字数：{'；'.join(zparts)}")
    lines.append(f"- 体量：{st['han']} 个汉字 · {st['sentences']} 句 · {st['paragraphs']} 段 · {st['subheadings']} 个下级标题")
    lines.append("- 说明：这不是 AI 检测报告，不判断作者身份，也不给“AI 概率”。红签只修机械手滑；黄签是待复核线索，不是错；灰签只记录。")
    lines.append("")
    if st["short_sample"]:
        lines.append("> 样本偏短（不足 120 个汉字）：密度类信号只看词句，不急着下判断。")
        lines.append("")
    lines.append("## 先说结论（只是表面层）")
    lines.append("")
    if sm["red"] or sm["yellow"]:
        lines.append(f"表面层记录到 **{sm['red']} 条机械杂讯、{sm['yellow']} 条待复核线索**。这些都不是定罪：先逐条做功能判定（承重 / 装饰 / 误伤），只有确认空转且删后不丢信息的才动。")
    else:
        lines.append("表面层没有抓到手滑杂讯或待复核提醒。注意：**表面干净不等于有血肉**，仍然必须做下面的正面五问；空壳稿可能在这一步一条红黄都不报。")
    lines.append("")
    lines.append("## 模型接下来必须做的（脚本不会替你做）")
    lines.append("")
    lines.append("1. 按 `references/semantic-lens.md` 做**正面五问**：可替换吗？有锚点吗？有推进吗？分寸对吗？声口在不在？")
    lines.append("2. 若五问显示只有空壳、缺少具体事实/细节/依据/立场，**停手出《补料单》**，不要编经历、数字、例子或加口头禅。")
    lines.append("3. 若作者让改且稿件有可落地的锚点，按 `references/rewrite-playbook.md` 只改空转处；叙事/学术先看文类保护项。")
    lines.append("")
    tiers_order = ("red", "yellow", "gray")
    for tier in tiers_order:
        name, desc = TIER_TITLES[tier]
        group = [c for c in doc["checks"] if c["flagged"] and c["tier"] == tier]
        lines.append(f"## {name}（{desc}）")
        lines.append("")
        if not group:
            lines.append("无。")
            lines.append("")
            continue
        for c in group:
            lines.append(f"### {c['name']} — {c['display']}")
            lines.append("")
            if c["message"]:
                lines.append(c["message"])
                lines.append("")
            if c["advice"]:
                lines.append(f"怎么处理：{c['advice']}")
                lines.append("")
            if c.get("examples"):
                lines.append("原文例子：")
                lines.append("")
                for ex in c["examples"]:
                    lines.append(f"- 第 {ex['line']} 行：「{ex['text']}」")
                lines.append("")
    lines.append("## 绿区与指纹（改写时原样保留）")
    lines.append("")
    lines.append(
        f"- 行内代码 {prot['inline_code_spans']} 处；引号片段 {prot['quoted_spans']} 处（内容保留；叙事计入对白/声口，非叙事只在表面词句匹配时遮蔽，仍计入字数和指纹）；"
        f"围栏代码 {prot['fenced_code_lines']} 行；链接/网址 {prot['links']} 个；引用块 {prot['blockquote_lines']} 行；表格行 {prot['skipped_table_lines']} 行。"
    )
    lines.append(f"- 已绕开：参考文献/附录 {prot.get('skipped_back_matter_lines', 0)} 行；关键词、分类号等元数据 {prot.get('skipped_metadata_lines', 0)} 行。")
    lines.append(
        f"- 留底指纹：数字 {len(fp.get('numbers', []))} 个 · 引号原话 {len(fp.get('quotes', []))} 段 · 网址 {len(fp.get('urls', []))} 个 · "
        f"引文标记 {len(fp.get('citations', []))} 个 · 英文术语/缩写 {len(fp.get('latin_terms', []))} 个 · 限定/缓和词 {len(fp.get('hedges', []))} 个 · "
        f"强断言词 {len(fp.get('boosters', []))} 个 · 口吻语气词 {len(fp.get('tone_particles', []))} 个。"
    )
    lines.append("- 还有一类代码抓不住、但同样不能碰的东西：作者刻意的口语、方言、反讽、重复、短句、留白、独特比喻与人物声口。")
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def collect_targets(target: Path) -> list[Path]:
    if target.is_file():
        return [target]
    if target.is_dir():
        found: list[Path] = []
        for p in sorted(target.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in SUPPORTED_EXTS:
                continue
            rel_parts = p.relative_to(target).parts
            if any(part in SKIP_DIRS or part.startswith(".") for part in rel_parts[:-1]):
                continue
            found.append(p)
        return found
    raise FileNotFoundError(f"找不到目标：{target}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="去AI味 2.0 · 中文成稿分文体体检（附带非中文语言闸门）")
    parser.add_argument("target", help="一篇 .md/.txt 稿件，或包含稿件的目录")
    parser.add_argument("--format", choices=("md", "json"), default="md", help="输出格式，默认 md")
    parser.add_argument("--out", help="把结果写到指定文件（UTF-8）")
    parser.add_argument("--examples", type=int, default=3, help="每个检查项最多举几个例子，默认 3")
    parser.add_argument("--profile", "--genre", dest="genre", choices=("auto",) + GENRES, default="auto",
                        help="文类：auto(默认) / narrative / academic / opinion / general（--genre 为同义别名）")
    args = parser.parse_args(argv)

    target = Path(args.target)
    try:
        targets = collect_targets(target)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if not targets:
        print("目标里没有找到 .md / .markdown / .txt 稿件。", file=sys.stderr)
        return 2
    bad = [t for t in targets if t.suffix.lower() not in SUPPORTED_EXTS]
    if bad:
        print(f"暂不支持的文件类型：{bad[0].suffix}（请先另存为 .md 或 .txt）", file=sys.stderr)
        return 2

    docs = [scan_document(p, max(0, args.examples), args.genre) for p in targets]
    if args.format == "json":
        payload = {
            "tool": TOOL_NAME,
            "version": TOOL_VERSION,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "documents": docs,
        }
        rendered = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    else:
        rendered = "\n---\n\n".join(render_markdown(d).rstrip() for d in docs) + "\n"

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(rendered, encoding="utf-8")
        print(f"已写入 {out}")
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
