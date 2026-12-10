---
name: workspace-sync
description: >-
  Audits the Antigravity workspace health, validates custom skills frontmatter,
  categorizes Git changes, suggests Chinese Conventional Commit messages, and
  drafts memory updates. Use when the user asks to check workspace status,
  organize Git commits, sync memory files, or run a routine project health check.
---

# 工作区维护、Git 规范提交与记忆同步

本技能用于对 `D:\反重力\Antigravity` 工作区执行只读巡检、整理 Git 变更并按 `AGENTS.md` 规则同步长期记忆。

## 标准执行流程

### 1. 运行工作区只读体检脚本
使用工作区 Python 3.12 隔离环境运行配套巡检脚本 [check_workspace.py](./scripts/check_workspace.py)：

```powershell
.\.venv\Scripts\python.exe .agents/plugins/research-toolkit/skills/workspace-sync/scripts/check_workspace.py
```

脚本会只读检查以下内容（不修改任何文件）：
- 核心规则、长期记忆档案（`AGENTS.md`、`MEMORY.md`、`memory/*.md`）与 Python 3.12 配置文件完整性
- 五大功能分区（`dev/`、`study/`、`papers/`、`automation/`、`.agents/skills/`）完整性
- `.agents/skills/*/SKILL.md` 与 `.agents/plugins/*/plugin.json`（含插件内 `skills/*/SKILL.md`）的规范合法性
- `git status` 变更分类汇总、删除项与疑似敏感文件（如 `.env`、密钥文件）高风险提醒

### 2. 判断是否需要更新长期记忆
结合巡检输出的变更分类，对照 `AGENTS.md` 长期记忆写入规则核查：
- 新项目启动、阶段里程碑完成或待办变化 → 拟定 `memory/PROJECTS.md` 更新项
- 出现重要架构/工具/口径决策 → 拟定 `memory/DECISIONS.md` 更新项
- 发现稳定且长期有用的协作偏好 → 拟定 `memory/PROFILE.md` 更新项
- 遇到值得避免的典型错误与根因 → 拟定 `memory/ERRORS.md` 更新项
- 普通临时改动、草稿或未确认猜测 → **不写入记忆**；若不确定是否值得长期保存，先向用户询问。

### 3. 整理 Git 提交建议（仅在用户需要时执行提交）
- 如存在代码或脚本修改，先确认对应单元测试已通过。
- 根据变更类别拟定简洁的中文 Conventional Commit 标题：
  - `feat(<范围>): 新增……`
  - `fix(<范围>): 修复……`
  - `docs(<范围>): 更新……`
  - `chore(<范围>): 维护……`
- **安全红线**：若巡检报告检出删除文件、疑似敏感文件或工作区外路径风险，必须先明确提示并征求用户确认，严禁直接执行 `git add -A` 或推送到外部远端。

### 4. 输出汇报
汇报结果时必须明确区分：
1. **已完成**（含已更新的记忆文件及修改原因）
2. **未完成**（如尚未提交的改动或待补充项）
3. **存在风险**（如缺失规范字段、未忽略的临时/敏感文件、待运行测试）
