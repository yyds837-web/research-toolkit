"""research-toolkit 插件整体清单与目录规范自检测试。"""

from __future__ import annotations

import json
import sys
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

    def test_validate_plugins_passes_on_parent_plugins_dir(self) -> None:
        plugins = check_workspace.validate_plugins(PLUGIN_ROOT.parent)
        entry = next((p for p in plugins if p["directory"] == "research-toolkit"), None)
        self.assertIsNotNone(entry)
        assert entry is not None
        self.assertTrue(entry["valid"], f"插件自检未通过: {entry['issues']}")
        self.assertEqual(len(entry["skills"]), 3)


if __name__ == "__main__":
    unittest.main()
