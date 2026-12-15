"""Antigravity 工作区只读健康体检脚本。

零第三方依赖（仅使用 Python 3.12 标准库），只读检查：
1. 核心规则、长期记忆档案与 Python 3.12 环境配置文件完整性
2. 工作区功能分区目录完整性
3. `.agents/skills/*/SKILL.md` 与 `.agents/plugins/*/plugin.json`（含插件内技能）的规范性
4. `git status --porcelain` 变更分类汇总及删除/疑似敏感文件高风险预警

示例：
    .\\.venv\\Scripts\\python.exe .agents/plugins/research-toolkit/skills/workspace-sync/scripts/check_workspace.py
    .\\.venv\\Scripts\\python.exe .agents/plugins/research-toolkit/skills/workspace-sync/scripts/check_workspace.py --format json --strict
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

REQUIRED_FILES = (
    "AGENTS.md",
    "MEMORY.md",
    "memory/PROFILE.md",
    "memory/PROJECTS.md",
    "memory/DECISIONS.md",
    "memory/ERRORS.md",
    ".python-version",
    "pyproject.toml",
)

EXPECTED_DIRS = (
    "dev",
    "study",
    "papers",
    "automation",
    ".agents/skills",
)

SKILL_NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
BLOCK_SCALAR_HEADER_PATTERN = re.compile(r"^[>|](?:[+-]?\d*|\d+[+-])$")
ALLOWED_PLUGIN_FIELDS = frozenset(
    {
        "name",
        "displayName",
        "version",
        "description",
        "logo",
        "suggestedPrompts",
        "author",
        "homepage",
        "repository",
        "disabled",
    }
)
ALLOWED_LOGO_SUFFIXES = frozenset({".png", ".svg", ".jpg", ".jpeg", ".webp"})
SENSITIVE_NAME_PATTERN = re.compile(
    r"(^|/)\.env(\.|$)|\.pem$|\.key$|secret|credential|api[_-]?key",
    re.IGNORECASE,
)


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


def parse_skill_frontmatter(skill_md: Path) -> dict[str, str]:
    """轻量解析 SKILL.md 顶部的 YAML frontmatter（支持单行值、行内注释与多行块标量）。"""
    text = skill_md.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}

    end_idx: int | None = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return {}

    fields: dict[str, str] = {}
    current_key: str | None = None
    block_lines: list[str] = []

    def _flush() -> None:
        nonlocal current_key, block_lines
        if current_key is not None:
            joined = " ".join(line.strip() for line in block_lines if line.strip())
            fields[current_key] = joined.strip()
        current_key = None
        block_lines = []

    for raw_line in lines[1:end_idx]:
        if current_key is not None and (
            raw_line.startswith(" ") or raw_line.startswith("\t") or raw_line.strip() == ""
        ):
            block_lines.append(raw_line)
            continue
        if current_key is not None:
            _flush()
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in raw_line:
            continue
        key, val = raw_line.split(":", 1)
        key = key.strip()
        val = _strip_yaml_inline_comment(val).strip()
        if BLOCK_SCALAR_HEADER_PATTERN.match(val):
            current_key = key
            block_lines = []
        else:
            # 去除成对引号
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            fields[key] = val.strip()

    if current_key is not None:
        _flush()
    return fields


def validate_skills(skills_root: Path) -> list[dict[str, Any]]:
    """检查 `.agents/skills/` 下每个子目录的 SKILL.md 规范性。"""
    results: list[dict[str, Any]] = []
    if not skills_root.is_dir():
        return results

    for entry in sorted(skills_root.iterdir(), key=lambda p: p.name):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        skill_md = entry / "SKILL.md"
        issues: list[str] = []
        name = ""
        description = ""

        if not skill_md.is_file():
            issues.append("缺少必填文件 SKILL.md")
        else:
            try:
                fm = parse_skill_frontmatter(skill_md)
            except (UnicodeDecodeError, OSError) as exc:
                issues.append(f"无法读取 SKILL.md（编码非 UTF-8 或读取失败）：{exc}")
                fm = None

            if fm is not None:
                if not fm:
                    issues.append("SKILL.md 顶部缺少有效的 YAML frontmatter（--- ... ---）")
                else:
                    name = fm.get("name", "")
                    description = fm.get("description", "")
                    if not name:
                        issues.append("frontmatter 缺少 name 字段")
                    else:
                        if not SKILL_NAME_PATTERN.match(name):
                            issues.append(f"name `{name}` 不符合小写字母加连字符规范")
                        if name != entry.name:
                            issues.append(f"name `{name}` 与目录名 `{entry.name}` 不一致")
                    if not description:
                        issues.append("frontmatter 缺少 description 字段")

        results.append(
            {
                "directory": entry.name,
                "name": name,
                "has_scripts": (entry / "scripts").is_dir(),
                "has_references": (entry / "references").is_dir(),
                "valid": len(issues) == 0,
                "issues": issues,
            }
        )
    return results


def validate_plugin_dir(
    plugin_dir: Path,
    seen_names: dict[str, str] | None = None,
) -> dict[str, Any]:
    """检查单个插件目录的 plugin.json 与内置 skills 规范性。"""
    entry = plugin_dir
    manifest_path = entry / "plugin.json"
    issues: list[str] = []
    plugin_name = entry.name
    version = ""
    bundled_skills = validate_skills(entry / "skills")

    if not manifest_path.is_file():
        issues.append("缺少必填文件 plugin.json")
    else:
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as exc:
            issues.append(f"plugin.json JSON 语法错误：{exc.msg}（第 {exc.lineno} 行）")
            manifest = None
        except (UnicodeDecodeError, OSError) as exc:
            issues.append(f"无法读取 plugin.json（编码非 UTF-8 或读取失败）：{exc}")
            manifest = None

        if manifest is not None:
            if not isinstance(manifest, dict):
                issues.append("plugin.json 顶层必须为 JSON 对象")
            else:
                unknown_fields = sorted(set(manifest.keys()) - ALLOWED_PLUGIN_FIELDS)
                if unknown_fields:
                    issues.append(
                        f"plugin.json 包含未受支持的顶层字段：{', '.join(unknown_fields)}"
                    )

                raw_name = manifest.get("name", entry.name)
                if not isinstance(raw_name, str) or not raw_name.strip():
                    issues.append("plugin.json 的 name 必须为非空字符串")
                else:
                    plugin_name = raw_name.strip()
                    if not SKILL_NAME_PATTERN.match(plugin_name):
                        issues.append(f"name `{plugin_name}` 不符合小写字母加连字符规范")
                    if seen_names is not None:
                        if plugin_name in seen_names:
                            issues.append(
                                f"插件 name `{plugin_name}` 与 `{seen_names[plugin_name]}` 冲突"
                            )
                        else:
                            seen_names[plugin_name] = entry.name

                desc = manifest.get("description", "")
                if not isinstance(desc, str) or not desc.strip():
                    issues.append("plugin.json 缺少非空 description 字段")

                if "disabled" in manifest and not isinstance(manifest["disabled"], bool):
                    issues.append("disabled 字段必须为布尔值")

                for str_field in ("version", "displayName", "homepage"):
                    if str_field in manifest:
                        val = manifest[str_field]
                        if not isinstance(val, str):
                            issues.append(f"{str_field} 字段必须为字符串")
                        elif str_field == "version":
                            version = val.strip()

                if "author" in manifest:
                    author = manifest["author"]
                    if isinstance(author, str):
                        pass
                    elif isinstance(author, dict):
                        if not isinstance(author.get("name"), str) or not author["name"].strip():
                            issues.append("author 对象必须包含非空字符串字段 name")
                    else:
                        issues.append("author 字段必须为字符串或包含 name 字段的对象")

                if "repository" in manifest:
                    repo = manifest["repository"]
                    if isinstance(repo, str):
                        pass
                    elif isinstance(repo, dict):
                        if not isinstance(repo.get("url"), str) or not repo["url"].strip():
                            issues.append("repository 对象必须包含非空字符串字段 url")
                    else:
                        issues.append("repository 字段必须为字符串或包含 url 字段的对象")

                logo = manifest.get("logo")
                if logo is not None:
                    if not isinstance(logo, str) or not logo.strip():
                        issues.append("logo 字段必须为非空相对路径字符串")
                    else:
                        logo_clean = logo.strip()
                        logo_path = Path(logo_clean)
                        if logo_path.is_absolute() or "://" in logo_clean:
                            issues.append(
                                f"logo `{logo_clean}` 必须为插件内相对路径，不能使用 URL 或绝对路径"
                            )
                        else:
                            resolved_entry = entry.resolve()
                            resolved_logo = (entry / logo_path).resolve()
                            if not resolved_logo.is_relative_to(resolved_entry):
                                issues.append(
                                    f"logo `{logo_clean}` 指向插件目录之外，禁止路径穿越"
                                )
                            elif logo_path.suffix.lower() not in ALLOWED_LOGO_SUFFIXES:
                                issues.append(f"logo `{logo_clean}` 后缀不受支持")
                            elif not resolved_logo.is_file():
                                issues.append(f"logo 指向的文件不存在：`{logo_clean}`")

                prompts = manifest.get("suggestedPrompts")
                if prompts is not None:
                    if not isinstance(prompts, list) or not all(
                        isinstance(item, str) and item.strip() for item in prompts
                    ):
                        issues.append("suggestedPrompts 必须为非空字符串数组")
                    elif len(prompts) > 3:
                        issues.append("suggestedPrompts 最多支持 3 条")

    invalid_bundled = [s for s in bundled_skills if not s["valid"]]
    for bad_skill in invalid_bundled:
        issues.append(f"内置 skill `{bad_skill['directory']}` 校验未通过：{'；'.join(bad_skill['issues'])}")

    return {
        "directory": entry.name,
        "name": plugin_name,
        "version": version,
        "skills": bundled_skills,
        "has_rules": (entry / "rules").is_dir(),
        "has_mcp": (entry / "mcp_config.json").is_file(),
        "valid": len(issues) == 0,
        "issues": issues,
    }


def validate_plugins(plugins_root: Path) -> list[dict[str, Any]]:
    """检查 `.agents/plugins/` 下每个插件目录的 plugin.json 与内置 skills 规范性。"""
    results: list[dict[str, Any]] = []
    if not plugins_root.is_dir():
        return results

    seen_names: dict[str, str] = {}
    for entry in sorted(plugins_root.iterdir(), key=lambda p: p.name):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        results.append(validate_plugin_dir(entry, seen_names=seen_names))
    return results


def categorize_path(rel_path: str) -> str:
    """按工作区功能分区归类相对路径。"""
    norm = rel_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    if norm.startswith(".agents/plugins/"):
        return "plugins"
    if norm.startswith(".agents/skills/"):
        return "skills"
    if norm == "MEMORY.md" or norm.startswith("memory/"):
        return "memory"
    if norm.startswith("study/"):
        return "study"
    if norm.startswith("dev/"):
        return "dev"
    if norm.startswith("automation/"):
        return "automation"
    if norm.startswith("papers/"):
        return "papers"
    if norm in ("AGENTS.md", ".gitignore", ".python-version", "pyproject.toml", "uv.lock") or norm.startswith(
        ".vscode/"
    ):
        return "config"
    return "other"


def inspect_git_status(root: Path) -> dict[str, Any]:
    """只读读取 Git 变更状态并按功能区分类，同时标记高风险项。"""
    if not (root / ".git").exists():
        return {
            "available": False,
            "reason": "当前目录未检测到 .git 仓库",
            "total_changes": 0,
            "by_category": {},
            "risk_items": [],
        }

    try:
        proc = subprocess.run(
            ["git", "status", "--porcelain=v1", "-z", "-uall"],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError:
        return {
            "available": False,
            "reason": "未在系统 PATH 中找到 git 命令",
            "total_changes": 0,
            "by_category": {},
            "risk_items": [],
        }

    if proc.returncode != 0:
        return {
            "available": False,
            "reason": proc.stderr.strip() or f"git status 返回码 {proc.returncode}",
            "total_changes": 0,
            "by_category": {},
            "risk_items": [],
        }

    by_category: dict[str, list[dict[str, str]]] = {}
    risk_items: list[dict[str, str]] = []
    total = 0

    tokens = proc.stdout.split("\0")
    idx = 0
    while idx < len(tokens):
        entry = tokens[idx]
        idx += 1
        if not entry or len(entry) < 4:
            continue
        status_code = entry[:2]
        rel_path = entry[3:]
        if status_code[0] in ("R", "C") or status_code[1] in ("R", "C"):
            # -z 模式下重命名/复制条目后紧跟 NUL 分隔的原路径，必须消费跳过
            if idx < len(tokens):
                idx += 1
        category = categorize_path(rel_path)
        by_category.setdefault(category, []).append({"status": status_code, "path": rel_path})
        total += 1

        if "D" in status_code:
            risk_items.append({"type": "deletion", "path": rel_path, "detail": f"存在删除变更 ({status_code})"})
        if SENSITIVE_NAME_PATTERN.search(rel_path):
            risk_items.append(
                {"type": "sensitive", "path": rel_path, "detail": "疑似敏感配置文件，提交前请人工确认"}
            )

    return {
        "available": True,
        "reason": "",
        "total_changes": total,
        "by_category": by_category,
        "risk_items": risk_items,
    }


def check_workspace(root: Path) -> dict[str, Any]:
    """执行完整工作区只读体检并返回结构化字典。"""
    resolved_root = root.resolve()
    if not resolved_root.is_dir():
        raise FileNotFoundError(f"指定的工作区根目录不存在或不是目录：{resolved_root}")
    missing_files = [rel for rel in REQUIRED_FILES if not (resolved_root / rel).is_file()]
    missing_dirs = [rel for rel in EXPECTED_DIRS if not (resolved_root / rel).is_dir()]
    skills = validate_skills(resolved_root / ".agents" / "skills")
    plugins = validate_plugins(resolved_root / ".agents" / "plugins")
    invalid_skills = [s for s in skills if not s["valid"]]
    invalid_plugins = [p for p in plugins if not p["valid"]]
    git_info = inspect_git_status(resolved_root)

    errors_count = len(missing_files) + len(missing_dirs) + len(invalid_skills) + len(invalid_plugins)
    warnings_count = len(git_info.get("risk_items", []))

    return {
        "root": str(resolved_root),
        "healthy": errors_count == 0,
        "errors_count": errors_count,
        "warnings_count": warnings_count,
        "missing_files": missing_files,
        "missing_dirs": missing_dirs,
        "skills": skills,
        "plugins": plugins,
        "git": git_info,
    }


def render_markdown(report: dict[str, Any]) -> str:
    """将工作区体检结果渲染为中文 Markdown 报告。"""
    status_label = "通过" if report["healthy"] else f"存在 {report['errors_count']} 项结构错误"
    lines: list[str] = [
        "# Antigravity 工作区体检报告",
        "",
        f"- **工作根目录**：`{report['root']}`",
        f"- **结构检查**：{status_label}",
        f"- **高风险提醒数**：{report['warnings_count']}",
        "",
        "## 1. 核心文件与分区完整性",
    ]

    if not report["missing_files"] and not report["missing_dirs"]:
        lines.append("- 核心规则、记忆档案、Python 3.12 配置及五大功能分区均齐全。")
    else:
        for fpath in report["missing_files"]:
            lines.append(f"- [缺失文件] `{fpath}`")
        for dpath in report["missing_dirs"]:
            lines.append(f"- [缺失目录] `{dpath}/`")

    lines.extend(["", "## 2. 工作区自定义 Skill 与插件规范校验"])
    plugins = report.get("plugins", [])
    if plugins:
        lines.append("### 插件套件（`.agents/plugins/`）")
        for plugin in plugins:
            badge = "通过" if plugin["valid"] else "异常"
            ver = f" v{plugin['version']}" if plugin.get("version") else ""
            skill_names = ", ".join(s["directory"] for s in plugin.get("skills", []))
            skill_note = f"（内置 Skills：{skill_names}）" if skill_names else ""
            lines.append(f"- `{plugin['directory']}`{ver}：[{badge}]{skill_note}")
            for issue in plugin["issues"]:
                lines.append(f"  - 问题：{issue}")

    if not report["skills"]:
        if not plugins:
            lines.append("- 当前 `.agents/skills/` 与 `.agents/plugins/` 下尚未创建自定义 Skill 或插件。")
        else:
            lines.append("- `.agents/skills/` 下无独立散装 Skill（均已由上述插件统一托管）。")
    else:
        if plugins:
            lines.append("### 独立散装 Skill（`.agents/skills/`）")
        for skill in report["skills"]:
            badge = "通过" if skill["valid"] else "异常"
            extras = []
            if skill["has_scripts"]:
                extras.append("scripts/")
            if skill["has_references"]:
                extras.append("references/")
            extra_str = f"（含 {', '.join(extras)}）" if extras else ""
            lines.append(f"- `{skill['directory']}`：[{badge}]{extra_str}")
            for issue in skill["issues"]:
                lines.append(f"  - 问题：{issue}")

    lines.extend(["", "## 3. Git 变更分类与风险提示"])
    git_info = report["git"]
    if not git_info["available"]:
        lines.append(f"- Git 检查不可用：{git_info['reason']}")
    elif git_info["total_changes"] == 0:
        lines.append("- 工作树干净，暂无未提交变更。")
    else:
        lines.append(f"- 当前共有 **{git_info['total_changes']}** 项未提交变更：")
        for cat, items in sorted(git_info["by_category"].items()):
            preview = ", ".join(f"`{i['path']}` ({i['status'].strip()})" for i in items[:6])
            more = f" 等 {len(items)} 项" if len(items) > 6 else ""
            lines.append(f"  - **{cat}**：{preview}{more}")

    if git_info.get("risk_items"):
        lines.append("- **高风险提醒**：")
        for risk in git_info["risk_items"]:
            lines.append(f"  - `{risk['path']}`：{risk['detail']}")

    return "\n".join(lines) + "\n"


def detect_default_root() -> Path:
    """从当前脚本路径向上推导工作区根目录（兼容散装 Skill 与插件目录）。"""
    for parent in Path(__file__).resolve().parents:
        if (parent / "AGENTS.md").is_file() and parent.name != "rules":
            return parent
    return Path.cwd()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="只读体检 Antigravity 工作区结构、自定义 Skill 与 Git 变更。")
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="工作区根目录（默认自动定位到当前工作区）",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="输出格式（markdown 或 json，默认 markdown）",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="严格模式：若存在结构错误则返回非 0 退出码",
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
    root = args.root if args.root is not None else detect_default_root()
    try:
        report = check_workspace(root)
    except (FileNotFoundError, ValueError, OSError) as exc:
        sys.stderr.write(f"[错误] 工作区体检失败：{exc}\n")
        return 1
    rendered = (
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.format == "json"
        else render_markdown(report)
    )
    sys.stdout.write(rendered)
    if args.strict and not report["healthy"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
