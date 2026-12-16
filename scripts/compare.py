#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""去AI味 2.1（小鱼人味）· 改动损益表与表面信号复查（原创实现，仅用 Python 标准库）。

读取 scan.py 生成的改前 / 改后 JSON：
- 先看“改动损益表”：数字、引语/对白、网址、引文、英文术语、hedge、强断言词、口吻语气词有没有丢失或被洗平；
- 再看红黄灰签变化；
- 输出 Markdown 或 JSON 复查单。
它不能证明原意完全没变，也不把“红黄签减少”当作成功；只是把可机械核对的得失摆出来。
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

TOOL_NAME = "qu-ai-wei-xiaoyu.compare"
TOOL_VERSION = "2.1.0"
TIER_RANK = {"gray": 0, "yellow": 1, "red": 2}
TIER_LABEL = {"red": "红签", "yellow": "待复核", "gray": "灰签"}

KEY_LABELS = {
    "numbers": "数字",
    "quotes": "引号原话 / 对白",
    "urls": "网址",
    "citations": "引文标记",
    "latin_terms": "英文术语 / 缩写",
    "hedges": "限定 / 缓和词",
    "boosters": "强断言词",
    "tone_particles": "口吻语气词",
}
ALL_KEYS = ("numbers", "quotes", "urls", "citations", "latin_terms", "hedges", "boosters", "tone_particles")


def load_docs(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("tool") not in ("qu-ai-wei-xiaoyu.scan", "xiaoyu-renwei.scan"):
        raise ValueError(f"{path.name} 不是小鱼人味扫描结果")
    docs = payload.get("documents")
    if not isinstance(docs, list) or not docs:
        raise ValueError(f"{path.name} 里没有体检记录")
    return docs


def counter_diff(before: list[str], after: list[str]) -> dict[str, Any]:
    b = Counter(before)
    a = Counter(after)
    missing = sorted((b - a).elements())
    added = sorted((a - b).elements())
    return {"before": len(before), "after": len(after), "missing": missing, "added": added, "ok": not missing and not added}


def describe_check(before: dict[str, Any] | None, after: dict[str, Any] | None) -> dict[str, Any]:
    b = before or {"id": (after or {}).get("id", "?"), "name": (after or {}).get("name", "?"), "flagged": False, "tier": "gray", "display": "", "value": 0}
    a = after or {"id": b["id"], "name": b["name"], "flagged": False, "tier": "gray", "display": "", "value": 0}
    bf, af = bool(b.get("flagged")), bool(a.get("flagged"))
    bt, at = b.get("tier", "gray"), a.get("tier", "gray")
    direction = "same"
    status = ""
    if bf and not af:
        if bt == "gray":
            status = "改后未再观察到（灰签不设达标）"
            direction = "neutral"
        else:
            status = "已消退"
            direction = "better"
    elif not bf and af:
        if at == "gray":
            status = "新观察项"
            direction = "neutral"
        else:
            status = "新出现"
            direction = "worse"
    elif bf and af:
        if TIER_RANK.get(at, 0) < TIER_RANK.get(bt, 0):
            status = f"降为{TIER_LABEL.get(at, at)}"
            direction = "better"
        elif TIER_RANK.get(at, 0) > TIER_RANK.get(bt, 0):
            status = f"升为{TIER_LABEL.get(at, at)}"
            direction = "worse"
        elif at == "gray":
            status = "仍在观察"
        else:
            if isinstance(b.get("value"), (int, float)) and isinstance(a.get("value"), (int, float)):
                if a["value"] < b["value"]:
                    status = "减少"
                    direction = "better"
                elif a["value"] > b["value"]:
                    status = "增多"
                    direction = "worse"
                else:
                    status = "持平"
            else:
                status = "仍存在"
    else:
        status = "未触发"
    return {
        "id": b["id"], "name": b.get("name") or a.get("name"), "category": (a.get("category") or b.get("category") or ""),
        "before_tier": bt if bf else "none", "after_tier": at if af else "none",
        "before_display": b.get("display", "") if bf else "—",
        "after_display": a.get("display", "") if af else "—",
        "status": status, "direction": direction,
    }


def _short_list(items: list[str], n: int = 6) -> str:
    return "、".join(f"「{x[:36]}」" for x in items[:n]) + ("…" if len(items) > n else "")


def build_balance(fp_diff: dict[str, dict[str, Any]], before_genre: str, after_genre: str) -> dict[str, Any]:
    """把清单差异翻译成“改动的得与失”。这里只提示机械可证的风险，不冒充文学裁判。"""
    critical: list[str] = []
    claim_risks: list[str] = []
    voice_risks: list[str] = []

    for key in ("numbers", "quotes", "urls", "citations"):
        d = fp_diff.get(key)
        if not d:
            continue
        if d["missing"]:
            critical.append(f"{KEY_LABELS[key]}少了 {len(d['missing'])} 个：{_short_list(d['missing'])}")
        if d["added"]:
            critical.append(f"{KEY_LABELS[key]}多了 {len(d['added'])} 个：{_short_list(d['added'])}（查是否误加/编造）")

    lt = fp_diff.get("latin_terms")
    if lt and lt["missing"]:
        critical.append(f"英文术语 / 缩写少了 {len(lt['missing'])} 个：{_short_list(lt['missing'])}（查是否把术语换了同义词或删了定义）")

    academic = before_genre == "academic" or after_genre == "academic"
    narrative = before_genre == "narrative" or after_genre == "narrative"

    if academic:
        he = fp_diff.get("hedges")
        if he and he["missing"]:
            claim_risks.append(f"限定 / 缓和词少了 {len(he['missing'])} 个：{_short_list(he['missing'])}（可能把结论说过头）")
        bo = fp_diff.get("boosters")
        if bo and bo["added"]:
            claim_risks.append(f"强断言词多了 {len(bo['added'])} 个：{_short_list(bo['added'])}（检查结论强度是否超过研究设计）")

    if narrative:
        tp = fp_diff.get("tone_particles")
        if tp and tp["missing"]:
            voice_risks.append(f"口吻语气词少了 {len(tp['missing'])} 个：{_short_list(tp['missing'])}（确认不是把人物声口磨平）")
        if tp and tp["added"]:
            voice_risks.append(f"口吻语气词多了 {len(tp['added'])} 个：{_short_list(tp['added'])}（确认不是硬加口癖装人味）")

    flattening_risk = bool(critical or claim_risks or voice_risks)
    return {
        "critical_losses": critical,
        "claim_risks": claim_risks,
        "voice_risks": voice_risks,
        "flattening_risk": flattening_risk,
    }


def build_report(b: dict[str, Any], a: dict[str, Any]) -> dict[str, Any]:
    if b.get("eligible", True) is False or a.get("eligible", True) is False:
        return {
            "out_of_scope": True,
            "before": {"name": b.get("name"), "stats": b.get("stats"), "summary": b.get("summary"), "route": b.get("route"), "eligible": b.get("eligible", True)},
            "after": {"name": a.get("name"), "stats": a.get("stats"), "summary": a.get("summary"), "route": a.get("route"), "eligible": a.get("eligible", True)},
            "checks": [], "fingerprints": {},
            "balance": {"critical_losses": [], "claim_risks": [], "voice_risks": [], "flattening_risk": False},
        }
    checks_b = {c["id"]: c for c in b.get("checks", [])}
    checks_a = {c["id"]: c for c in a.get("checks", [])}
    ids: list[str] = []
    for c in b.get("checks", []):
        if c["id"] not in ids:
            ids.append(c["id"])
    for c in a.get("checks", []):
        if c["id"] not in ids:
            ids.append(c["id"])
    rows: list[dict[str, Any]] = []
    for cid in ids:
        cb, ca = checks_b.get(cid), checks_a.get(cid)
        if (cb and cb.get("flagged")) or (ca and ca.get("flagged")):
            rows.append(describe_check(cb, ca))
        elif cb and ca and cb.get("display") != ca.get("display"):
            d = describe_check(cb, ca)
            d["status"] = "数值变化"
            rows.append(d)

    fp_b, fp_a = b.get("fingerprints", {}), a.get("fingerprints", {})
    present_keys = [k for k in ALL_KEYS if k in fp_b or k in fp_a]
    fp_diff = {key: counter_diff(fp_b.get(key, []), fp_a.get(key, [])) for key in present_keys}
    bg = (b.get("route") or {}).get("genre", "general")
    ag = (a.get("route") or {}).get("genre", "general")
    balance = build_balance(fp_diff, bg, ag)
    return {
        "before": {"name": b.get("name"), "stats": b.get("stats"), "summary": b.get("summary"), "route": b.get("route")},
        "after": {"name": a.get("name"), "stats": a.get("stats"), "summary": a.get("summary"), "route": a.get("route")},
        "checks": rows,
        "fingerprints": fp_diff,
        "balance": balance,
    }


def _delta_text(d: dict[str, Any]) -> str:
    if d["ok"]:
        return "一致"
    parts: list[str] = []
    if d["missing"]:
        parts.append(f"少了 {len(d['missing'])}")
    if d["added"]:
        parts.append(f"多了 {len(d['added'])}")
    return "；".join(parts)


def render_markdown(rep: dict[str, Any]) -> str:
    if rep.get("out_of_scope"):
        lines = [
            "# 去AI味 2.1 · 复查单（语言闸门）",
            "",
            "- **未复查：改前或改后稿件不在本技能范围内（不是简体中文正文）。**",
            "- 本技能不对非中文文稿套用中文阈值，也不生成改动损益表；请改用对应语言的编辑流程。",
            "",
        ]
        return "\n".join(lines)
    b, a = rep["before"], rep["after"]
    bs, as_ = b["stats"], a["stats"]
    bal = rep.get("balance", {"critical_losses": [], "claim_risks": [], "voice_risks": [], "flattening_risk": False})
    lines: list[str] = []
    lines.append("# 去AI味 2.1 · 复查单（改动损益表）")
    lines.append("")
    br = b.get("route") or {}
    ar = a.get("route") or {}
    route_note = ""
    if br or ar:
        route_note = f"　｜　文类：{br.get('label', '未标注')} → {ar.get('label', '未标注')}"
    lines.append(f"- 改前：`{b['name']}`　{bs['han']} 汉字 / {bs['sentences']} 句 / {bs['paragraphs']} 段{route_note}")
    lines.append(f"- 改后：`{a['name']}`　{as_['han']} 汉字 / {as_['sentences']} 句 / {as_['paragraphs']} 段")
    lines.append("")
    lines.append("## 一、改动损益表（先看这个：有没有把锚点、证据或声口改丢）")
    lines.append("")
    lines.append("| 保留项 | 改前 | 改后 | 增减 |")
    lines.append("| --- | --- | --- | --- |")
    for key in ALL_KEYS:
        if key not in rep["fingerprints"]:
            continue
        d = rep["fingerprints"][key]
        lines.append(f"| {KEY_LABELS[key]} | {d['before']} | {d['after']} | {_delta_text(d)} |")
    lines.append("")
    if bal["critical_losses"]:
        lines.append("**⚠ 关键锚点 / 证据清单异常：**")
        lines.append("")
        for x in bal["critical_losses"]:
            lines.append(f"- {x}")
        lines.append("")
    if bal["claim_risks"]:
        lines.append("**⚠ 分寸 / 结论强度风险：**")
        lines.append("")
        for x in bal["claim_risks"]:
            lines.append(f"- {x}")
        lines.append("")
    if bal["voice_risks"]:
        lines.append("**⚠ 声口风险：**")
        lines.append("")
        for x in bal["voice_risks"]:
            lines.append(f"- {x}")
        lines.append("")
    if not bal["flattening_risk"]:
        lines.append("机械核对未见关键锚点、术语、限定词或口吻词净损失。注意：这只说明清单对得上，不等于意思、语气和潜台词没被悄悄改掉。")
        lines.append("")
    elif bal["critical_losses"]:
        lines.append("**提醒：可能有“洗平”风险——表面指标即使变好，也不能抵消具体锚点、引文或证据的丢失。**")
        lines.append("")

    lines.append("## 二、表面信号变化")
    lines.append("")
    lines.append("| 信号 | 改前 | 改后 | 变化 |")
    lines.append("| --- | --- | --- | --- |")
    new_warnings: list[str] = []
    better_count = 0
    for row in rep["checks"]:
        lines.append(f"| {row['name']} | {row['before_display']} | {row['after_display']} | {row['status']} |")
        if row["direction"] == "worse" and row["after_tier"] in ("red", "yellow"):
            new_warnings.append(row["name"])
        if row["direction"] == "better":
            better_count += 1
    lines.append("")
    lines.append("> 黄签是待复核线索，不是错误计数；红黄签减少只能说明表面提醒变少，不能单独当作改好的证据。")
    lines.append("")

    lines.append("## 三、结论")
    lines.append("")
    bsum, asum = b["summary"], a["summary"]
    b_warn = bsum["red"] + bsum["yellow"]
    a_warn = asum["red"] + asum["yellow"]
    if bal["critical_losses"]:
        lines.append("⚠ 改动损益表先亮了灯：有数字、引语/对白、网址、引文或术语对不上。先逐条核对——若不是作者明确同意删的，先补回/回退，再谈风格。")
    elif bal["claim_risks"] or bal["voice_risks"]:
        lines.append("⚠ 表面可能变干净了，但损益表提示分寸或声口有风险。请逐条核对并回退/修正，不要把“像人”或“流畅”建立在删 hedge、加口癖上。")
    elif new_warnings:
        lines.append("⚠ 改后出现了新的待复核提醒：" + "、".join(new_warnings) + "。可能是改写引入的新套路，建议回看对应句子，必要时回退这几处。")
    elif better_count and a_warn < b_warn:
        lines.append("表面待复核/机械提示减少，关键锚点与声口相关清单未见净损失。这只是机械层面的通过，仍需作者通读确认原意、逻辑、语气和潜台词没有被悄悄改掉。")
    elif a_warn == b_warn:
        lines.append("红签与待复核合计没有变化。可能改动太轻、只动了灰签，或者改写方向不对；对照上表决定要不要再改。")
    else:
        lines.append("红签与待复核合计没有减少。请对照上表看是哪些提醒还在，只处理确认空转的部分；不必为了数字把所有句子改一遍。")
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="去AI味 2.1 · 改动损益表与表面复查")
    parser.add_argument("before", help="改前体检 JSON")
    parser.add_argument("after", help="改后体检 JSON")
    parser.add_argument("--format", choices=("md", "json"), default="md")
    parser.add_argument("--out", help="结果写到指定文件")
    parser.add_argument("--index", type=int, default=0, help="目录体检有多篇时取第几篇，从 0 开始")
    args = parser.parse_args(argv)
    try:
        docs_b = load_docs(Path(args.before))
        docs_a = load_docs(Path(args.after))
        b, a = docs_b[args.index], docs_a[args.index]
    except Exception as exc:
        print(f"读取失败：{exc}", file=sys.stderr)
        return 2
    rep = build_report(b, a)
    if args.format == "json":
        rendered = json.dumps({"tool": TOOL_NAME, "version": TOOL_VERSION, **rep}, ensure_ascii=False, indent=2) + "\n"
    else:
        rendered = render_markdown(rep)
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
