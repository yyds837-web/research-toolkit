"""build_paper_note.py 单元测试。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import build_paper_note as bpn  # noqa: E402


class TestBuildPaperNote(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "papers" / "notes").mkdir(parents=True)
        (self.root / "study" / "pdfs").mkdir(parents=True)
        self.sample_pdf = self.root / "study" / "pdfs" / "Chen2025.pdf"
        self.sample_pdf.write_bytes(b"%PDF-1.4 sample")

        self.curated_json = self.root / "study" / "curated.json"
        self.curated_json.write_text(
            json.dumps(
                [
                    {
                        "paper_id": "Chen2025",
                        "binder_system": "OPC-CSA",
                        "admixture_or_variable": "OPC:CSA = 7:3",
                        "dosage_or_level": "30% CSA",
                        "metric_name": "3d 累积水化热",
                        "metric_value": 168.4,
                        "metric_unit": "J/g",
                        "age_or_condition": "3 d",
                        "provenance": {
                            "file_path": str(self.sample_pdf),
                            "page_number": 7,
                        },
                    },
                    {
                        "paper_id": "Other2024",
                        "binder_system": "OPC",
                        "metric_name": "24h 抗压强度",
                        "metric_value": 42.0,
                        "metric_unit": "MPa",
                        "provenance": {"page_number": 5},
                    },
                ],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_scaffold_with_curated_json_and_index_sync(self) -> None:
        rc = bpn.main(
            [
                "--root",
                str(self.root),
                "scaffold",
                "--paper-id",
                "Chen2025",
                "--title",
                "OPC-CSA Early Hydration",
                "--authors",
                "Jincai Chen et al.",
                "--year",
                "2025",
                "--journal",
                "Materials, 18(11): 2559",
                "--doi",
                "10.3390/ma18112559",
                "--topic",
                "OPC-CSA 注浆材料",
                "--tags",
                "OPC-CSA, 水化热; 动力学",
                "--curated-json",
                str(self.curated_json),
            ]
        )
        self.assertEqual(rc, 0)

        note_path = self.root / "papers" / "notes" / "Chen2025.md"
        index_path = self.root / "papers" / "notes" / "INDEX.md"
        self.assertTrue(note_path.is_file())
        self.assertTrue(index_path.is_file())

        fm = bpn.parse_note_frontmatter(note_path)
        self.assertEqual(fm["paper_id"], "Chen2025")
        self.assertEqual(fm["year"], 2025)
        self.assertEqual(fm["curated_records"], 1)
        self.assertEqual(fm["pdf_path"], "study/pdfs/Chen2025.pdf")
        self.assertEqual(fm["tags"], ["OPC-CSA", "水化热", "动力学"])

        note_text = note_path.read_text(encoding="utf-8")
        self.assertIn("168.4", note_text)
        self.assertIn("p.7", note_text)
        self.assertNotIn("Other2024", note_text)

        index_text = index_path.read_text(encoding="utf-8")
        self.assertIn("`Chen2025`", index_text)
        self.assertIn("[笔记](Chen2025.md)", index_text)
        self.assertIn("10.3390/ma18112559", index_text)

    def test_scaffold_refuses_overwrite_by_default(self) -> None:
        note_path = self.root / "papers" / "notes" / "Chen2025.md"
        note_path.write_text("# 手写批注", encoding="utf-8")

        rc = bpn.main(
            [
                "--root",
                str(self.root),
                "scaffold",
                "--paper-id",
                "Chen2025",
                "--title",
                "New Title",
                "--year",
                "2025",
            ]
        )
        self.assertEqual(rc, 2)
        self.assertEqual(note_path.read_text(encoding="utf-8"), "# 手写批注")

    def test_scaffold_rejects_unsafe_paper_id(self) -> None:
        rc = bpn.main(
            [
                "--root",
                str(self.root),
                "scaffold",
                "--paper-id",
                "../evil",
                "--title",
                "Bad",
                "--year",
                "2025",
            ]
        )
        self.assertEqual(rc, 1)

    def test_validate_detects_missing_pdf_and_mismatched_id(self) -> None:
        bad_note = self.root / "papers" / "notes" / "Wang2023.md"
        bad_note.write_text(
            "\n".join(
                [
                    "---",
                    "paper_id: WrongId",
                    'title: "Test"',
                    "year: 2023",
                    'pdf_path: "study/pdfs/not_exists.pdf"',
                    'status: "draft"',
                    "---",
                    "",
                    "# Body TODO",
                ]
            ),
            encoding="utf-8",
        )

        report = bpn.validate_notes_dir(self.root / "papers" / "notes", self.root)
        self.assertFalse(report["healthy"])
        self.assertEqual(report["errors_count"], 2)
        self.assertGreaterEqual(report["warnings_count"], 2)

        rc = bpn.main(
            [
                "--root",
                str(self.root),
                "validate",
                "--notes-dir",
                "papers/notes",
                "--strict",
            ]
        )
        self.assertEqual(rc, 1)

    def test_validate_passes_clean_note(self) -> None:
        rc = bpn.main(
            [
                "--root",
                str(self.root),
                "scaffold",
                "--paper-id",
                "Chen2025",
                "--title",
                "Clean Note",
                "--year",
                "2025",
                "--doi",
                "10.3390/ma18112559",
                "--pdf",
                "study/pdfs/Chen2025.pdf",
                "--status",
                "reviewed",
            ]
        )
        self.assertEqual(rc, 0)
        report = bpn.validate_notes_dir(self.root / "papers" / "notes", self.root)
        self.assertTrue(report["healthy"])
        self.assertEqual(report["errors_count"], 0)

    def test_cross_drive_pdf_fallback_and_markdown_link_escaping(self) -> None:
        # 含空格与括号的 PDF 文件名
        tricky_pdf = self.root / "study" / "pdfs" / "Paper (2025) v1.pdf"
        tricky_pdf.write_bytes(b"%PDF-1.4")
        notes_dir = self.root / "papers" / "notes"

        md = bpn.render_note_markdown(
            paper_id="Space2025",
            title="Link Escaping Test",
            authors="Author",
            year=2025,
            journal="Journal",
            doi="10.1002/(SICI)1097",
            topic="Topic",
            tags=["A"],
            pdf_rel_path="study/pdfs/Paper (2025) v1.pdf",
            curated_records=[],
            notes_dir=notes_dir,
            root=self.root,
        )
        self.assertIn("Paper%20%282025%29%20v1.pdf", md)
        self.assertIn("10.1002/%28SICI%291097", md)

        # 模拟 Windows 跨盘符 os.path.relpath 抛出 ValueError 时回退到 file:// URI
        with mock.patch("os.path.relpath", side_effect=ValueError("different drives")):
            cross_md = bpn.render_note_markdown(
                paper_id="Cross2025",
                title="Cross Drive Test",
                authors="Author",
                year=2025,
                journal="Journal",
                doi="",
                topic="",
                tags=[],
                pdf_rel_path="study/pdfs/Paper (2025) v1.pdf",
                curated_records=[],
                notes_dir=notes_dir,
                root=self.root,
            )
            self.assertIn("](file://", cross_md)
            self.assertNotIn(" (", cross_md.split("本地 PDF")[1].splitlines()[0].split("](")[1])

            (notes_dir / "Cross2025.md").write_text(cross_md, encoding="utf-8")
            index_path, count = bpn.sync_notes_index(notes_dir, self.root)
            self.assertEqual(count, 1)
            index_text = index_path.read_text(encoding="utf-8")
            self.assertIn("[PDF](file://", index_text)
            self.assertIn("%282025%29", index_text)

    def test_frontmatter_inline_comments_multiline_lists_and_quoted_commas(self) -> None:
        note_path = self.root / "papers" / "notes" / "Template2025.md"
        note_path.write_text(
            "\n".join(
                [
                    "---",
                    "paper_id: Template2025 # 唯一 ID",
                    'title: "Mix #1 Hydration Study" # 标题注释',
                    "year: 2025 # 发表年份",
                    'doi: "10.3390/test123"',
                    'status: "draft" # draft | reviewed | cited',
                    "tags:",
                    "  - OPC-CSA",
                    '  - "early, hydration" # 带逗号与注释',
                    "  - OPC:CSA",
                    "---",
                    "",
                    "# Body",
                ]
            ),
            encoding="utf-8",
        )
        fm = bpn.parse_note_frontmatter(note_path)
        self.assertEqual(fm["paper_id"], "Template2025")
        self.assertEqual(fm["title"], "Mix #1 Hydration Study")
        self.assertEqual(fm["year"], 2025)
        self.assertEqual(fm["status"], "draft")
        self.assertEqual(fm["tags"], ["OPC-CSA", "early, hydration", "OPC:CSA"])

        report = bpn.validate_notes_dir(self.root / "papers" / "notes", self.root)
        self.assertTrue(report["healthy"], msg=report["notes"])

        # 测试行内数组的引号感知逗号拆分
        inline_fm = bpn.parse_note_frontmatter_text(
            '---\npaper_id: Inline2025\ntags: ["A, B", \'C, D\', plain] # tags comment\n---\n'
        )
        self.assertEqual(inline_fm["tags"], ["A, B", "C, D", "plain"])

    def test_parse_tags_chinese_enumeration_comma_and_yaml_escape_newlines(self) -> None:
        self.assertEqual(
            bpn.parse_tags("OPC-CSA、早期水化，动力学; 强度；OPC-CSA"),
            ["OPC-CSA", "早期水化", "动力学", "强度"],
        )
        escaped = bpn.yaml_escape('Line1\r\nLine2\t"Q"\\S')
        self.assertNotIn("\r", escaped)
        self.assertNotIn("\n", escaped)
        self.assertNotIn("\t", escaped)
        parsed = bpn.parse_note_frontmatter_text(f"---\ntitle: {escaped}\n---\n")
        self.assertEqual(parsed["title"], 'Line1 Line2 "Q"\\S')

    def test_max_rows_validation_bool_page_number_and_blank_title(self) -> None:
        with self.assertRaises(ValueError):
            bpn.summarize_curated_records([], max_rows=0)
        with self.assertRaises(ValueError):
            bpn.summarize_curated_records([], max_rows=-5)
        with self.assertRaises(ValueError):
            bpn.summarize_curated_records([], max_rows=True)  # type: ignore[arg-type]

        # bool page_number 不应被渲染为 p.True 或 p.1
        summary = bpn.summarize_curated_records(
            [
                {
                    "binder_system": "OPC",
                    "metric_name": "强度",
                    "metric_value": 40,
                    "metric_unit": "MPa",
                    "provenance": {"page_number": True},
                },
                {
                    "binder_system": "OPC",
                    "metric_name": "流动度",
                    "metric_value": 300,
                    "metric_unit": "mm",
                    "provenance": {"page_number": False},
                },
            ]
        )
        self.assertNotIn("p.True", summary)
        self.assertNotIn("p.False", summary)
        self.assertNotIn("p.1", summary)
        self.assertIn("未标注", summary)

        # CLI 校验空白 --title 与非法 --max-rows
        rc_blank_title = bpn.main(
            [
                "--root",
                str(self.root),
                "scaffold",
                "--paper-id",
                "BlankTitle2025",
                "--title",
                "   ",
                "--year",
                "2025",
            ]
        )
        self.assertEqual(rc_blank_title, 1)

        rc_bad_rows = bpn.main(
            [
                "--root",
                str(self.root),
                "scaffold",
                "--paper-id",
                "BadRows2025",
                "--title",
                "Valid Title",
                "--year",
                "2025",
                "--max-rows",
                "0",
            ]
        )
        self.assertEqual(rc_bad_rows, 1)

    def test_resilient_directory_scanning_for_dirs_and_non_utf8_files(self) -> None:
        notes_dir = self.root / "papers" / "notes"
        # 制造一个名为 *.md 的子目录与一个非 UTF-8 损坏文件，以及一篇正常笔记
        (notes_dir / "fake_dir.md").mkdir()
        (notes_dir / "broken_encoding.md").write_bytes(b"\xff\xfe\x80\x81")
        (notes_dir / "Good2025.md").write_text(
            "---\npaper_id: Good2025\ntitle: \"Good\"\nyear: 2025\nstatus: \"reviewed\"\ndoi: \"10.1/ok\"\n---\n# OK\n",
            encoding="utf-8",
        )

        index_path, count = bpn.sync_notes_index(notes_dir, self.root)
        self.assertTrue(index_path.is_file())
        self.assertEqual(count, 1)
        self.assertIn("Good2025", index_path.read_text(encoding="utf-8"))

        report = bpn.validate_notes_dir(notes_dir, self.root)
        self.assertFalse(report["healthy"])
        self.assertEqual(report["total_notes"], 2)
        self.assertEqual(report["valid_notes"], 1)
        by_file = {item["file"]: item for item in report["notes"]}
        self.assertIn("broken_encoding.md", by_file)
        self.assertFalse(by_file["broken_encoding.md"]["valid"])
        self.assertNotIn("fake_dir.md", by_file)

    def test_note_template_cli_example_uses_scaffold_subcommand(self) -> None:
        template_path = SCRIPT_DIR.parent / "references" / "note-template.md"
        text = template_path.read_text(encoding="utf-8")
        self.assertIn("build_paper_note.py scaffold --curated-json", text)
        self.assertNotIn("build_paper_note.py --curated-json", text)


if __name__ == "__main__":
    unittest.main()
