"""build_paper_note.py 单元测试。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
