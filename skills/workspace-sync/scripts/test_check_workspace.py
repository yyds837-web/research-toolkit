"""check_workspace.py 单元测试。"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import check_workspace  # noqa: E402


def _create_minimal_workspace(root: Path) -> None:
    """在临时目录构造满足基础规范的最小工作区骨架。"""
    for rel_dir in check_workspace.EXPECTED_DIRS:
        (root / rel_dir).mkdir(parents=True, exist_ok=True)
    for rel_file in check_workspace.REQUIRED_FILES:
        file_path = root / rel_file
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text("# placeholder\n", encoding="utf-8")


class TestCheckWorkspace(unittest.TestCase):
    def test_healthy_workspace_with_valid_multiline_skill(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_minimal_workspace(root)
            skill_dir = root / ".agents" / "skills" / "demo-skill"
            (skill_dir / "scripts").mkdir(parents=True)
            (skill_dir / "SKILL.md").write_text(
                "---\n"
                "name: demo-skill\n"
                "description: >-\n"
                "  A multi-line description for demo-skill.\n"
                "  Used to test YAML folding parsing.\n"
                "---\n\n"
                "# Demo Skill\n",
                encoding="utf-8",
            )

            report = check_workspace.check_workspace(root)
            self.assertTrue(report["healthy"])
            self.assertEqual(report["errors_count"], 0)
            self.assertEqual(len(report["skills"]), 1)
            self.assertTrue(report["skills"][0]["valid"])
            self.assertTrue(report["skills"][0]["has_scripts"])

    def test_detects_missing_memory_and_invalid_skill_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_minimal_workspace(root)
            (root / "memory" / "ERRORS.md").unlink()

            bad_skill = root / ".agents" / "skills" / "bad-skill"
            bad_skill.mkdir(parents=True)
            (bad_skill / "SKILL.md").write_text(
                "---\nname: WrongName\n---\n# Missing description\n",
                encoding="utf-8",
            )

            report = check_workspace.check_workspace(root)
            self.assertFalse(report["healthy"])
            self.assertIn("memory/ERRORS.md", report["missing_files"])
            self.assertEqual(len(report["skills"]), 1)
            self.assertFalse(report["skills"][0]["valid"])
            self.assertGreaterEqual(len(report["skills"][0]["issues"]), 2)

            # 验证 CLI --strict 模式在结构异常时返回非 0
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT_DIR / "check_workspace.py"),
                    "--root",
                    str(root),
                    "--format",
                    "json",
                    "--strict",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            parsed = json.loads(proc.stdout)
            self.assertFalse(parsed["healthy"])

    def test_git_categorization_and_risk_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_minimal_workspace(root)

            # 初始化独立临时 Git 仓库并提交基线
            subprocess.run(["git", "init"], cwd=root, capture_output=True, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=root, capture_output=True, check=True)
            subprocess.run(["git", "config", "user.email", "test@local"], cwd=root, capture_output=True, check=True)
            subprocess.run(["git", "add", "."], cwd=root, capture_output=True, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=root, capture_output=True, check=True)

            # 制造多种变更：记忆更新、技能新增、配置更新、dev 新增、疑似敏感文件、删除文件
            (root / "memory" / "PROJECTS.md").write_text("# updated\n", encoding="utf-8")
            (root / ".agents" / "skills" / "new-skill").mkdir(parents=True)
            (root / ".agents" / "skills" / "new-skill" / "SKILL.md").write_text(
                "---\nname: new-skill\ndescription: test\n---\n", encoding="utf-8"
            )
            (root / ".python-version").write_text("3.12\n", encoding="utf-8")
            (root / "dev" / "app.py").write_text("print('hi')\n", encoding="utf-8")
            (root / ".env.local").write_text("API_KEY=demo\n", encoding="utf-8")
            (root / "memory" / "ERRORS.md").unlink()

            git_info = check_workspace.inspect_git_status(root)
            self.assertTrue(git_info["available"])
            self.assertIn("memory", git_info["by_category"])
            self.assertIn("skills", git_info["by_category"])
            self.assertIn("config", git_info["by_category"])
            self.assertIn("dev", git_info["by_category"])
            risk_types = {r["type"] for r in git_info["risk_items"]}
            self.assertIn("sensitive", risk_types)
            self.assertIn("deletion", risk_types)

    def test_validates_plugins_manifest_and_bundled_skills(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _create_minimal_workspace(root)

            # 合法插件（含 logo、rules 与内置合法 skill）
            good_plugin = root / ".agents" / "plugins" / "good-kit"
            (good_plugin / "assets").mkdir(parents=True)
            (good_plugin / "assets" / "logo.svg").write_text("<svg/>", encoding="utf-8")
            (good_plugin / "skills" / "demo-a").mkdir(parents=True)
            (good_plugin / "skills" / "demo-a" / "SKILL.md").write_text(
                "---\nname: demo-a\ndescription: demo\n---\n# Demo A\n",
                encoding="utf-8",
            )
            (good_plugin / "plugin.json").write_text(
                json.dumps(
                    {
                        "name": "good-kit",
                        "version": "1.0.0",
                        "description": "Valid test plugin",
                        "logo": "assets/logo.svg",
                        "suggestedPrompts": ["Prompt 1", "Prompt 2", "Prompt 3"],
                    }
                ),
                encoding="utf-8",
            )

            report = check_workspace.check_workspace(root)
            self.assertTrue(report["healthy"])
            self.assertEqual(len(report["plugins"]), 1)
            self.assertTrue(report["plugins"][0]["valid"])
            self.assertEqual(len(report["plugins"][0]["skills"]), 1)

            # 非法插件：包含未知字段、缺失 logo 与内置非法 skill
            bad_plugin = root / ".agents" / "plugins" / "bad-kit"
            (bad_plugin / "skills" / "broken-skill").mkdir(parents=True)
            (bad_plugin / "skills" / "broken-skill" / "SKILL.md").write_text(
                "---\nname: WrongSkill\n---\n",
                encoding="utf-8",
            )
            (bad_plugin / "plugin.json").write_text(
                json.dumps(
                    {
                        "name": "bad-kit",
                        "description": "Invalid test plugin",
                        "logo": "assets/missing.svg",
                        "unexpectedField": True,
                    }
                ),
                encoding="utf-8",
            )

            bad_report = check_workspace.check_workspace(root)
            self.assertFalse(bad_report["healthy"])
            self.assertEqual(bad_report["errors_count"], 1)
            bad_entry = next(p for p in bad_report["plugins"] if p["directory"] == "bad-kit")
            self.assertFalse(bad_entry["valid"])
            self.assertGreaterEqual(len(bad_entry["issues"]), 3)
            self.assertEqual(check_workspace.categorize_path(".agents/plugins/good-kit/plugin.json"), "plugins")


if __name__ == "__main__":
    unittest.main()
