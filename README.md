# Research Toolkit（Antigravity 科研效率插件套件）

[![Unit Tests](https://github.com/yyds837-web/research-toolkit/actions/workflows/test.yml/badge.svg)](https://github.com/yyds837-web/research-toolkit/actions/workflows/test.yml)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/Runtime-Zero%203rd--Party%20Deps-10B981)](#特点)
[![License: MIT](https://img.shields.io/badge/License-MIT-F59E0B)](LICENSE)

`research-toolkit` 是一个面向实验科研与学术写作场景的 **Antigravity 标准插件包**，将实验数据只读体检与 300 DPI 中文论文出图、单篇论文溯源精读笔记构建、以及工作区合规巡检与 Git 规范提交收拢为一个可统一安装、启用与禁用的插件单元。

## 特点

- **零第三方依赖脚本**：全部配套 CLI 工具仅依赖 Python 3.12+ 标准库，克隆即用、不污染环境。
- **默认只读与防覆盖安全设计**：数据体检与工作区巡检严格只读；论文笔记生成默认拒绝覆写已有文件，保护人工批注。
- **全套自动化单元测试**：每个技能脚本及插件整体清单均配套 `unittest` 单元测试，便于持续演进与回归验证。
- **开箱即用的 Antigravity 插件结构**：遵循标准 `plugin.json` + `skills/` + `rules/` + `assets/` 规范，支持工作区级自动发现与全局安装复用。

## 内含技能（Skills）

| Skill 名称 | 核心能力 | 配套脚本与参考 |
| :--- | :--- | :--- |
| `exp-data-analysis` | 实验 CSV 数据只读体检（缺失值、截尾符号 `>400`、非数值异常、疑似小数点数量级误录、重复行）与 300 DPI 中文出版级出图规范 | `skills/exp-data-analysis/scripts/audit_dataset.py`<br>`skills/exp-data-analysis/references/plotting-standards.md` |
| `paper-note-builder` | 标准化中文单篇论文精读笔记脚手架生成、`curated_*.json` 溯源数据自动导入、`INDEX.md` 自动刷新与元数据/PDF 链接严格校验 | `skills/paper-note-builder/scripts/build_paper_note.py`<br>`skills/paper-note-builder/references/note-template.md` |
| `workspace-sync` | Antigravity 工作区目录与记忆档案巡检、自定义 Skill 与插件清单（`plugin.json`）合规校验、Git 变更分类汇总与高风险敏感文件预警 | `skills/workspace-sync/scripts/check_workspace.py` |

## 目录结构

```text
research-toolkit/
├── plugin.json                                # 插件清单（name / displayName / version / repository / logo / suggestedPrompts）
├── README.md                                  # 插件说明文档
├── LICENSE                                    # MIT 开源许可
├── assets/
│   └── logo.svg                               # 128×128 透明背景高对比度矢量图标
├── rules/
│   └── AGENTS.md                              # 插件启用时生效的通用科研质量规则
├── skills/
│   ├── exp-data-analysis/
│   │   ├── SKILL.md
│   │   ├── references/plotting-standards.md
│   │   └── scripts/{audit_dataset.py, test_audit_dataset.py}
│   ├── paper-note-builder/
│   │   ├── SKILL.md
│   │   ├── references/note-template.md
│   │   └── scripts/{build_paper_note.py, test_build_paper_note.py}
│   └── workspace-sync/
│       ├── SKILL.md
│       └── scripts/{check_workspace.py, test_check_workspace.py}
└── tests/
    ├── run_all_tests.py                       # 一键发现并运行全部单元测试（兼容连字符目录名）
    └── test_plugin_bundle.py                  # 插件清单与整体结构合规自检测试
```

## 安装与使用

### 方式一：作为工作区级插件（推荐，随项目共享）

将本仓库克隆或放置于项目根目录下的 `.agents/plugins/research-toolkit/`：

```powershell
git clone https://github.com/yyds837-web/research-toolkit.git .agents/plugins/research-toolkit
```

打开 Antigravity 工作区后会自动发现并启用该插件；可在 **Customizations（自定义）** 页面一键启用或禁用整个插件套件。

### 方式二：作为全局插件（本机所有工作区通用）

将本仓库克隆至 `~/.gemini/config/plugins/research-toolkit/`：

```powershell
git clone https://github.com/yyds837-web/research-toolkit.git "$HOME/.gemini/config/plugins/research-toolkit"
```

## 常用命令行示例

在工作区根目录使用 Python 3.12 运行（示例以工作区级路径 `.agents/plugins/research-toolkit/` 为准）：

```powershell
# 1. 实验 CSV 数据只读体检
python .agents/plugins/research-toolkit/skills/exp-data-analysis/scripts/audit_dataset.py path/to/raw.csv

# 2. 生成单篇论文中文精读笔记（先 dry-run 预览）
python .agents/plugins/research-toolkit/skills/paper-note-builder/scripts/build_paper_note.py scaffold `
  --paper-id Chen2025 --title "Early Hydration..." --year 2025 --dry-run

# 3. 刷新笔记索引并执行严格校验
python .agents/plugins/research-toolkit/skills/paper-note-builder/scripts/build_paper_note.py sync-index --notes-dir papers/notes
python .agents/plugins/research-toolkit/skills/paper-note-builder/scripts/build_paper_note.py validate --notes-dir papers/notes --strict

# 4. 工作区与插件健康体检
python .agents/plugins/research-toolkit/skills/workspace-sync/scripts/check_workspace.py --strict
```

## 运行全部单元测试

在插件根目录执行：

```powershell
python tests/run_all_tests.py
```

或在 Antigravity 工作区根目录使用隔离环境执行：

```powershell
.\.venv\Scripts\python.exe .agents/plugins/research-toolkit/tests/run_all_tests.py
```

## 开源许可

本项目采用 [MIT License](LICENSE) 开源。
