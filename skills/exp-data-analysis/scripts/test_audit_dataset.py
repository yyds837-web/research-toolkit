"""audit_dataset.py 单元测试。"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import audit_dataset  # noqa: E402


class TestAuditDataset(unittest.TestCase):
    def _write_csv(self, directory: Path, name: str, content: str) -> Path:
        path = directory / name
        path.write_text(content, encoding="utf-8-sig")
        return path

    def test_clean_dataset_has_zero_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rows = ["exp_id,fluidity_mm,strength_mpa,note"]
            for i in range(1, 21):
                rows.append(f"{i},{390 + (i % 5) * 5},{35.0 + (i % 4) * 0.4:.1f},正常")
            csv_path = self._write_csv(Path(tmp), "clean.csv", "\n".join(rows) + "\n")
            report = audit_dataset.audit_csv(csv_path)
            self.assertEqual(report["total_rows"], 20)
            self.assertEqual(report["warnings_count"], 0)
            self.assertEqual(report["duplicate_rows"], [])

    def test_detects_decimal_outlier_censored_non_numeric_and_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = self._write_csv(
                Path(tmp),
                "dirty.csv",
                (
                    "exp_id,additive_g,fluidity_mm\n"
                    "1,0.9,380\n"
                    "2,0.8,390\n"
                    "3,1.0,>400\n"
                    "4,0.9,无\n"
                    "5,9.0,410\n"
                    "6,1.1,\n"
                    "1,0.9,380\n"
                ),
            )
            report = audit_dataset.audit_csv(csv_path, ratio_threshold=5.0)
            self.assertEqual(len(report["duplicate_rows"]), 1)
            self.assertEqual(report["duplicate_rows"][0]["row_number"], 8)

            by_col = {c["column"]: c for c in report["columns"]}
            additive = by_col["additive_g"]
            self.assertTrue(additive["is_numeric"])
            self.assertEqual(len(additive["magnitude_outliers"]), 1)
            self.assertEqual(additive["magnitude_outliers"][0]["id"], "5")
            self.assertEqual(additive["magnitude_outliers"][0]["value"], 9.0)

            fluidity = by_col["fluidity_mm"]
            self.assertEqual(fluidity["missing_count"], 1)
            self.assertEqual(len(fluidity["censored_values"]), 1)
            self.assertEqual(fluidity["censored_values"][0]["value"], ">400")
            self.assertEqual(len(fluidity["non_numeric_anomalies"]), 1)
            self.assertEqual(fluidity["non_numeric_anomalies"][0]["value"], "无")

    def test_cli_json_output_and_markdown_rendering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = self._write_csv(
                Path(tmp),
                "sample.csv",
                (
                    "id,val\n"
                    "A1,10\n"
                    "A2,12\n"
                    "A3,11\n"
                    "A4,10.5\n"
                    "A5,110\n"
                ),
            )
            out_json = Path(tmp) / "report.json"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT_DIR / "audit_dataset.py"),
                    str(csv_path),
                    "--format",
                    "json",
                    "--output",
                    str(out_json),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            parsed = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(parsed["warnings_count"], 1)

            md = audit_dataset.render_markdown(parsed)
            self.assertIn("疑似小数点/数量级异常", md)
            self.assertIn("A5", md)


if __name__ == "__main__":
    unittest.main()
