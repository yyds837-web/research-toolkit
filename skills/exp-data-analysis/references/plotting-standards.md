# 300 DPI 中文科研绘图规范

本参考文档用于配合 `exp-data-analysis` 技能执行，确保本工作区产出的科研图表在 Windows 与无头终端环境下无乱码、排版清晰、可直接用于中文论文或汇报。

## 1. 基础渲染与字体配置

所有 Matplotlib 绘图脚本开头必须采用无头后端并配置中文无乱码字体链：

```python
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

def configure_style() -> None:
    """配置中文无乱码字体与科研绘图统一样式。"""
    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["axes.linewidth"] = 1.0
    plt.rcParams["grid.alpha"] = 0.28
    plt.rcParams["grid.linestyle"] = "--"
```

## 2. 分辨率与画布尺寸

- **分辨率**：`dpi=300`（`plt.subplots(..., dpi=300)` 与 `fig.savefig(..., dpi=300, bbox_inches="tight")` 保持一致）。
- **常用画布尺寸**（英寸）：
  - 单图标准比例：`(8.5, 5.8)` 至 `(9.5, 6.4)`
  - 双子图横向并排：`(12.0, 5.2)`
  - 四子图 2×2 面板：`(12.0, 9.0)`
- **保存格式**：优先输出 `.png`（300 DPI），如论文排版需要矢量图可同步导出 `.svg` 或 `.pdf`。

## 3. 配色与信息表达

- **高对比度且色盲友好**：连续变量优先使用 `viridis` / `cividis` / `plasma`；分类变量优先使用清晰区分的深色调（如 `#2980b9`、`#c0392b`、`#27ae60`、`#8e44ad`、`#d35400`），避免浅黄/亮绿直接画在白底上。
- **工程门槛与目标区**：使用虚线（`linestyle="--"`）与半透明浅色阴影（`alpha=0.12–0.18`）标出工程达标区，并在图例中注明具体阈值及单位。
- **截尾值 / 特殊点区分**：如存在 `>400 mm` 等截尾数据或唯一最优配方，必须使用不同标记形状（如三角形 `^`、星形 `*`）与显著边框颜色区分，严禁与普通精确值混用同一图元。
- **标注避让**：使用 `xytext` 偏移与细引导线（`arrowprops`）标注关键样本编号，避免遮挡邻近散点或图例。

## 4. 坐标轴、字号与单位

- 坐标轴标题必须带标准国际单位（如 `流动度 (mm)`、`24 h 抗压强度 (MPa)`、`掺量 (g)`），字号建议 11–13 pt；图标题 12–14 pt；刻度与图例 9–11 pt。
- 避免将标题写得过长导致与子图重叠；多子图优先配合 `fig.tight_layout()` 或 `constrained_layout=True`。

## 5. 必做质检清单

1. 图形文件成功生成且字节数合理（非空白图）。
2. 无中文乱码（口口口）或负号显示异常。
3. 图例、文字标注、色条（colorbar）互不遮挡。
4. 图上数值与 `data/processed/` 清洗结果完全一致，无混用未换算单位。
