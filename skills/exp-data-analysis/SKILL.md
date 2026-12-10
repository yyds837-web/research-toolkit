---
name: exp-data-analysis
description: >-
  Standard workflow for experimental and scientific dataset auditing, cleaning,
  300 DPI Chinese publication-grade plotting, and unit testing in this workspace.
  Use when the user provides experimental CSV/tabular data, asks to clean or
  validate lab records, generate scientific charts, or build a reproducible
  research analysis pipeline.
---

# 科研数据分析与 300 DPI 中文出图规范

本技能沉淀了本工作区验证过的科研数据处理与可视化标准流程，适用于实验记录清洗、异常排查、统计分析与中文论文级出图。

## 环境与目录约定

- **Python 环境**：统一使用工作区 `uv` 管理的 Python 3.12 隔离环境（`.\.venv\Scripts\python.exe` 或 `uv run --no-sync python`），禁止默认调用系统旧版 Python。
- **推荐目录结构**（每个独立研究课题）：
  ```text
  <topic>/
  ├── data/raw/        # 原始实验数据（严格只读，禁止覆盖修改）
  ├── data/processed/  # 清洗后的规范化数据与统计摘要
  ├── analysis/        # 清洗脚本、绘图脚本与对应单元测试
  ├── figures/         # 300 DPI 中文科研图
  └── drafts/          # 分析报告与论文草稿
  ```

## 标准执行流程

### 1. 原始数据只读归档与体检
1. 确认原始文件已放入 `data/raw/` 且后续脚本**只读不写**。
2. 运行配套只读体检脚本排查缺失值、非数值/截尾符号、疑似小数点 10 倍误录和重复行：
   ```powershell
   .\.venv\Scripts\python.exe .agents/plugins/research-toolkit/skills/exp-data-analysis/scripts/audit_dataset.py <path-to-raw.csv>
   ```
   脚本源码见 [audit_dataset.py](./scripts/audit_dataset.py)。

### 2. 口径核实（先确认，不猜测）
- 若体检发现以下任意情况，**必须先向用户确认口径**，禁止擅自删除、猜测或静默修正：
  - 疑似小数点/数量级误录（如数值偏离同列中位数 ≥ 5 倍）
  - 截尾值或文字占位（如 `>400`、`未测`、`无`）
  - 物理单位不统一（如荷载 kN 与强度 MPa 混用、原样质量与折固质量混用）
  - 潜在混杂因素（如季节温差、原材料批次/受潮变化、仪器更换）
- 经用户确认的修正规则必须**在清洗脚本中显式留痕**（附校正说明与原值记录），不得直接改动 `data/raw/`。

### 3. 编写清洗脚本与单元测试
- 读写 CSV 统一使用 `encoding="utf-8-sig"`，避免 Windows Excel 导出 BOM 或中文乱码。
- 将清洗与统计输出写入 `data/processed/`（如 `*_clean.csv`、`eda_summary.json`）。
- 为清洗逻辑编写 `unittest` 单元测试，覆盖：行数守恒、关键换算公式精度、已确认异常校正留痕、门槛达标判定边界值。

### 4. 绘制 300 DPI 中文科研图与目视质检
- 绘图前阅读 [plotting-standards.md](./references/plotting-standards.md)，严格遵循无头渲染（`matplotlib.use("Agg")`）、中文字体回退链、负号显示修正和 300 DPI 输出规范。
- 为绘图脚本编写测试，验证全部目标 PNG 文件正常生成且非空。
- **目视质检**：生成图片后，务必使用 `read_file` 查看关键成图，检查是否存在文字重叠、图例遮挡数据点、坐标轴截断或中文方块乱码。

### 5. 验证与汇报
1. 使用工作区 Python 3.12 运行全部单元测试：
   ```powershell
   .\.venv\Scripts\python.exe -m unittest discover -s <analysis-dir> -p "test_*.py" -v
   ```
2. 汇报结果时，按工作区规范明确区分**已完成**、**未完成**和**存在风险**事项（如样本量不足、混杂因素、待核实异常值）。
