# 中文单篇论文精读笔记标准模板

所有由 `paper-note-builder` 生成的笔记均遵循以下结构，兼顾机器可索引（顶部 YAML frontmatter）与科研复盘可读性（正文 6 大板块）。

## 1. YAML Frontmatter 规范

```yaml
---
paper_id: Chen2025
title: "论文完整英文或中文标题"
authors: "第一作者, 第二作者, ..."
year: 2025
journal: "期刊名称, 卷(期): 页码/文章号"
doi: "10.xxxx/xxxxx"
topic: "OPC-CSA 注浆材料"
tags: [OPC-CSA, 早期水化, 动力学]
pdf_path: "study/grouting-material/literature/pdfs/Chen2025_OPC_CSA_EarlyHydration.pdf"
curated_records: 27
status: "draft" # draft | reviewed | cited
updated_at: "2026-12-08"
---
```

字段说明：
- `paper_id`（必填）：唯一标识，仅限英文字母、数字、下划线或连字符，推荐 `<姓><年>`（如 `Chen2025`）。
- `title`（必填）：论文原始标题。
- `year`（必填）：4 位年份数字。
- `status`：`draft`（已建框架/导入数据，待补精读）、`reviewed`（已完成全文精读）、`cited`（已正式引用入论文/综述）。
- `pdf_path`：相对于工作区根目录的路径（使用正斜杠 `/`），便于跨平台点击与脚本校验。

## 2. 正文六大板块

1. **基础文献档案**：作者、年份、期刊、DOI、本地 PDF 链接、关联溯源记录数。
2. **核心问题与一句话结论**：3–5 行讲清楚背景痛点、实验变量与核心发现。
3. **实验体系与关键方法**：原材料、水胶比、外加剂、养护与搅拌制度、测试标准。
4. **关键实验数据（已溯源）**：优先由 `build_paper_note.py scaffold --curated-json` 自动导入并附页码；若无 JSON，则手工整理为 Markdown 表格并标注页码（`p.X`）。
5. **机理解析与对本课题的启示**：提炼可直接指导自身实验设计或论文写作的要点。
6. **局限性、边界条件与待核实项**：记录与自身体系的差异（如水胶比不同、龄期不同、未测某性能）及后续待查证问题。
