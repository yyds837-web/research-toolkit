"""research-toolkit 插件整体清单与目录规范自检测试。"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
CHECK_SCRIPTS_DIR = PLUGIN_ROOT / "skills" / "workspace-sync" / "scripts"
if str(CHECK_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(CHECK_SCRIPTS_DIR))

import check_workspace  # noqa: E402

EXPECTED_SKILLS = ("exp-data-analysis", "paper-note-builder", "workspace-sync")


class TestResearchToolkitBundle(unittest.TestCase):
    def test_plugin_manifest_and_assets_are_valid(self) -> None:
        manifest_path = PLUGIN_ROOT / "plugin.json"
        self.assertTrue(manifest_path.is_file(), "缺少 plugin.json")

        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        self.assertEqual(manifest.get("name"), "research-toolkit")
        self.assertEqual(
            manifest.get("repository"),
            "https://github.com/yyds837-web/research-toolkit",
        )
        self.assertTrue(manifest.get("description", "").strip())

        unknown = set(manifest.keys()) - check_workspace.ALLOWED_PLUGIN_FIELDS
        self.assertEqual(unknown, set(), f"plugin.json 包含未受支持的顶层字段: {unknown}")

        logo_rel = manifest.get("logo", "")
        self.assertEqual(logo_rel, "assets/logo.svg")
        logo_path = PLUGIN_ROOT / logo_rel
        self.assertTrue(logo_path.is_file(), "logo.svg 文件不存在")
        self.assertIn("<svg", logo_path.read_text(encoding="utf-8"))

        prompts = manifest.get("suggestedPrompts", [])
        self.assertEqual(len(prompts), 3)
        self.assertTrue(all(isinstance(p, str) and p.strip() for p in prompts))

    def test_docs_license_and_rules_are_compliant(self) -> None:
        self.assertTrue((PLUGIN_ROOT / "README.md").is_file())
        self.assertTrue((PLUGIN_ROOT / "LICENSE").is_file())

        rules_md = PLUGIN_ROOT / "rules" / "AGENTS.md"
        self.assertTrue(rules_md.is_file(), "缺少 rules/AGENTS.md")
        rules_text = rules_md.read_text(encoding="utf-8")
        self.assertTrue(rules_text.strip())
        # 按 Antigravity 插件规范，rules/AGENTS.md 应为纯 Markdown，不含 frontmatter
        self.assertFalse(rules_text.lstrip().startswith("---"))

    def test_all_bundled_skills_valid_and_no_stale_paths(self) -> None:
        skills_results = check_workspace.validate_skills(PLUGIN_ROOT / "skills")
        found_dirs = tuple(item["directory"] for item in skills_results)
        self.assertEqual(found_dirs, EXPECTED_SKILLS)

        for item in skills_results:
            self.assertTrue(item["valid"], f"Skill `{item['directory']}` 校验失败: {item['issues']}")
            skill_md = PLUGIN_ROOT / "skills" / item["directory"] / "SKILL.md"
            text = skill_md.read_text(encoding="utf-8")
            self.assertNotIn(
                f".agents/skills/{item['directory']}/scripts/",
                text,
                f"{skill_md} 仍残留旧版 .agents/skills/ 脚本路径",
            )

    def test_validate_plugin_dir_passes_in_isolation_and_when_renamed(self) -> None:
        entry = check_workspace.validate_plugin_dir(PLUGIN_ROOT)
        self.assertTrue(entry["valid"], f"插件自检未通过: {entry['issues']}")
        self.assertEqual(entry["name"], "research-toolkit")
        self.assertEqual(len(entry["skills"]), 3)

        # 复制到隔离临时目录并重命名父目录，验证不依赖同级目录或硬编码目录名
        with tempfile.TemporaryDirectory() as tmp:
            isolated_plugins_dir = Path(tmp) / "plugins"
            renamed_clone = isolated_plugins_dir / "custom-fork-dir"
            shutil.copytree(
                PLUGIN_ROOT,
                renamed_clone,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"),
            )
            plugins = check_workspace.validate_plugins(isolated_plugins_dir)
            self.assertEqual(len(plugins), 1)
            self.assertTrue(plugins[0]["valid"], f"隔离重命名克隆自检未通过: {plugins[0]['issues']}")
            self.assertEqual(plugins[0]["directory"], "custom-fork-dir")
            self.assertEqual(plugins[0]["name"], "research-toolkit")
            self.assertEqual(len(plugins[0]["skills"]), 3)


if __name__ == "__main__":
    unittest.main()
