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

    def test_duplicate_headers_and_jagged_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = self._write_csv(
                Path(tmp),
                "jagged_dup.csv",
                (
                    "id,val,val\n"
                    "S1,10,100\n"
                    "S1,10,100,extra_cell\n"
                    "S2,20\n"
                    "S1,10,100\n"
                ),
            )
            report = audit_dataset.audit_csv(csv_path)
            self.assertEqual(report["total_rows"], 4)
            self.assertEqual(report["total_columns"], 3)
            self.assertEqual(len(report["duplicate_headers"]), 1)
            self.assertEqual(report["duplicate_headers"][0]["original_name"], "val")
            self.assertEqual(report["duplicate_headers"][0]["assigned_name"], "val#2")

            # 第 3 行多一列，第 4 行少一列
            self.assertEqual(len(report["jagged_rows"]), 2)
            self.assertEqual(report["jagged_rows"][0]["row_number"], 3)
            self.assertEqual(report["jagged_rows"][0]["actual_columns"], 4)
            self.assertEqual(report["jagged_rows"][1]["row_number"], 4)
            self.assertEqual(report["jagged_rows"][1]["actual_columns"], 2)

            # 第 3 行带 extra_cell 不应与第 2 行误判为重复；仅第 5 行与第 2 行完全重复
            self.assertEqual(len(report["duplicate_rows"]), 1)
            self.assertEqual(report["duplicate_rows"][0]["row_number"], 5)
            self.assertEqual(report["duplicate_rows"][0]["first_seen_row"], 2)

            by_col = {c["column"]: c for c in report["columns"]}
            self.assertIn("val", by_col)
            self.assertIn("val#2", by_col)
            self.assertEqual(by_col["val"]["stats"]["max"], 20.0)
            self.assertEqual(by_col["val#2"]["stats"]["max"], 100.0)
            self.assertEqual(by_col["val#2"]["missing_count"], 1)
            self.assertGreaterEqual(report["warnings_count"], 4)

            md = audit_dataset.render_markdown(report)
            self.assertIn("表头重名", md)
            self.assertIn("列数不匹配", md)

    def test_ratio_threshold_rejects_non_finite_and_invalid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = self._write_csv(Path(tmp), "ok.csv", "id,val\n1,10\n")
            for bad_ratio in (float("nan"), float("inf"), float("-inf"), 1.0, 0.5):
                with self.assertRaises(ValueError):
                    audit_dataset.audit_csv(csv_path, ratio_threshold=bad_ratio)

            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT_DIR / "audit_dataset.py"),
                    str(csv_path),
                    "--format",
                    "json",
                    "--ratio",
                    "nan",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("错误", proc.stderr)

    def test_blank_rows_skipped_and_original_line_numbers_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = self._write_csv(
                Path(tmp),
                "blanks.csv",
                (
                    "id,val\n"
                    "S1,10\n"
                    ",\n"
                    "   ,   \n"
                    "S2,12\n"
                    "S1,10\n"
                ),
            )
            report = audit_dataset.audit_csv(csv_path)
            self.assertEqual(report["total_rows"], 3)
            self.assertEqual(report["blank_rows_skipped"], 2)
            self.assertEqual(len(report["duplicate_rows"]), 1)
            # 原始文件中第二个 S1,10 在第 6 行
            self.assertEqual(report["duplicate_rows"][0]["row_number"], 6)
            self.assertEqual(report["duplicate_rows"][0]["first_seen_row"], 2)
            by_col = {c["column"]: c for c in report["columns"]}
            self.assertEqual(by_col["val"]["missing_count"], 0)
            self.assertEqual(by_col["val"]["missing_rate"], 0.0)

    def test_explicit_id_column_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = self._write_csv(Path(tmp), "ids.csv", "id,val\nS1,10\n")
            with self.assertRaises(ValueError):
                audit_dataset.audit_csv(csv_path, id_column="nonexistent")

            rc = audit_dataset.main([str(csv_path), "--id-column", "nonexistent"])
            self.assertEqual(rc, 1)

    def test_cli_handles_directory_missing_and_non_utf8_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            # 传入目录应报错并返回退出码 1
            with self.assertRaises(ValueError):
                audit_dataset.audit_csv(tmp_dir)

            proc_dir = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "audit_dataset.py"), str(tmp_dir)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_dir.returncode, 1)
            self.assertIn("错误", proc_dir.stderr)

            # 缺失文件
            proc_missing = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "audit_dataset.py"), str(tmp_dir / "missing.csv")],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_missing.returncode, 1)
            self.assertIn("错误", proc_missing.stderr)

            # 非 UTF-8 编码文件
            bad_enc = tmp_dir / "gbk.csv"
            bad_enc.write_bytes(b"\xff\xfe\x80\x81")
            proc_enc = subprocess.run(
                [sys.executable, str(SCRIPT_DIR / "audit_dataset.py"), str(bad_enc)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_enc.returncode, 1)
            self.assertIn("错误", proc_enc.stderr)

    def test_censored_pattern_supports_scientific_notation_and_leading_dot(self) -> None:
        for valid_expr in ("<1e-3", ">=2.5E+4", "<.05", ">5.", "≤-1.2e3", ">= +0.5"):
            self.assertIsNotNone(audit_dataset.CENSORED_PATTERN.match(valid_expr), valid_expr)
        for invalid_expr in ("<abc", "<.", ">1e", "1e-3", ">>5"):
            self.assertIsNone(audit_dataset.CENSORED_PATTERN.match(invalid_expr), invalid_expr)

        with tempfile.TemporaryDirectory() as tmp:
            csv_path = self._write_csv(
                Path(tmp),
                "sci.csv",
                (
                    "id,conc\n"
                    "S1,0.1\n"
                    "S2,0.2\n"
                    "S3,0.15\n"
                    "S4,0.12\n"
                    "S5,0.18\n"
                    "S6,<1e-3\n"
                    "S7,>=2.5E+4\n"
                    "S8,<.05\n"
                ),
            )
            report = audit_dataset.audit_csv(csv_path)
            conc = next(c for c in report["columns"] if c["column"] == "conc")
            self.assertTrue(conc["is_numeric"])
            self.assertEqual([c["value"] for c in conc["censored_values"]], ["<1e-3", ">=2.5E+4", "<.05"])
            self.assertEqual(conc["non_numeric_anomalies"], [])


if __name__ == "__main__":
    unittest.main()
