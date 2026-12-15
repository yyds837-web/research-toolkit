"""check_workspace.py 单元测试。"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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

            # 初始化独立临时 Git 仓库并提交基线（含待重命名文件）
            (root / "dev" / "old_mod.py").write_text("x = 1\n", encoding="utf-8")
            subprocess.run(["git", "init"], cwd=root, capture_output=True, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=root, capture_output=True, check=True)
            subprocess.run(["git", "config", "user.email", "test@local"], cwd=root, capture_output=True, check=True)
            subprocess.run(["git", "add", "."], cwd=root, capture_output=True, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=root, capture_output=True, check=True)

            # 制造多种变更：记忆更新、技能新增、配置更新、dev 新增与重命名、疑似敏感文件、删除文件
            (root / "memory" / "PROJECTS.md").write_text("# updated\n", encoding="utf-8")
            (root / ".agents" / "skills" / "new-skill").mkdir(parents=True)
            (root / ".agents" / "skills" / "new-skill" / "SKILL.md").write_text(
                "---\nname: new-skill\ndescription: test\n---\n", encoding="utf-8"
            )
            (root / ".python-version").write_text("3.12\n", encoding="utf-8")
            (root / "dev" / "app.py").write_text("print('hi')\n", encoding="utf-8")
            subprocess.run(
                ["git", "mv", "dev/old_mod.py", "dev/renamed mod.py"],
                cwd=root,
                capture_output=True,
                check=True,
            )
            (root / ".env.local").write_text("API_KEY=demo\n", encoding="utf-8")
            (root / "memory" / "ERRORS.md").unlink()

            git_info = check_workspace.inspect_git_status(root)
            self.assertTrue(git_info["available"])
            self.assertIn("memory", git_info["by_category"])
            self.assertIn("skills", git_info["by_category"])
            self.assertIn("config", git_info["by_category"])
            self.assertIn("dev", git_info["by_category"])
            dev_paths = [i["path"] for i in git_info["by_category"]["dev"]]
            self.assertIn("dev/renamed mod.py", dev_paths)
            self.assertNotIn("dev/old_mod.py", dev_paths)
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

    def test_frontmatter_multiline_blank_lines_block_headers_and_inline_comments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill_md = Path(tmp) / "SKILL.md"
            skill_md.write_text(
                "---\n"
                "name: multi-skill # inline comment\n"
                "description: >+ # folded keep\n"
                "  First paragraph line.\n"
                "\n"
                "  Second paragraph after blank line.\n"
                "  \n"
                "  Third paragraph after whitespace line.\n"
                'summary: "Keep # inside quotes" # trailing comment\n'
                "notes: |-2\n"
                "  Literal indented line 1.\n"
                "\n"
                "  Literal indented line 2.\n"
                "---\n\n"
                "# Body\n",
                encoding="utf-8",
            )
            fm = check_workspace.parse_skill_frontmatter(skill_md)
            self.assertEqual(fm["name"], "multi-skill")
            self.assertEqual(
                fm["description"],
                "First paragraph line. Second paragraph after blank line. Third paragraph after whitespace line.",
            )
            self.assertEqual(fm["summary"], "Keep # inside quotes")
            self.assertEqual(fm["notes"], "Literal indented line 1. Literal indented line 2.")

    def test_plugin_logo_traversal_strip_and_optional_field_types(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugins_root = root / ".agents" / "plugins"
            plugins_root.mkdir(parents=True)
            # 在插件目录外放一个真实存在的 svg，验证 ../ 越界仍被拦截
            (plugins_root / "outside.svg").write_text("<svg/>", encoding="utf-8")

            # 1. logo 带首尾空白但合法 + 完整合法可选字段
            ok_plugin = plugins_root / "ok-kit"
            (ok_plugin / "assets").mkdir(parents=True)
            (ok_plugin / "assets" / "logo.svg").write_text("<svg/>", encoding="utf-8")
            (ok_plugin / "plugin.json").write_text(
                json.dumps(
                    {
                        "name": "ok-kit",
                        "displayName": "OK Kit",
                        "version": "1.2.0",
                        "description": "Valid optional fields",
                        "homepage": "https://example.com",
                        "author": {"name": "Research Team"},
                        "repository": {"url": "https://example.com/repo"},
                        "disabled": False,
                        "logo": "  assets/logo.svg  ",
                    }
                ),
                encoding="utf-8",
            )
            ok_res = check_workspace.validate_plugin_dir(ok_plugin)
            self.assertTrue(ok_res["valid"], msg=ok_res["issues"])

            # 2. logo 路径穿越 + 非法字段类型
            evil_plugin = plugins_root / "evil-kit"
            evil_plugin.mkdir(parents=True)
            (evil_plugin / "plugin.json").write_text(
                json.dumps(
                    {
                        "name": "evil-kit",
                        "description": "Invalid types and logo traversal",
                        "logo": "../outside.svg",
                        "disabled": "false",
                        "version": 123,
                        "displayName": 456,
                        "homepage": ["not-a-str"],
                        "author": {"email": "missing-name@example.com"},
                        "repository": {"name": "missing-url"},
                    }
                ),
                encoding="utf-8",
            )
            evil_res = check_workspace.validate_plugin_dir(evil_plugin)
            self.assertFalse(evil_res["valid"])
            joined = "\n".join(evil_res["issues"])
            self.assertIn("路径穿越", joined)
            self.assertIn("disabled", joined)
            self.assertIn("version", joined)
            self.assertIn("displayName", joined)
            self.assertIn("homepage", joined)
            self.assertIn("author", joined)
            self.assertIn("repository", joined)

    def test_non_utf8_and_directory_resilience_in_skills_and_plugins(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skills_root = root / ".agents" / "skills"
            # SKILL.md 实际是目录
            (skills_root / "dir-skill" / "SKILL.md").mkdir(parents=True)
            # SKILL.md 非 UTF-8 编码
            bad_skill = skills_root / "bin-skill"
            bad_skill.mkdir(parents=True)
            (bad_skill / "SKILL.md").write_bytes(b"\xff\xfe\x80\x81")

            skill_results = check_workspace.validate_skills(skills_root)
            self.assertEqual(len(skill_results), 2)
            self.assertTrue(all(not item["valid"] for item in skill_results))

            plugins_root = root / ".agents" / "plugins"
            # plugin.json 实际是目录
            (plugins_root / "dir-plugin" / "plugin.json").mkdir(parents=True)
            # plugin.json 非 UTF-8 编码
            bad_plugin = plugins_root / "bin-plugin"
            bad_plugin.mkdir(parents=True)
            (bad_plugin / "plugin.json").write_bytes(b"\xff\xfe\x80\x81")

            plugin_results = check_workspace.validate_plugins(plugins_root)
            self.assertEqual(len(plugin_results), 2)
            self.assertTrue(all(not item["valid"] for item in plugin_results))

    def test_inspect_git_status_porcelain_z_renames_copies_and_arrow_filenames(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()

            # 模拟 -z 输出：含字面 " -> " 的路径、重命名条目(后跟原路径)、复制条目(后跟原路径)与中文路径
            fake_stdout = (
                "?? dev/a -> b.txt\0"
                "R  dev/renamed target.py\0dev/old source.py\0"
                "C  study/copied 报告.csv\0study/orig 报告.csv\0"
                " D memory/ERRORS.md\0"
            )
            fake_proc = subprocess.CompletedProcess(
                args=["git", "status", "--porcelain=v1", "-z", "-uall"],
                returncode=0,
                stdout=fake_stdout,
                stderr="",
            )
            with mock.patch("subprocess.run", return_value=fake_proc):
                git_info = check_workspace.inspect_git_status(root)

            self.assertTrue(git_info["available"])
            self.assertEqual(git_info["total_changes"], 4)
            dev_paths = [item["path"] for item in git_info["by_category"]["dev"]]
            self.assertEqual(dev_paths, ["dev/a -> b.txt", "dev/renamed target.py"])
            study_paths = [item["path"] for item in git_info["by_category"]["study"]]
            self.assertEqual(study_paths, ["study/copied 报告.csv"])
            # 原路径不应被误解析为独立变更条目
            all_paths = [item["path"] for items in git_info["by_category"].values() for item in items]
            self.assertNotIn("dev/old source.py", all_paths)
            self.assertNotIn("study/orig 报告.csv", all_paths)

    def test_invalid_root_returns_error_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing_root = Path(tmp) / "does_not_exist"
            with self.assertRaises(FileNotFoundError):
                check_workspace.check_workspace(missing_root)

            file_root = Path(tmp) / "not_a_dir.txt"
            file_root.write_text("hi", encoding="utf-8")
            with self.assertRaises(FileNotFoundError):
                check_workspace.check_workspace(file_root)

            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT_DIR / "check_workspace.py"),
                    "--root",
                    str(missing_root),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("错误", proc.stderr)


if __name__ == "__main__":
    unittest.main()
