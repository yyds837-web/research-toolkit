"""科研实验 CSV 数据只读体检脚本。

零第三方依赖（仅使用 Python 3.12 标准库），用于快速检查实验原始数据中的：
1. 缺失值统计
2. 数值列中的截尾符号（如 >400、<5）与非数值文本异常
3. 疑似小数点/数量级误录（默认偏离同列正数中位数 >= 5 倍或 <= 1/5）
4. 完全重复行

示例：
    .\\.venv\\Scripts\\python.exe .agents/plugins/research-toolkit/skills/exp-data-analysis/scripts/audit_dataset.py data.csv
    .\\.venv\\Scripts\\python.exe .agents/plugins/research-toolkit/skills/exp-data-analysis/scripts/audit_dataset.py data.csv --format json --ratio 5.0
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import statistics
import sys
from pathlib import Path
from typing import Any

# 常见截尾符号表达式（如 >400、>=400、<5.2、≤10）
CENSORED_PATTERN = re.compile(r"^\s*(>=|<=|>|<|≥|≤)\s*[+-]?\d+(?:\.\d+)?\s*$")


def _try_parse_float(raw: str) -> float | None:
    """尝试将字符串解析为有限浮点数，失败则返回 None。"""
    text = raw.strip()
    if not text:
        return None
    try:
        val = float(text)
    except ValueError:
        return None
    return val if math.isfinite(val) else None


def audit_csv(
    csv_path: Path,
    ratio_threshold: float = 5.0,
    min_numeric_share: float = 0.6,
    min_positive_samples: int = 5,
    id_column: str | None = None,
) -> dict[str, Any]:
    """只读审计单个 CSV 实验数据文件，返回结构化体检报告。"""
    if not csv_path.exists():
        raise FileNotFoundError(f"未找到数据文件: {csv_path}")
    if ratio_threshold <= 1.0:
        raise ValueError("ratio_threshold 必须大于 1.0")

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError(f"CSV 缺少表头或内容为空: {csv_path}")
        columns = [col for col in reader.fieldnames if col is not None]
        rows = list(reader)

    total_rows = len(rows)
    seen_rows: dict[tuple[str, ...], int] = {}
    duplicate_rows: list[dict[str, int]] = []

    # 检测完全重复行（CSV 数据首行在文件中为第 2 行）
    for idx, row in enumerate(rows, start=2):
        signature = tuple((row.get(col) or "").strip() for col in columns)
        if not any(signature):
            continue
        if signature in seen_rows:
            duplicate_rows.append({"row_number": idx, "first_seen_row": seen_rows[signature]})
        else:
            seen_rows[signature] = idx

    # 自动识别样本编号列，方便报告定位
    resolved_id_col = id_column if (id_column and id_column in columns) else columns[0]

    column_reports: list[dict[str, Any]] = []
    warnings_count = len(duplicate_rows)

    for col in columns:
        missing_count = 0
        non_empty_entries: list[tuple[int, str, str]] = []  # (row_num, row_id, raw_val)
        numeric_entries: list[tuple[int, str, float]] = []
        censored_entries: list[dict[str, Any]] = []
        non_numeric_entries: list[dict[str, Any]] = []

        for idx, row in enumerate(rows, start=2):
            raw = (row.get(col) or "").strip()
            row_id = (row.get(resolved_id_col) or "").strip() or f"L{idx}"
            if raw == "":
                missing_count += 1
                continue
            non_empty_entries.append((idx, row_id, raw))
            parsed = _try_parse_float(raw)
            if parsed is not None:
                numeric_entries.append((idx, row_id, parsed))
            elif CENSORED_PATTERN.match(raw):
                censored_entries.append({"row_number": idx, "id": row_id, "value": raw})
            else:
                non_numeric_entries.append({"row_number": idx, "id": row_id, "value": raw})

        non_empty_count = len(non_empty_entries)
        numeric_share = (len(numeric_entries) / non_empty_count) if non_empty_count else 0.0
        is_numeric_col = non_empty_count > 0 and numeric_share >= min_numeric_share

        col_info: dict[str, Any] = {
            "column": col,
            "is_numeric": is_numeric_col,
            "non_empty_count": non_empty_count,
            "missing_count": missing_count,
            "missing_rate": round((missing_count / total_rows), 4) if total_rows else 0.0,
        }

        if is_numeric_col:
            values = [v for _, _, v in numeric_entries]
            med = statistics.median(values)
            mean_val = statistics.mean(values)
            stdev_val = statistics.stdev(values) if len(values) >= 2 else 0.0
            col_info["stats"] = {
                "min": min(values),
                "median": med,
                "mean": round(mean_val, 4),
                "stdev": round(stdev_val, 4),
                "max": max(values),
            }
            col_info["censored_values"] = censored_entries
            col_info["non_numeric_anomalies"] = non_numeric_entries

            # 检测疑似小数点/数量级误录（跳过样本标识列，避免递增序号误报）
            positive_entries = [(r, rid, v) for r, rid, v in numeric_entries if v > 0]
            magnitude_outliers: list[dict[str, Any]] = []
            if col != resolved_id_col and len(positive_entries) >= min_positive_samples:
                pos_median = statistics.median([v for _, _, v in positive_entries])
                if pos_median > 0:
                    upper = pos_median * ratio_threshold
                    lower = pos_median / ratio_threshold
                    for row_num, row_id, val in positive_entries:
                        if val >= upper or val <= lower:
                            magnitude_outliers.append(
                                {
                                    "row_number": row_num,
                                    "id": row_id,
                                    "value": val,
                                    "positive_median": pos_median,
                                    "ratio_to_median": round(val / pos_median, 3),
                                }
                            )
            col_info["magnitude_outliers"] = magnitude_outliers

            warnings_count += len(censored_entries) + len(non_numeric_entries) + len(magnitude_outliers)

        column_reports.append(col_info)

    return {
        "file": str(csv_path),
        "total_rows": total_rows,
        "total_columns": len(columns),
        "id_column": resolved_id_col,
        "ratio_threshold": ratio_threshold,
        "duplicate_rows": duplicate_rows,
        "warnings_count": warnings_count,
        "columns": column_reports,
    }


def render_markdown(report: dict[str, Any]) -> str:
    """将结构化审计结果渲染为简洁的中文 Markdown 报告。"""
    lines: list[str] = [
        f"# 实验数据体检报告：`{Path(report['file']).name}`",
        "",
        f"- **数据规模**：{report['total_rows']} 行 × {report['total_columns']} 列",
        f"- **标识列**：`{report['id_column']}`",
        f"- **数量级预警倍数**：≥ {report['ratio_threshold']}× 或 ≤ 1/{report['ratio_threshold']}× 正数中位数",
        f"- **需核查预警总数**：{report['warnings_count']}",
        "",
        "## 1. 重复行检查",
    ]

    duplicates = report["duplicate_rows"]
    if not duplicates:
        lines.append("- 未发现完全重复行。")
    else:
        for item in duplicates:
            lines.append(f"- 第 {item['row_number']} 行与第 {item['first_seen_row']} 行完全重复。")

    lines.extend(["", "## 2. 字段概览与异常明细"])
    for col in report["columns"]:
        col_name = col["column"]
        miss = col["missing_count"]
        miss_pct = col["missing_rate"] * 100
        if not col["is_numeric"]:
            lines.append(
                f"- `{col_name}`（文本/分类列）：非空 {col['non_empty_count']}，缺失 {miss} ({miss_pct:.1f}%)"
            )
            continue

        stats = col["stats"]
        lines.append(
            f"- `{col_name}`（数值列）：非空 {col['non_empty_count']}，缺失 {miss} ({miss_pct:.1f}%)，"
            f"范围 [{stats['min']}, {stats['max']}]，中位数 {stats['median']}"
        )

        if col["censored_values"]:
            samples = ", ".join(
                f"行{c['row_number']}({c['id']}): `{c['value']}`" for c in col["censored_values"][:8]
            )
            extra = f" 等共 {len(col['censored_values'])} 项" if len(col["censored_values"]) > 8 else ""
            lines.append(f"  - 截尾符号值：{samples}{extra}")

        if col["non_numeric_anomalies"]:
            samples = ", ".join(
                f"行{a['row_number']}({a['id']}): `{a['value']}`" for a in col["non_numeric_anomalies"][:8]
            )
            extra = (
                f" 等共 {len(col['non_numeric_anomalies'])} 项"
                if len(col["non_numeric_anomalies"]) > 8
                else ""
            )
            lines.append(f"  - 非数值异常：{samples}{extra}")

        if col["magnitude_outliers"]:
            samples = ", ".join(
                f"行{o['row_number']}({o['id']}): {o['value']} ({o['ratio_to_median']}×中位数)"
                for o in col["magnitude_outliers"][:8]
            )
            extra = (
                f" 等共 {len(col['magnitude_outliers'])} 项"
                if len(col["magnitude_outliers"]) > 8
                else ""
            )
            lines.append(f"  - 疑似小数点/数量级异常：{samples}{extra}")

    return "\n".join(lines) + "\n"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="只读审计实验 CSV 数据，排查缺失、非数值与数量级异常。")
    parser.add_argument("csv_path", type=Path, help="待审计的 CSV 文件路径")
    parser.add_argument(
        "--ratio",
        type=float,
        default=5.0,
        help="疑似小数点/数量级误录的中位数倍数阈值（默认 5.0）",
    )
    parser.add_argument(
        "--id-column",
        type=str,
        default=None,
        help="用于报告定位的样本编号列名（默认取第一列）",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="输出格式（markdown 或 json，默认 markdown）",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="可选：将报告写入指定文件路径（UTF-8 编码）",
    )
    return parser.parse_args(argv)


def _ensure_utf8_stdio() -> None:
    """确保在非 UTF-8 终端（如英文 Windows cp1252）下安全输出中文。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def main(argv: list[str] | None = None) -> int:
    _ensure_utf8_stdio()
    args = parse_args(argv)
    report = audit_csv(
        csv_path=args.csv_path,
        ratio_threshold=args.ratio,
        id_column=args.id_column,
    )
    rendered = (
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.format == "json"
        else render_markdown(report)
    )
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
