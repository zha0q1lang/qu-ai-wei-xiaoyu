# -*- coding: utf-8 -*-
"""去AI味 2.0 交付闸门自测：只依赖标准库。"""
from __future__ import annotations

import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import delivery_guard as dg  # noqa: E402


def _make_docx(path: Path, paragraphs: list[str]) -> None:
    """造一个最小可读 docx（只有 word/document.xml）用于测试抽取。"""
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{ns}"><w:body>{body}</w:body></w:document>'
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", xml)


class DeliveryGuardTests(unittest.TestCase):
    def test_detects_visible_markdown_residue(self):
        raw = "# 标题\n\n1. **把指标降下来。**后文\n*斜体*、`代码`、[链接](https://example.com)\n* 星号列表\n> 引用、~~删~~、| a | b |\n| --- | --- |\n"
        hits = dg.inspect_text(raw)
        kinds = {h["kind"] for h in hits}
        for k in ("heading", "bold_asterisk", "inline_code", "markdown_link", "bullet_star", "blockquote", "strike", "table_separator"):
            self.assertIn(k, kinds, k)

    def test_clean_markdown_output_has_no_residue(self):
        raw = "# 2026年度述职报告\n\n**述职岗位：**客服部主管\n\n## 一、今年主要做了什么\n\n1. **把重复咨询率降到15%以下。**后文保留。\n2. *把抽听听实。*不要星号。\n\n- 列表项带 `code` 和 [官网](https://example.com)\n\n> 引用文字\n\n```python\nprint('ok')  # 代码原样保留\n```\n"
        clean = dg.clean_markdown(raw)
        self.assertEqual(dg.inspect_text(clean), [])
        self.assertIn("2026年度述职报告", clean)
        self.assertIn("述职岗位：客服部主管", clean)
        self.assertIn("把重复咨询率降到15%以下。后文保留。", clean)
        self.assertIn("官网（https://example.com）", clean)
        self.assertIn("print('ok')", clean)
        self.assertNotIn("**", clean)
        self.assertNotIn("##", clean)

    def test_plain_text_with_numbers_is_not_false_positive(self):
        text = "2026年营收增长3.5%，计算 2*3=6，A/B 测试分组正常。\n"
        self.assertEqual(dg.inspect_text(text), [])

    def test_md_as_final_is_blocked_and_txt_passes(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            md = tmp / "report.md"
            md.write_text("# 标题\n\n正文。\n", encoding="utf-8")
            r = dg.inspect_file(md)
            self.assertFalse(r["ok"])
            self.assertIn(".md/.markdown", r["file_issue"])
            txt = tmp / "report.txt"
            txt.write_text("标题\n\n正文。\n", encoding="utf-8")
            self.assertTrue(dg.inspect_file(txt)["ok"])

    def test_docx_raw_stars_blocked_and_real_format_passes(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            bad = tmp / "bad.docx"
            _make_docx(bad, ["1. **把重复咨询率降到15%以下。**后文"])
            r = dg.inspect_file(bad)
            self.assertFalse(r["ok"])
            self.assertTrue(any(h["kind"] == "bold_asterisk" for h in r["hits"]))
            good = tmp / "good.docx"
            _make_docx(good, ["1. 把重复咨询率降到15%以下。后文"])
            self.assertTrue(dg.inspect_file(good)["ok"])

    def test_cli_fix_out_and_guard(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src = tmp / "工作稿.md"
            src.write_text("# 标题\n\n**重点句。**后文\n", encoding="utf-8")
            out = tmp / "成品.txt"
            self.assertEqual(dg.main([str(src), "--fix-out", str(out)]), 0)
            self.assertEqual(dg.inspect_text(out.read_text(encoding="utf-8")), [])
            self.assertEqual(dg.main([str(out)]), 0)
            self.assertEqual(dg.main([str(src)]), 1)
            # 不允许原地覆盖工作稿
            self.assertEqual(dg.main([str(src), "--fix-out", str(src)]), 2)


if __name__ == "__main__":
    unittest.main()
