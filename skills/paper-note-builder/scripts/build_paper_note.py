"""单篇论文中文精读笔记生成、索引同步与规范校验脚本。

零第三方依赖（仅使用 Python 3.12 标准库），提供 3 个子命令：
1. scaffold   : 生成标准化中文论文精读笔记（可选导入 curated_*.json 溯源数据，默认不覆盖已有笔记）
2. sync-index : 扫描笔记目录并刷新 INDEX.md
3. validate   : 校验笔记目录的 YAML frontmatter、必填字段、PDF 路径与待补项

示例：
    .\\.venv\\Scripts\\python.exe .agents/plugins/research-toolkit/skills/paper-note-builder/scripts/build_paper_note.py scaffold ^
        --paper-id Chen2025 --title "Early Hydration..." --year 2025 --dry-run
    .\\.venv\\Scripts\\python.exe .agents/plugins/research-toolkit/skills/paper-note-builder/scripts/build_paper_note.py sync-index
    .\\.venv\\Scripts\\python.exe .agents/plugins/research-toolkit/skills/paper-note-builder/scripts/build_paper_note.py validate --strict
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import quote

PAPER_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")
YEAR_PATTERN = re.compile(r"^(19|20)\d{2}$")
VALID_STATUSES = ("draft", "reviewed", "cited")
IGNORED_NOTE_FILES = {"INDEX.md", "README.md"}


def detect_workspace_root() -> Path:
    """从当前脚本路径向上推导工作区根目录（兼容散装 Skill 与插件目录）。"""
    for parent in Path(__file__).resolve().parents:
        if (parent / "AGENTS.md").is_file() and parent.name != "rules":
            return parent
    return Path.cwd().resolve()


def validate_paper_id(paper_id: str) -> str:
    """校验 paper_id 安全性，防止路径穿越与非法文件名。"""
    cleaned = paper_id.strip()
    if not PAPER_ID_PATTERN.match(cleaned):
        raise ValueError(
            f"非法 paper_id `{paper_id}`：仅允许英文字母、数字、下划线或连字符，且长度需在 2-64 之间。"
        )
    return cleaned


def _is_strict_int(value: Any) -> bool:
    """判断值是否为严格整数（排除 bool，因为 bool 是 int 的子类）。"""
    return isinstance(value, int) and not isinstance(value, bool)


def _encode_md_link_target(target: str) -> str:
    """对 Markdown 链接目标中的空格与括号等字符进行转义，避免破坏链接语法。"""
    if target.startswith(("file://", "http://", "https://")):
        return target.replace(" ", "%20").replace("(", "%28").replace(")", "%29")
    return quote(target, safe="/:@")


def _build_pdf_link_target(pdf_rel_path: str, notes_dir: Path, root: Path) -> str:
    """计算 PDF 相对笔记目录的链接目标；跨盘符时回退为 file:// URI。"""
    pdf_abs = (root / pdf_rel_path).resolve()
    try:
        raw_target = Path(os.path.relpath(pdf_abs, notes_dir.resolve())).as_posix()
    except ValueError:
        raw_target = pdf_abs.as_uri()
    return _encode_md_link_target(raw_target)


def yaml_escape(value: str) -> str:
    """将字符串安全转义为 YAML 双引号标量。"""
    normalized = re.sub(r"[\r\n\t]+", " ", value).strip()
    escaped = normalized.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def md_cell(value: Any) -> str:
    """清洗 Markdown 表格单元格内容，避免竖线或换行破坏排版。"""
    if value is None:
        return "-"
    text = str(value).replace("\r", " ").replace("\n", " ").replace("|", "\\|").strip()
    return text if text else "-"


def normalize_workspace_rel_path(path_value: str, root: Path) -> str:
    """将工作区内的绝对或相对路径统一转换为使用正斜杠的相对路径。"""
    raw = path_value.strip()
    if not raw:
        return ""
    p = Path(raw)
    resolved = p.resolve() if p.is_absolute() else (root / p).resolve()
    try:
        rel = resolved.relative_to(root.resolve())
        return rel.as_posix()
    except ValueError:
        return p.as_posix()


def parse_tags(raw_tags: str) -> list[str]:
    """解析逗号/顿号/分号分隔的标签并去重保序。"""
    if not raw_tags.strip():
        return []
    parts = re.split(r"[,，、;；]+", raw_tags)
    seen: set[str] = set()
    result: list[str] = []
    for part in parts:
        tag = part.strip()
        if tag and tag not in seen:
            seen.add(tag)
            result.append(tag)
    return result


def load_curated_records(json_path: Path, paper_id: str) -> list[dict[str, Any]]:
    """从 curated_*.json 中按 paper_id 提取对应论文的已溯源实验记录。"""
    data = json.loads(json_path.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict) and isinstance(data.get("records"), list):
        records = data["records"]
    elif isinstance(data, list):
        records = data
    else:
        raise ValueError(f"无法识别的溯源 JSON 结构：{json_path}")

    target_lower = paper_id.strip().lower()
    matched = [
        item
        for item in records
        if isinstance(item, dict) and str(item.get("paper_id", "")).strip().lower() == target_lower
    ]
    return matched


def infer_pdf_from_records(records: list[dict[str, Any]], root: Path) -> str:
    """若记录 provenance 中包含本地 PDF 路径，则自动转换为工作区相对路径。"""
    for rec in records:
        prov = rec.get("provenance")
        if isinstance(prov, dict):
            fpath = prov.get("file_path")
            if isinstance(fpath, str) and fpath.strip():
                return normalize_workspace_rel_path(fpath, root)
    return ""


def summarize_curated_records(records: list[dict[str, Any]], max_rows: int = 20) -> str:
    """将溯源实验记录聚合为摘要统计与带页码的 Markdown 数据表。"""
    if not _is_strict_int(max_rows) or max_rows < 1:
        raise ValueError(f"max_rows 必须为大于等于 1 的整数，收到：{max_rows}")
    if not records:
        return (
            "> 暂无导入的溯源 JSON 记录。精读全文后，请按「体系/变量 | 指标 | 数值与单位 | 条件/龄期 | 页码」补充核心实验数据。\n"
        )

    metrics = Counter(str(r.get("metric_name", "未命名指标")).strip() for r in records)
    systems = sorted({str(r.get("binder_system", "")).strip() for r in records if r.get("binder_system")})
    pages = sorted(
        {
            int(r["provenance"]["page_number"])
            for r in records
            if isinstance(r.get("provenance"), dict)
            and _is_strict_int(r["provenance"].get("page_number"))
        }
    )

    metric_summary = "、".join(f"{name}（{cnt} 条）" for name, cnt in metrics.most_common(8))
    page_summary = ", ".join(f"p.{p}" for p in pages) if pages else "未标注"
    system_summary = "、".join(systems) if systems else "未标注"

    lines: list[str] = [
        f"- **溯源记录总数**：{len(records)} 条",
        f"- **涉及胶凝/材料体系**：{system_summary}",
        f"- **覆盖页码**：{page_summary}",
        f"- **主要指标分布**：{metric_summary}",
        "",
        "| 序号 | 体系 | 变量/配比 | 掺量/水平 | 指标 | 数值 | 单位 | 条件/龄期 | 页码 |",
        "| :---: | :--- | :--- | :--- | :--- | :---: | :---: | :--- | :---: |",
    ]

    display_records = records[:max_rows]
    for idx, rec in enumerate(display_records, start=1):
        prov = rec.get("provenance") if isinstance(rec.get("provenance"), dict) else {}
        page_num = prov.get("page_number")
        page_str = f"p.{page_num}" if _is_strict_int(page_num) else "-"
        lines.append(
            "| "
            + " | ".join(
                [
                    str(idx),
                    md_cell(rec.get("binder_system")),
                    md_cell(rec.get("admixture_or_variable")),
                    md_cell(rec.get("dosage_or_level")),
                    md_cell(rec.get("metric_name")),
                    md_cell(rec.get("metric_value")),
                    md_cell(rec.get("metric_unit")),
                    md_cell(rec.get("age_or_condition")),
                    page_str,
                ]
            )
            + " |"
        )

    if len(records) > max_rows:
        lines.extend(
            [
                "",
                f"> 注：以上展示前 {max_rows} 条代表性记录，完整 {len(records)} 条溯源数据见对应 `curated_*.json` 文件。",
            ]
        )

    return "\n".join(lines) + "\n"


def render_note_markdown(
    *,
    paper_id: str,
    title: str,
    authors: str,
    year: int,
    journal: str,
    doi: str,
    topic: str,
    tags: list[str],
    pdf_rel_path: str,
    curated_records: list[dict[str, Any]],
    status: str = "draft",
    today: str | None = None,
    max_rows: int = 20,
    notes_dir: Path | None = None,
    root: Path | None = None,
) -> str:
    """渲染完整的中文单篇论文精读笔记 Markdown 文本。"""
    updated_at = today or date.today().isoformat()
    tags_yaml = "[" + ", ".join(yaml_escape(t) for t in tags) + "]" if tags else "[]"

    if pdf_rel_path and notes_dir is not None and root is not None:
        link_target = _build_pdf_link_target(pdf_rel_path, notes_dir, root)
        pdf_link = f"[{Path(pdf_rel_path).name}]({link_target})"
    elif pdf_rel_path:
        pdf_link = f"`{pdf_rel_path}`"
    else:
        pdf_link = "待补充"

    doi_target = quote(doi, safe="/:@._~-") if doi else ""
    doi_display = f"[{doi}](https://doi.org/{doi_target})" if doi else "待核实"
    data_section = summarize_curated_records(curated_records, max_rows=max_rows)

    lines = [
        "---",
        f"paper_id: {paper_id}",
        f"title: {yaml_escape(title)}",
        f"authors: {yaml_escape(authors or '待核实')}",
        f"year: {year}",
        f"journal: {yaml_escape(journal or '待核实')}",
        f"doi: {yaml_escape(doi)}",
        f"topic: {yaml_escape(topic)}",
        f"tags: {tags_yaml}",
        f"pdf_path: {yaml_escape(pdf_rel_path)}",
        f"curated_records: {len(curated_records)}",
        f"status: {yaml_escape(status)}",
        f"updated_at: {yaml_escape(updated_at)}",
        "---",
        "",
        f"# {paper_id}：{title}",
        "",
        "## 1. 基础文献档案",
        "",
        f"- **Paper ID**：`{paper_id}`",
        f"- **作者**：{authors or '待核实'}",
        f"- **年份**：{year}",
        f"- **期刊/出处**：{journal or '待核实'}",
        f"- **DOI**：{doi_display}",
        f"- **所属课题**：{topic or '未分类'}",
        f"- **本地 PDF**：{pdf_link}",
        f"- **关联溯源数据**：{len(curated_records)} 条",
        "",
        "## 2. 核心问题与一句话结论",
        "",
        "- **研究痛点**：TODO（精读全文后补充，附页码）",
        "- **一句话结论**：TODO（精读全文后补充，附页码）",
        "",
        "## 3. 实验体系与关键方法",
        "",
        "- **胶凝/材料体系**：TODO",
        "- **关键参数与测试标准**：TODO",
        "- **搅拌/养护与表征手段**：TODO",
        "",
        "## 4. 关键实验数据（已溯源）",
        "",
        data_section.rstrip(),
        "",
        "## 5. 机理解析与对本课题的启示",
        "",
        "- **核心水化/作用机理**：TODO",
        "- **对本课题的直接借鉴**：TODO",
        "",
        "## 6. 局限性、边界条件与待核实项",
        "",
        "- **与本课题的边界差异**：TODO",
        "- **待核实问题**：TODO",
        "",
    ]
    return "\n".join(lines)


def _strip_yaml_inline_comment(value: str) -> str:
    """去除 YAML 值中位于引号之外的行内 `#` 注释。"""
    in_single = False
    in_double = False
    escape = False
    for idx, ch in enumerate(value):
        if in_double:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                in_single = False
        else:
            if ch == '"':
                in_double = True
            elif ch == "'":
                in_single = True
            elif ch == "#" and (idx == 0 or value[idx - 1] in (" ", "\t")):
                return value[:idx].rstrip()
    return value.rstrip()


def _unquote_yaml_scalar(val: str) -> str:
    """去除成对 YAML 引号并还原常见转义字符。"""
    if len(val) >= 2 and val[0] == val[-1] == '"':
        return re.sub(
            r"\\(.)",
            lambda m: {'"': '"', "\\": "\\", "n": "\n", "t": "\t"}.get(m.group(1), m.group(0)),
            val[1:-1],
        )
    if len(val) >= 2 and val[0] == val[-1] == "'":
        return val[1:-1].replace("''", "'")
    return val


def _split_yaml_inline_list(inner: str) -> list[str]:
    """按引号感知方式拆分 YAML 行内数组元素。"""
    tokens: list[str] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    escape = False
    for ch in inner:
        if in_double:
            buf.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_double = False
        elif in_single:
            buf.append(ch)
            if ch == "'":
                in_single = False
        else:
            if ch == '"':
                in_double = True
                buf.append(ch)
            elif ch == "'":
                in_single = True
                buf.append(ch)
            elif ch == ",":
                tokens.append("".join(buf))
                buf = []
            else:
                buf.append(ch)
    tokens.append("".join(buf))

    items: list[str] = []
    for token in tokens:
        cleaned = _unquote_yaml_scalar(token.strip())
        if cleaned:
            items.append(cleaned)
    return items


def parse_note_frontmatter_text(text: str) -> dict[str, Any]:
    """从笔记文本中轻量解析顶部 YAML frontmatter（支持行内注释、行内数组与多行块数组）。"""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}

    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}

    fields: dict[str, Any] = {}
    pending_list_key: str | None = None
    for raw_line in lines[1:end_idx]:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        if pending_list_key is not None:
            list_match = re.match(r"^\s*-(?:\s+(.*))?$", raw_line)
            if list_match:
                item_raw = _strip_yaml_inline_comment(list_match.group(1) or "").strip()
                item_val = _unquote_yaml_scalar(item_raw)
                if not isinstance(fields.get(pending_list_key), list):
                    fields[pending_list_key] = []
                if item_val:
                    fields[pending_list_key].append(item_val)
                continue
            pending_list_key = None

        if ":" not in raw_line:
            continue
        key, val = raw_line.split(":", 1)
        key = key.strip()
        val = _strip_yaml_inline_comment(val).strip()

        if val == "":
            fields[key] = ""
            pending_list_key = key
        elif val.startswith("[") and val.endswith("]"):
            inner = val[1:-1].strip()
            fields[key] = _split_yaml_inline_list(inner) if inner else []
        elif len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            fields[key] = _unquote_yaml_scalar(val)
        elif re.match(r"^-?\d+$", val):
            fields[key] = int(val)
        else:
            fields[key] = val
    return fields


def parse_note_frontmatter(note_path: Path) -> dict[str, Any]:
    """轻量解析单篇论文笔记顶部的 YAML frontmatter。"""
    text = note_path.read_text(encoding="utf-8-sig")
    return parse_note_frontmatter_text(text)


def sync_notes_index(notes_dir: Path, root: Path, today: str | None = None) -> tuple[Path, int]:
    """扫描笔记目录生成或刷新 INDEX.md，返回 (索引路径, 收录数量)。"""
    notes_dir.mkdir(parents=True, exist_ok=True)
    entries: list[dict[str, Any]] = []

    for md_file in sorted(notes_dir.glob("*.md"), key=lambda p: p.name.lower()):
        if md_file.name in IGNORED_NOTE_FILES or not md_file.is_file():
            continue
        try:
            fm = parse_note_frontmatter(md_file)
        except (UnicodeDecodeError, OSError) as exc:
            sys.stderr.write(f"[警告] 跳过无法读取的笔记文件 `{md_file.name}`：{exc}\n")
            continue

        year_val = fm.get("year")
        year_int = year_val if _is_strict_int(year_val) else 0
        pdf_rel = str(fm.get("pdf_path", "")).strip()
        pdf_cell = "-"
        if pdf_rel:
            pdf_target = _build_pdf_link_target(pdf_rel, notes_dir, root)
            pdf_cell = f"[PDF]({pdf_target})"

        tags = fm.get("tags")
        tags_str = ", ".join(str(t) for t in tags) if isinstance(tags, list) and tags else "-"
        doi = str(fm.get("doi", "")).strip()
        doi_target = quote(doi, safe="/:@._~-") if doi else ""
        doi_cell = f"[{doi}](https://doi.org/{doi_target})" if doi else "-"
        rec_count = fm.get("curated_records", 0)

        entries.append(
            {
                "paper_id": str(fm.get("paper_id") or md_file.stem),
                "year": year_int,
                "year_display": str(year_int) if year_int else "-",
                "title": str(fm.get("title") or md_file.stem),
                "authors": str(fm.get("authors") or "-"),
                "tags": tags_str,
                "doi_cell": doi_cell,
                "pdf_cell": pdf_cell,
                "status": str(fm.get("status") or "draft"),
                "curated_records": rec_count if _is_strict_int(rec_count) else 0,
                "filename": md_file.name,
            }
        )

    entries.sort(key=lambda item: (-item["year"], item["paper_id"].lower()))
    updated_at = today or date.today().isoformat()

    lines = [
        f"# 论文精读笔记索引（`{notes_dir.name}`）",
        "",
        f"- **更新时间**：{updated_at}",
        f"- **收录笔记数**：{len(entries)} 篇",
        "",
    ]

    if not entries:
        lines.append("> 当前目录下暂无单篇论文精读笔记。")
    else:
        lines.extend(
            [
                "| 序号 | Paper ID | 年份 | 标题 | 标签 | 状态 | 溯源条数 | 笔记 | PDF | DOI |",
                "| :---: | :--- | :---: | :--- | :--- | :---: | :---: | :---: | :---: | :--- |",
            ]
        )
        for idx, item in enumerate(entries, start=1):
            note_link_target = _encode_md_link_target(item["filename"])
            lines.append(
                "| "
                + " | ".join(
                    [
                        str(idx),
                        f"`{md_cell(item['paper_id'])}`",
                        md_cell(item["year_display"]),
                        md_cell(item["title"]),
                        md_cell(item["tags"]),
                        md_cell(item["status"]),
                        str(item["curated_records"]),
                        f"[笔记]({note_link_target})",
                        item["pdf_cell"],
                        item["doi_cell"],
                    ]
                )
                + " |"
            )

    index_path = notes_dir / "INDEX.md"
    index_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return index_path, len(entries)


def validate_notes_dir(notes_dir: Path, root: Path) -> dict[str, Any]:
    """校验笔记目录下所有精读笔记的元数据完整性、文件命名与 PDF 链接有效性。"""
    results: list[dict[str, Any]] = []
    if not notes_dir.is_dir():
        return {
            "notes_dir": str(notes_dir.resolve()),
            "total_notes": 0,
            "valid_notes": 0,
            "errors_count": 0,
            "warnings_count": 0,
            "healthy": True,
            "notes": [],
        }

    total_errors = 0
    total_warnings = 0

    for md_file in sorted(notes_dir.glob("*.md"), key=lambda p: p.name.lower()):
        if md_file.name in IGNORED_NOTE_FILES or not md_file.is_file():
            continue
        errors: list[str] = []
        warnings: list[str] = []

        try:
            text = md_file.read_text(encoding="utf-8-sig")
        except (UnicodeDecodeError, OSError) as exc:
            errors.append(f"无法读取笔记文件（编码非 UTF-8 或读取失败）：{exc}")
            total_errors += len(errors)
            results.append(
                {
                    "file": md_file.name,
                    "paper_id": "",
                    "valid": False,
                    "errors": errors,
                    "warnings": warnings,
                }
            )
            continue

        fm = parse_note_frontmatter_text(text)

        if not fm:
            errors.append("缺少有效的顶部 YAML frontmatter（--- ... ---）")
        else:
            paper_id = str(fm.get("paper_id", "")).strip()
            if not paper_id:
                errors.append("frontmatter 缺少必填字段 paper_id")
            else:
                if not PAPER_ID_PATTERN.match(paper_id):
                    errors.append(f"paper_id `{paper_id}` 命名不合法")
                if paper_id != md_file.stem:
                    errors.append(f"paper_id `{paper_id}` 与文件名 `{md_file.stem}` 不一致")

            title = str(fm.get("title", "")).strip()
            if not title:
                errors.append("frontmatter 缺少必填字段 title")

            year_val = fm.get("year")
            if not _is_strict_int(year_val) or not YEAR_PATTERN.match(str(year_val)):
                errors.append(f"year `{year_val}` 不是有效的 4 位年份")

            status = str(fm.get("status", "")).strip()
            if status and status not in VALID_STATUSES:
                errors.append(f"status `{status}` 非法（允许值：{', '.join(VALID_STATUSES)}）")
            elif status == "draft":
                warnings.append("当前笔记状态仍为 draft，待完成全文精读后改为 reviewed")

            doi = str(fm.get("doi", "")).strip()
            if not doi:
                warnings.append("尚未填写 DOI")

            pdf_rel = str(fm.get("pdf_path", "")).strip()
            if pdf_rel:
                pdf_target = Path(pdf_rel)
                pdf_resolved = pdf_target if pdf_target.is_absolute() else (root / pdf_target)
                if not pdf_resolved.is_file():
                    errors.append(f"pdf_path 指向的文件不存在：`{pdf_rel}`")

        todo_count = len(re.findall(r"\bTODO\b", text))
        if todo_count > 0:
            warnings.append(f"正文仍含 {todo_count} 处 TODO 待补充精读内容")

        total_errors += len(errors)
        total_warnings += len(warnings)
        results.append(
            {
                "file": md_file.name,
                "paper_id": str(fm.get("paper_id", "")),
                "valid": len(errors) == 0,
                "errors": errors,
                "warnings": warnings,
            }
        )

    valid_notes = sum(1 for item in results if item["valid"])
    return {
        "notes_dir": str(notes_dir.resolve()),
        "total_notes": len(results),
        "valid_notes": valid_notes,
        "errors_count": total_errors,
        "warnings_count": total_warnings,
        "healthy": total_errors == 0,
        "notes": results,
    }


def render_validation_markdown(report: dict[str, Any]) -> str:
    """将校验结果渲染为中文 Markdown 报告。"""
    status_str = "通过" if report["healthy"] else f"发现 {report['errors_count']} 项规范错误"
    lines = [
        "# 论文精读笔记规范校验报告",
        "",
        f"- **笔记目录**：`{report['notes_dir']}`",
        f"- **扫描数量**：{report['total_notes']} 篇（通过 {report['valid_notes']} 篇）",
        f"- **校验结论**：{status_str}",
        f"- **待补提醒数**：{report['warnings_count']}",
        "",
    ]

    if not report["notes"]:
        lines.append("- 当前目录下尚无待校验的单篇论文笔记。")
    else:
        for item in report["notes"]:
            badge = "通过" if item["valid"] else "错误"
            lines.append(f"- `{item['file']}`：[{badge}]")
            for err in item["errors"]:
                lines.append(f"  - [错误] {err}")
            for warn in item["warnings"]:
                lines.append(f"  - [提醒] {warn}")
    return "\n".join(lines) + "\n"


def cmd_scaffold(args: argparse.Namespace, root: Path) -> int:
    paper_id = validate_paper_id(args.paper_id)
    title = args.title.strip()
    if not title:
        raise ValueError("论文标题 --title 不能为空。")
    if not YEAR_PATTERN.match(str(args.year)):
        raise ValueError(f"非法年份 `{args.year}`，应为 4 位年份数字。")
    if args.status not in VALID_STATUSES:
        raise ValueError(f"非法状态 `{args.status}`，允许值：{', '.join(VALID_STATUSES)}")
    if not _is_strict_int(args.max_rows) or args.max_rows < 1:
        raise ValueError(f"max_rows 必须为大于等于 1 的整数，收到：{args.max_rows}")

    notes_dir = args.output_dir if args.output_dir.is_absolute() else (root / args.output_dir)
    note_path = notes_dir / f"{paper_id}.md"

    curated_records: list[dict[str, Any]] = []
    if args.curated_json is not None:
        json_path = args.curated_json if args.curated_json.is_absolute() else (root / args.curated_json)
        if not json_path.is_file():
            raise FileNotFoundError(f"未找到溯源数据集文件：{json_path}")
        curated_records = load_curated_records(json_path, paper_id)

    pdf_rel_path = (
        normalize_workspace_rel_path(args.pdf, root)
        if args.pdf
        else infer_pdf_from_records(curated_records, root)
    )
    tags = parse_tags(args.tags)

    content = render_note_markdown(
        paper_id=paper_id,
        title=title,
        authors=args.authors.strip(),
        year=args.year,
        journal=args.journal.strip(),
        doi=args.doi.strip(),
        topic=args.topic.strip(),
        tags=tags,
        pdf_rel_path=pdf_rel_path,
        curated_records=curated_records,
        status=args.status,
        max_rows=args.max_rows,
        notes_dir=notes_dir,
        root=root,
    )

    if args.dry_run:
        sys.stdout.write(content)
        return 0

    if note_path.exists() and not args.overwrite:
        sys.stderr.write(
            f"[中止] 笔记文件已存在：`{note_path}`。为防止覆盖手写批注，默认拒绝覆写；若确需覆盖请显式传入 --overwrite。\n"
        )
        return 2

    notes_dir.mkdir(parents=True, exist_ok=True)
    note_path.write_text(content, encoding="utf-8")
    sys.stdout.write(f"[已生成] 论文精读笔记：{note_path}（导入溯源记录 {len(curated_records)} 条）\n")

    if not args.no_index:
        index_path, count = sync_notes_index(notes_dir, root)
        sys.stdout.write(f"[已刷新] 笔记索引：{index_path}（共收录 {count} 篇）\n")
    return 0


def cmd_sync_index(args: argparse.Namespace, root: Path) -> int:
    notes_dir = args.notes_dir if args.notes_dir.is_absolute() else (root / args.notes_dir)
    index_path, count = sync_notes_index(notes_dir, root)
    sys.stdout.write(f"[已刷新] 笔记索引：{index_path}（共收录 {count} 篇）\n")
    return 0


def cmd_validate(args: argparse.Namespace, root: Path) -> int:
    notes_dir = args.notes_dir if args.notes_dir.is_absolute() else (root / args.notes_dir)
    report = validate_notes_dir(notes_dir, root)
    rendered = (
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.format == "json"
        else render_validation_markdown(report)
    )
    sys.stdout.write(rendered)
    if args.strict and not report["healthy"]:
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="生成标准化单篇论文中文精读笔记、导入溯源数据、同步 INDEX.md 并校验规范。"
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="工作区根目录（默认自动推导）",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    p_scaffold = subparsers.add_parser("scaffold", help="生成单篇论文精读笔记")
    p_scaffold.add_argument("--paper-id", required=True, help="论文唯一 ID，如 Chen2025")
    p_scaffold.add_argument("--title", required=True, help="论文标题")
    p_scaffold.add_argument("--year", type=int, required=True, help="发表年份（4位数字）")
    p_scaffold.add_argument("--authors", default="", help="作者列表")
    p_scaffold.add_argument("--journal", default="", help="期刊与卷期页码")
    p_scaffold.add_argument("--doi", default="", help="DOI（不含 https://doi.org/ 前缀）")
    p_scaffold.add_argument("--topic", default="", help="所属课题方向")
    p_scaffold.add_argument("--tags", default="", help="逗号分隔的标签")
    p_scaffold.add_argument("--pdf", default="", help="本地 PDF 路径（相对工作区或绝对路径）")
    p_scaffold.add_argument("--curated-json", type=Path, default=None, help="已溯源数据集 JSON 路径")
    p_scaffold.add_argument("--max-rows", type=int, default=20, help="笔记中展示的最大溯源数据行数（默认 20）")
    p_scaffold.add_argument("--status", default="draft", choices=VALID_STATUSES, help="笔记状态（默认 draft）")
    p_scaffold.add_argument("--output-dir", type=Path, default=Path("papers/notes"), help="笔记输出目录")
    p_scaffold.add_argument("--overwrite", action="store_true", help="允许覆盖已有笔记文件")
    p_scaffold.add_argument("--no-index", action="store_true", help="生成后不自动刷新 INDEX.md")
    p_scaffold.add_argument("--dry-run", action="store_true", help="仅在终端预览输出，不写入磁盘")

    p_index = subparsers.add_parser("sync-index", help="扫描笔记目录并刷新 INDEX.md")
    p_index.add_argument("--notes-dir", type=Path, default=Path("papers/notes"), help="笔记目录")

    p_val = subparsers.add_parser("validate", help="校验笔记元数据与链接规范")
    p_val.add_argument("--notes-dir", type=Path, default=Path("papers/notes"), help="笔记目录")
    p_val.add_argument("--format", choices=("markdown", "json"), default="markdown", help="输出格式")
    p_val.add_argument("--strict", action="store_true", help="存在规范错误时返回非 0 退出码")

    return parser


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
    parser = build_parser()
    args = parser.parse_args(argv)
    root = args.root.resolve() if args.root is not None else detect_workspace_root()

    try:
        if args.command == "scaffold":
            return cmd_scaffold(args, root)
        if args.command == "sync-index":
            return cmd_sync_index(args, root)
        if args.command == "validate":
            return cmd_validate(args, root)
    except (ValueError, FileNotFoundError, UnicodeDecodeError, OSError, json.JSONDecodeError) as exc:
        sys.stderr.write(f"[错误] {exc}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
