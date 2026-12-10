---
name: paper-note-builder
description: >-
  Builds standardized Chinese paper reading notes under papers/notes/ from a
  local PDF, DOI, or curated literature JSON dataset, validates note metadata,
  and automatically updates papers/notes/INDEX.md. Use when the user asks to
  create a reading note for a paper, summarize a paper into papers/notes/,
  convert curated JSON records into structured study notes, or refresh the
  paper notes index.
---

# 单篇论文中文精读笔记与索引构建规范

本技能用于将单篇学术论文（来自本地 PDF、DOI 检索结果或 `dataset-curator` 生成的溯源 JSON 数据集）沉淀为结构统一、可溯源的中文精读笔记，落盘至 `papers/notes/` 并自动维护目录索引 `papers/notes/INDEX.md`。

## 环境与目录约定

- **Python 环境**：统一使用工作区 `uv` 管理的 Python 3.12 隔离环境（`.\.venv\Scripts\python.exe` 或 `uv run --no-sync python`）。
- **笔记存放位置**：默认输出到 `papers/notes/<paper_id>.md`（推荐 `paper_id` 命名格式为 `<第一作者姓><年份>`，如 `Chen2025`、`Wang2023`）。
- **模板参考**：完整章节与字段规范见 [note-template.md](./references/note-template.md)。

## 标准执行流程

### 1. 收集并核实论文信息（严禁编造）
在生成笔记前，按以下优先级核实论文元数据与实验数据：
1. 若工作区已有对应 PDF（如 `study/*/literature/pdfs/` 或 `papers/`），结合已拆解文本、文献综述或 `paper-processing` 核实标题、作者、年份、期刊、DOI 与页码。
2. 若工作区已有已验证的溯源数据集（如 `curated_*_literature.json`），优先通过 `--curated-json` 直接导入对应 `paper_id` 的结构化数据与页码溯源，避免人工抄录出错。
3. 任何未查证的字段（如缺失 DOI 或未测性能指标）必须保持为空或注明「待核实」，**禁止凭记忆猜测或补造数值**。

### 2. 生成标准化笔记脚手架
使用零依赖配套脚本 [build_paper_note.py](./scripts/build_paper_note.py) 生成或预览笔记（默认只创建新文件，**不覆盖**已有笔记以保护人工批注）：

```powershell
# 先只读预览，确认结构无误
.\.venv\Scripts\python.exe .agents/plugins/research-toolkit/skills/paper-note-builder/scripts/build_paper_note.py scaffold `
  --paper-id Chen2025 `
  --title "Early Hydration Characteristics and Kinetics Model of OPC-CSA Composites" `
  --authors "Jincai Chen et al." `
  --year 2025 `
  --journal "Materials, 18(11): 2559" `
  --doi "10.3390/ma18112559" `
  --pdf "study/grouting-material/literature/pdfs/Chen2025_OPC_CSA_EarlyHydration.pdf" `
  --tags "OPC-CSA,早期水化,动力学" `
  --curated-json "study/grouting-material/literature/curated_grouting_literature.json" `
  --dry-run
```

确认无误后去掉 `--dry-run` 正式写入；脚本会同步刷新 `papers/notes/INDEX.md`。

### 3. 精读补全核心洞见
脚本生成的笔记会自动填充 YAML frontmatter、基础档案与溯源数据表；随后结合论文全文补全以下深度分析板块（保留溯源页码标注，如 `p.5`）：
- **一句话结论与研究问题**：这篇论文解决了什么痛点？核心发现是什么？
- **实验体系与关键方法**：原材料配比、养护/搅拌制度、关键表征手段。
- **机理总结与对本课题的启示**：明确映射到当前研究课题（如 OPC–CSA 注浆配方优化、表征设计或实验防坑点）。
- **局限性与待核实问题**：如测试条件差异、未测指标或与其它文献的矛盾点。

### 4. 校验笔记规范与刷新索引
完成编辑后，执行索引同步与合规体检：

```powershell
.\.venv\Scripts\python.exe .agents/plugins/research-toolkit/skills/paper-note-builder/scripts/build_paper_note.py sync-index --notes-dir papers/notes
.\.venv\Scripts\python.exe .agents/plugins/research-toolkit/skills/paper-note-builder/scripts/build_paper_note.py validate --notes-dir papers/notes
```

## 安全与质量红线

- **不静默覆盖**：未获用户明确要求时，禁止加 `--overwrite` 覆写已有精读笔记。
- **路径限制**：仅在当前工作区（`D:\反重力\Antigravity`）内读写笔记与索引。
- **汇报规范**：交付时明确列出**已完成**（新建/更新的笔记路径、导入的溯源条数、索引刷新状态）、**未完成**（待人工补充的精读项）与**存在风险**（如缺失 DOI、本地 PDF 链接失效或未核实结论）。
