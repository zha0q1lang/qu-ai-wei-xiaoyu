# -*- coding: utf-8 -*-
"""去AI味 2.0 自测：只依赖标准库。在技能根目录跑 python -m unittest discover -s tests -v"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import compare  # noqa: E402
import scan  # noqa: E402


def _doc(text: str, name: str = "稿.md", profile: str = "auto", markdown: bool = True) -> dict:
    meta = scan.strip_markup(text, markdown)
    checks, computed = scan.build_checks(text, meta, 3, profile)
    return {
        "name": name,
        "stats": computed["stats"],
        "summary": computed["summary"],
        "protected": computed["protected"],
        "route": computed["route"],
        "checks": checks,
        "fingerprints": scan.fingerprints(text),
    }


def _by_id(doc: dict) -> dict:
    return {c["id"]: c for c in doc["checks"]}


class MarkupAndSplitTests(unittest.TestCase):
    def test_markdown_code_links_blocks_are_protected(self):
        text = (
            "# 标题\n\n"
            "正文只有一句话。\n\n"
            "```python\n"
            "# 代码块里的伪标题不参与统计\n"
            "这不是A，而是B。值得注意的是：不要数这里。\n"
            "```\n\n"
            "行内样式写 `不是A，而是B` 也不算正文，[官网](https://example.com/a?x=1) 的文字保留。\n\n"
            "> 引用块里的众所周知不参与统计。\n\n"
            "| 这不是A，而是B | 表格不参与 |\n| --- | --- |\n"
        )
        meta = scan.strip_markup(text, True)
        prose = "\n".join(p["text"] for p in meta["paragraphs"])
        self.assertNotIn("值得注意的是", prose)
        self.assertNotIn("不是A", prose)
        self.assertNotIn("众所周知", prose)
        self.assertNotIn("表格不参与", prose)
        self.assertIn("官网", prose)
        self.assertEqual(len(meta["headings"]), 1)
        self.assertGreaterEqual(meta["protected"]["inline_code_spans"], 1)
        self.assertGreaterEqual(meta["protected"]["links"], 1)
        self.assertEqual(meta["protected"]["blockquote_lines"], 1)
        self.assertEqual(meta["protected"]["skipped_table_lines"], 2)

    def test_ascii_period_sentence_split_without_breaking_decimals(self):
        paragraphs = [{"line": 1, "text": "首先, 我们要定义问题. 准确率是 0.96 Å. 结果只适用于样本内. Really? Yes!"}]
        sents = scan.split_sentences(paragraphs)
        self.assertEqual(len(sents), 5)
        self.assertIn("0.96", sents[1]["text"])

    def test_quotes_are_kept_not_erased(self):
        text = "“都别吵了！”老周把茶缸往桌上一磕，“先让新来的说两句。”"
        meta = scan.strip_markup(text, False)
        self.assertEqual(len(meta["paragraphs"]), 1)
        self.assertIn("都别吵了", meta["paragraphs"][0]["text"])
        self.assertEqual(meta["protected"]["quoted_spans"], 2)
        self.assertGreater(meta["protected"]["quoted_chars"], 0)

    def test_chinese_numbered_headings_and_back_matter(self):
        text = (
            "一、研究背景\n\n"
            "这部分是正文，交代具体的研究对象、样本与范围，长度足够让统计看起来正常，不做无根据的断言。\n\n"
            "（二）研究方法\n\n"
            "1.1 数据来源\n\n"
            "数据来自三所学校的问卷，最终有效样本为二百零八份，具体口径见下文说明。\n\n"
            "参考文献\n\n"
            "[1] 张三. 综上所述, 这不是A, 而是B[J]. 2024.\n"
            "[2] 李四. 星辰大海与底层逻辑[M]. 2023.\n"
        )
        meta = scan.strip_markup(text, False)
        htexts = [h["text"] for h in meta["headings"]]
        self.assertIn("一、研究背景", htexts)
        self.assertIn("（二）研究方法", htexts)
        self.assertTrue(any(h.startswith("1.1") for h in htexts))
        self.assertGreaterEqual(meta["protected"]["skipped_back_matter_lines"], 2)
        prose = "\n".join(p["text"] for p in meta["paragraphs"])
        self.assertNotIn("综上所述", prose)
        self.assertNotIn("星辰大海", prose)

    def test_academic_contribution_and_data_statements_are_back_matter(self):
        text = (
            "# 摘要\n\n本研究比较了两种干预方案在真实课堂中的效果，样本与结果见正文。\n\n"
            "## 引言\n\n已有研究给出了不同结论[1]，我们把问题限定在课堂作业完成时间上。\n\n"
            "## 作者贡献声明\n\n张三负责研究设计、数据采集与初稿写作；李四负责统计分析与修改。综上所述，这不是A，而是B。\n\n"
            "## 数据可用性声明\n\n去标识化数据可依合理请求获取。\n\n"
            "## 利益冲突声明\n\n作者声明不存在利益冲突。\n\n"
            "## 参考文献\n\n[1] 示例作者. 示例标题[J]. 2024.\n"
        )
        meta = scan.strip_markup(text, True)
        prose = "\n".join(p["text"] for p in meta["paragraphs"])
        self.assertGreaterEqual(meta["protected"]["skipped_back_matter_lines"], 4)
        self.assertNotIn("张三负责研究设计", prose)
        self.assertNotIn("去标识化数据", prose)
        self.assertNotIn("利益冲突", prose)
        self.assertIn("我们把问题限定在课堂作业完成时间上", prose)


class GenreRoutingTests(unittest.TestCase):
    NOVEL = (
        "第一章 雨夜归来\n\n"
        "“你不是说今天赶不回来了吗？”她站在门口问，手里还攥着没拧干的抹布。\n\n"
        "“路上没堵。”他把伞往墙角一靠，笑道，“倒是你，怎么眼睛红红的？”\n\n"
        "她没答话，转身进了厨房，只丢下一句：“锅里有饭，自己盛吧。”\n\n"
        "他站在那儿，忽然想起十年前那个同样的雨夜，母亲也是这么背对着他，肩膀一抽一抽的。\n"
    )

    def test_demo_before_routes_to_opinion(self):
        doc = _doc((ROOT / "examples" / "demo-before.md").read_text(encoding="utf-8"))
        self.assertEqual(doc["route"]["genre"], "opinion")

    def test_obvious_novel_routes_to_narrative(self):
        doc = _doc(self.NOVEL)
        self.assertEqual(doc["route"]["genre"], "narrative")

    def test_explicit_profile_overrides_auto(self):
        doc = _doc((ROOT / "examples" / "demo-before.md").read_text(encoding="utf-8"), profile="academic")
        self.assertEqual(doc["route"]["genre"], "academic")
        self.assertEqual(doc["route"]["source"], "cli")
        self.assertEqual(doc["summary"]["yellow"], 0)

    def test_negative_pseudo_genre_rejected(self):
        with self.assertRaises(ValueError):
            scan.resolve_genre("正文", {"paragraphs": [], "headings": [], "protected": {}}, "marketing")

    def test_open_access_english_papers_are_out_of_scope_not_red_flagged(self):
        text = (
            "Abstract\n\n"
            "Large language models are increasingly used in scientific writing. "
            "Here we provide a systematic analysis of style, hedging, and citation practice across open-access papers.\n\n"
            "Introduction\n\n"
            "Although previous work has examined readability, the role of genre-specific conventions remains unclear. "
            "We hypothesised that academic prose would retain signposts and passive voice.\n"
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "paper-en.txt"
            p.write_text(text, encoding="utf-8")
            doc = scan.scan_document(p, 3, "auto")
            self.assertFalse(doc["eligible"])
            self.assertEqual(doc["out_of_scope"]["code"], "latin")
            self.assertEqual(doc["checks"], [])
            self.assertEqual(doc["summary"], {"red": 0, "yellow": 0, "gray": 0})
            md = scan.render_markdown(doc)
            self.assertIn("未体检", md)
            self.assertIn("不改稿", md)
            self.assertNotIn("空引号", md)

    def test_japanese_or_korean_prose_is_gated(self):
        lang = scan.detect_language("これは日本語の文章です。ひらがなとカタカナがたくさんあります。漢字もあります。" * 3)
        self.assertFalse(lang["eligible"])
        self.assertEqual(lang["reason_code"], "kana_hangul")

    def test_chinese_with_english_terms_remains_eligible(self):
        text = (
            "本文使用 GPT-4o、BERT-base 与 LLM-as-a-judge 三种基线，在三个公开数据集上比较准确率与 Calibration Error。"
            "实验结果显示，在低资源设定下差异并不稳定，需要更多样本才能判断哪一方案更可靠。"
        )
        lang = scan.detect_language(text)
        self.assertTrue(lang["eligible"])
        self.assertEqual(lang["label"], "简体中文")


class SurfaceScoringTests(unittest.TestCase):
    def test_template_text_is_yellow_not_error(self):
        doc = _doc((ROOT / "examples" / "demo-before.md").read_text(encoding="utf-8"))
        by = _by_id(doc)
        self.assertEqual(doc["summary"]["red"], 0)
        self.assertGreaterEqual(doc["summary"]["yellow"], 3)
        self.assertTrue(by["template_open"]["flagged"])
        self.assertEqual(by["template_open"]["tier"], "yellow")
        self.assertTrue(by["signpost_filler"]["flagged"])
        self.assertEqual(by["signpost_filler"]["tier"], "yellow")
        self.assertTrue(by["buzzwords"]["flagged"])
        self.assertTrue(by["antithesis_frame"]["flagged"])

    def test_narrative_surface_is_protected(self):
        text = (
            "第一章 星辰大海\n\n"
            "他握紧那把钥匙，心想：这不是一次普通的旅程，而是一场豪赌！\n\n"
            "“值得注意的是，你刚才差点死掉！”老张瞪着眼睛吼道。\n\n"
            "首先，星辰大海不是诗和远方；其次，底层逻辑也不是万能钥匙；最后，他笑了。\n"
        )
        doc = _doc(text, profile="narrative")
        by = _by_id(doc)
        self.assertEqual(doc["summary"]["red"], 0)
        self.assertEqual(doc["summary"]["yellow"], 0)
        for cid in ("template_open", "antithesis_frame", "signpost_filler", "buzzwords", "question_hooks", "colon_punchline", "long_enumeration", "heading_density", "paragraph_openers"):
            self.assertFalse(by[cid]["flagged"], cid)
        self.assertTrue(by["dialogue_share"]["flagged"])
        self.assertEqual(by["dialogue_share"]["tier"], "gray")

    def test_academic_phenomena_are_observation_or_academic_risks(self):
        text = (
            "# 摘要\n\n"
            "目的：评估工具效果。方法：采用随机对照试验，共纳入120名受试者。结果：差异无统计学意义。结论：尚不能认为有效。\n\n"
            "关键词：随机对照试验；统计显著性\n\n"
            "## 1 引言\n\n"
            "随着大规模开源数据集的发展, 代码模型能力提升[1]. 首先, 已有工作多关注准确率. 其次, 范式与生态问题被忽视. "
            "最后, 本文首次提出一种填补空白的方法. 研究表明, 该机制改变了行为. 我们的结果可能与记忆有关, 提示需要进一步验证. "
            "综上所述, 仍需在样本内谨慎解释这一相关性, 因为这并非因果关系, 而是相关关系的提示.\n"
        )
        doc = _doc(text, profile="academic")
        by = _by_id(doc)
        self.assertEqual(doc["route"]["genre"], "academic")
        self.assertEqual(doc["summary"]["red"], 0)
        self.assertEqual(doc["summary"]["yellow"], 2)  # 只应有：归因缺引文、创新性宣称
        self.assertEqual(by["template_open"]["tier"], "gray")
        self.assertEqual(by["signpost_filler"]["tier"], "gray")
        self.assertEqual(by["antithesis_frame"]["tier"], "gray")
        self.assertEqual(by["buzzwords"]["tier"], "gray")
        self.assertTrue(by["academic_source"]["flagged"])
        self.assertTrue(by["academic_novelty"]["flagged"])
        self.assertTrue(by["hedging_profile"]["flagged"])
        self.assertEqual(by["hedging_profile"]["tier"], "gray")

    def test_structured_abstract_labels_not_colon_punch(self):
        text = "# 摘要\n\n方法：采用问卷法，样本来自三所小学。结果：男生与女生在总分上未见显著差异。\n"
        doc = _doc(text, profile="opinion")
        by = _by_id(doc)
        self.assertFalse(by["colon_punchline"]["flagged"])

    def test_attribution_with_citation_not_flagged(self):
        text = "## 引言\n\n研究表明，间隔重复能够提高长期记忆成绩[1]。该研究共纳入三百名大学生，属于相关证据而非因果证明。\n"
        doc = _doc(text, profile="academic")
        by = _by_id(doc)
        self.assertFalse(by["academic_source"]["flagged"])

    def test_quotes_masked_for_non_narrative_surface(self):
        text = (
            "## 引言\n\n"
            "有人评论说：“在当今这个时代，我们必须赋能、抓手、闭环，这不是A而是B，难道不是吗？值得注意的是，……”\n\n"
            "上述引语来自网络评论，本文只研究对象本身，并给出具体的调查范围与样本口径，不做超出数据的推断。\n"
        )
        doc = _doc(text, profile="opinion")
        by = _by_id(doc)
        self.assertFalse(by["template_open"]["flagged"])
        self.assertFalse(by["antithesis_frame"]["flagged"])
        self.assertFalse(by["signpost_filler"]["flagged"])
        self.assertFalse(by["buzzwords"]["flagged"])
        self.assertFalse(by["question_hooks"]["flagged"])

    def test_clean_factual_text_not_overflagged(self):
        text = (
            "这套缓存方案把重复查询的次数降到了每周三次以内。\n\n"
            "如果上游数据迟迟不到，任务会继续等待；超时之后，调度器会记一条日志并重试。\n\n"
            "我们保留原来的限流阈值，是为了避免晚高峰把数据库压垮。"
        )
        doc = _doc(text)
        self.assertEqual(doc["summary"]["red"], 0)
        self.assertEqual(doc["summary"]["yellow"], 0)

    def test_mechanical_red_rules(self):
        text = "我们用了 AI 工具。后来大家把所有AI工具都换掉了。这个方法好 ，真的不错。。详见（）与“”。为了统一，我们后来也用 AI 工具来做记录。\n"
        doc = _doc(text, profile="general")
        by = _by_id(doc)
        self.assertTrue(by["mechanical_punctuation"]["flagged"])
        self.assertEqual(by["mechanical_punctuation"]["tier"], "red")
        self.assertTrue(by["mixed_spacing"]["flagged"])
        self.assertTrue(by["space_before_punct"]["flagged"])
        self.assertTrue(by["empty_delimiters"]["flagged"])
        for cid in ("mechanical_punctuation", "mixed_spacing", "space_before_punct", "empty_delimiters"):
            self.assertEqual(by[cid]["tier"], "red", cid)

    def test_narrative_does_not_flag_emphatic_punctuation(self):
        doc = _doc((ROOT / "examples" / "demo-before.md").read_text(encoding="utf-8"), profile="narrative")
        self.assertEqual(doc["summary"]["red"], 0)
        self.assertFalse(_by_id(doc)["mechanical_punctuation"]["applicable"])

    def test_headings_opinion_can_be_yellow(self):
        text = (
            "# 谈谈效率\n\n"
            "## 一、背景\n\n我们处在一个快速变化的环境里，工作效率问题逐渐受到更多讨论和关注。\n\n"
            "## 二、问题\n\n很多人每天处理大量重复事务，却很难说清时间究竟花在了哪里。\n\n"
            "## 三、办法\n\n记录每天最重要的三件事，并为每一件留出不被打扰的时间段，是值得一试的起点。\n"
        )
        doc = _doc(text, profile="opinion")
        by = _by_id(doc)
        self.assertTrue(by["heading_density"]["flagged"])
        self.assertEqual(by["heading_density"]["tier"], "yellow")

    def test_opinion_halfwidth_signposts_are_detected(self):
        text = "首先, 我们要看清问题本身究竟出在哪里. 其次, 要找到可以验证的具体事实和数字. 最后, 要把责任、期限和检查方式一并说清楚. 这些都是实际推进工作的基本步骤. This is a test."
        doc = _doc(text, profile="opinion")
        by = _by_id(doc)
        self.assertGreaterEqual(by["signpost_filler"]["value"], 3)
        self.assertTrue(by["signpost_filler"]["flagged"])
        self.assertEqual(by["signpost_filler"]["tier"], "yellow")


class SloganCopyTests(unittest.TestCase):
    """简介、About、宣传短文案也要体检；这一组就是旧简介翻车后补的教训。"""

    def test_old_github_about_is_flagged_as_slogan_cadence(self):
        doc = _doc("先看文体，再动笔；有料才改，没料先补。一个原创的简体中文成稿去 AI 味技能。", profile="opinion")
        by = _by_id(doc)
        self.assertTrue(by["slogan_cadence"]["flagged"])
        self.assertEqual(by["slogan_cadence"]["tier"], "yellow")
        self.assertEqual(by["slogan_cadence"]["value"], 1)
        self.assertIn("先看文体", by["slogan_cadence"]["examples"][0]["text"])

    def test_old_readme_bold_tagline_is_flagged(self):
        doc = _doc("# 去AI味\n\n**先看文体，再动笔；有料才改，没料先补。**\n\n一个原创的简体中文成稿体检与改写技能。", profile="opinion")
        by = _by_id(doc)
        self.assertTrue(by["slogan_cadence"]["flagged"])
        self.assertEqual(by["slogan_cadence"]["tier"], "yellow")

    def test_new_plain_intro_not_flagged(self):
        for text in (
            "把空话挑出来。真有料，咱们再动手。",
            "去AI味：把稿子里的空话挑出来。论文、小说、汇报分开看，没真东西就不硬改。",
        ):
            with self.subTest(text=text):
                doc = _doc(text, profile="opinion")
                self.assertFalse(_by_id(doc)["slogan_cadence"]["flagged"])

    def test_single_ordinary_pair_not_overflagged(self):
        text = (
            "先把问题说清楚，再谈怎么解决。遇到实在拿不准的情况，可以先问同事，也可以翻一下记录。"
            "这段话只是在交代正常步骤，并没有拿节奏撑场面。"
        )
        doc = _doc(text, profile="opinion")
        self.assertFalse(_by_id(doc)["slogan_cadence"]["flagged"])

    def test_narrative_and_academic_are_not_yellow_for_slogan(self):
        text = "先看文体，再动笔；有料才改，没料先补。"
        ndoc = _doc(text, profile="narrative")
        self.assertFalse(_by_id(ndoc)["slogan_cadence"]["flagged"])
        adoc = _doc("# 摘要\n\n" + text, profile="academic")
        c = _by_id(adoc)["slogan_cadence"]
        self.assertTrue(c["flagged"])
        self.assertEqual(c["tier"], "gray")


class FingerprintAndCompareTests(unittest.TestCase):
    def test_fingerprints_cover_anchors_and_cues(self):
        raw = "2026 年，采用 GPT-4o 的研究[1]称：可能相关，并非必然。有人评价：“终于能休息了。”详见 https://example.com/a 。啊，走吧。"
        fp = scan.fingerprints(raw)
        for n in ("2026", "4"):
            self.assertIn(n, fp["numbers"])
        self.assertIn("终于能休息了。", fp["quotes"])
        self.assertEqual(fp["urls"], ["https://example.com/a"])
        self.assertIn("[1]", fp["citations"])
        self.assertIn("GPT-4o", fp["latin_terms"])
        self.assertIn("可能相关", fp["hedges"])
        self.assertIn("必然", fp["boosters"])
        self.assertTrue(any(x in fp["tone_particles"] for x in ("啊", "吧")))

    def test_demo_improved_and_balance_clean(self):
        btext = (ROOT / "examples" / "demo-before.md").read_text(encoding="utf-8")
        atext = (ROOT / "examples" / "demo-after.md").read_text(encoding="utf-8")
        b, a = _doc(btext, "demo-before.md"), _doc(atext, "demo-after.md")
        rep = compare.build_report(b, a)
        for key in ("numbers", "quotes", "urls"):
            self.assertTrue(rep["fingerprints"][key]["ok"], key)
        self.assertLess(a["summary"]["red"] + a["summary"]["yellow"], b["summary"]["red"] + b["summary"]["yellow"])
        self.assertFalse(rep["balance"]["flattening_risk"])
        md = compare.render_markdown(rep)
        self.assertIn("改动损益表", md)
        self.assertNotIn("⚠", md)

    def test_missing_number_or_quote_flagged(self):
        btext = (ROOT / "examples" / "demo-before.md").read_text(encoding="utf-8")
        atext = (ROOT / "examples" / "demo-after.md").read_text(encoding="utf-8").replace("40 分钟", "四十分钟").replace("终于能拿来做正事了", "总算能歇会儿")
        rep = compare.build_report(_doc(btext, "before.md"), _doc(atext, "after.md"))
        self.assertFalse(rep["fingerprints"]["numbers"]["ok"])
        self.assertIn("40", rep["fingerprints"]["numbers"]["missing"])
        self.assertFalse(rep["fingerprints"]["quotes"]["ok"])
        self.assertTrue(rep["balance"]["critical_losses"])
        md = compare.render_markdown(rep)
        self.assertIn("⚠", md)
        self.assertIn("洗平", md)

    def test_academic_hedge_loss_and_booster_added_flagged(self):
        btxt = "## 引言\n\n本研究的结果可能与工作记忆有关，提示需要进一步验证，并不能证明因果关系。\n"
        atxt = "## 引言\n\n本研究的结果必然导致工作记忆提升，充分证明了两者之间的因果关系。\n"
        b, a = _doc(btxt, "b.md", "academic"), _doc(atxt, "a.md", "academic")
        rep = compare.build_report(b, a)
        self.assertTrue(rep["balance"]["claim_risks"])
        self.assertTrue(rep["balance"]["flattening_risk"])
        # 注意：改写后可能触发新 academic_novelty? 这句不一定；结论里可能出现 new warning 或 claim risk 的 ⚠
        md = compare.render_markdown(rep)
        self.assertIn("⚠", md)
        self.assertIn("结论强度", md)

    def test_narrative_voice_particle_loss_and_added_flagged(self):
        btxt = "“你回来啦，饭在锅里呢。”她把碗往桌上一放，笑着看他。"
        atxt = "她将碗放置在桌面上，并向他说明饭菜已准备完毕。"
        b, a = _doc(btxt, "b.md", "narrative"), _doc(atxt, "a.md", "narrative")
        rep = compare.build_report(b, a)
        self.assertTrue(rep["balance"]["voice_risks"])
        self.assertTrue(any("少了" in x for x in rep["balance"]["voice_risks"]))
        self.assertIn("⚠", compare.render_markdown(rep))
        # 反向：原文没有口癖，改写加一堆语气词也应提醒
        rep2 = compare.build_report(a, b)
        self.assertTrue(any("多了" in x for x in rep2["balance"]["voice_risks"]))

    def test_term_loss_flagged_even_if_red_yellow_drop(self):
        btxt = "## 引言\n\n本文使用 GPT-4o 与 BERT-base 作为基线，在三个数据集上比较。\n"
        atxt = "## 引言\n\n本文使用先进的大模型作为基线，在三个数据集上比较。\n"
        rep = compare.build_report(_doc(btxt, "b.md", "academic"), _doc(atxt, "a.md", "academic"))
        self.assertTrue(any("英文术语" in x for x in rep["balance"]["critical_losses"]))

    def test_compare_refuses_out_of_scope_pair(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "paper-en.txt"
            p.write_text("Abstract\n\n" + "This open-access paper reports a carefully controlled study of academic writing. " * 4, encoding="utf-8")
            doc = scan.scan_document(p, 3, "auto")
        rep = compare.build_report(doc, doc)
        self.assertTrue(rep.get("out_of_scope"))
        md = compare.render_markdown(rep)
        self.assertIn("未复查", md)
        self.assertNotIn("⚠", md)


class CliTests(unittest.TestCase):
    def test_cli_roundtrip_scan_and_compare(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            before = tmp / "before.json"
            after = tmp / "after.json"
            out = tmp / "report.md"
            self.assertEqual(scan.main([str(ROOT / "examples" / "demo-before.md"), "--format", "json", "--out", str(before)]), 0)
            self.assertEqual(scan.main([str(ROOT / "examples" / "demo-after.md"), "--profile", "opinion", "--format", "json", "--out", str(after)]), 0)
            payload = json.loads(before.read_text(encoding="utf-8"))
            self.assertEqual(payload["tool"], "qu-ai-wei-xiaoyu.scan")
            self.assertEqual(payload["version"], "2.0.0")
            self.assertEqual(payload["documents"][0]["route"]["genre"], "opinion")
            self.assertEqual(compare.main([str(before), str(after), "--out", str(out)]), 0)
            text = out.read_text(encoding="utf-8")
            self.assertIn("去AI味 2.0 · 复查单", text)
            self.assertIn("改动损益表", text)


if __name__ == "__main__":
    unittest.main()
