---
name: thesis-figures
description: 为 AgenticComponents 学位论文制作和复算图表。适用于可编辑方法图、真实车间与工艺点标注、实验统计图及三线表，含第二至第四章的配对实验复算与离线绘图。独立评审已有稿件请用 thesis-review。
---

# 科研绘图

先用一句话说明读者要比较什么，选择能回答这一问题的图表。核对[项目指南](../../../AGENTS.md)、[对应章节的证据](../thesis-collab/references/evidence.md)和本轮正文。按用户或学校模板确定版心、字号、图号和语言。只在本轮输出目录中制作，保留原始数据与旧版图稿。

## 选择图源

| 目的 | 做法 |
| --- | --- |
| 主方法或局部机制 | 由源码和实验协议提取输入、运算、约束、判定与输出。用独立文字、框和可编辑连接线绘制 SVG 或 Draw.io，保留源文件。[第三章 SVG 模板](templates/two-stage.svg)按列从上往下读，跨列箭头传递上一阶段的输出。对读 [工步编排](../../../test/test2/algorithm/src/stage1/joint_plan.py)、[联合搜索](../../../test/test2/algorithm/src/stage2/search.py) 和 [独立验收](../../../test/test2/algorithm/src/stage2/assessment.py)。缺少回放反馈时不要画成闭环。 |
| 设备布局、局部位置或轨迹 | 从[数据集](../../../test/test2/dataset/README.md)的同一场景读取 `scene.json`、`id-map.json` 与原始俯视、斜视图，或使用本次回放渲染。按相机投影或 `views[].visible[].anchor_px` 对应的可见锚点添加引线。区别规划点、实测点和受阻后未执行点。标出场景、视角、坐标系和单位。裁掉界面装饰时同步变换所有锚点。透视图不加虚假等距比例尺。 |
| 实验结果 | 用脚本读取原记录。独立分类的比例用从零开始的柱图或带刻度的点图，配对比较用线段连接同一对象，连续量关系用散点，有序变量变化用折线。箱线图需观测值或完整分位数与须线定义。指标量纲不同且需查值时用三线表。缺测与失败分别保留，禁止从截图、均值或 P95 补造样本。 |

## 常规实验数据图

[CSV 单序列模板](templates/csv_chart.py)与第三章脚本共用[字体和导出逻辑](scripts/plot_export.py)。从仓库根目录运行，`--out` 选择新目录。以下柱状图逐行使用第二章[六方法对比表](../../../test/test1/results/workbench/defect-detection.csv)的直接检出数，图注说明每种方法均检验 24 个缺陷输入。

```powershell
python -B -X utf8 .agents/skills/thesis-figures/templates/csv_chart.py --input test/test1/results/workbench/defect-detection.csv --kind bar --x method --y direct --xlabel 方法 --ylabel "直接检出缺陷数 (项)" --out thesis-runs/preview/figures/detection
```

`--kind` 可选 `bar`（唯一分类）、`scatter`（数值对）或 `line`（横轴严格递增）。显式指定 UTF-8 表头，轴标签与单位按原始量纲填写。按行原样绘制，无自动排序、去重、插值、缺测填补、百分比换算或聚合。需要分组统计时先用可复算脚本另存派生表，在证据中补记原表、分组和分母。以图型命名的 SVG、PDF、PNG 与 `manifest.json` 同目录交付。

## 第二章实验图表

```powershell
python -B -X utf8 .agents/skills/thesis-figures/scripts/chapter2_figures.py --input test/test1/results/workbench --out thesis-runs/preview/figures/chapter2
```

[第二章脚本](scripts/chapter2_figures.py)按[六方法与消融计分规则](../../../test/test1/algorithm/workbench/paper.py)复算配对矩阵，分别核对 `defect-detection.csv` 与 `ablations.csv`。同一输入的三次回放只检查一致性。引用 `diagnosis` 时分开说明每种方法的 24 项缺陷输入和实际错交工件数。引用 `ablations` 时说明 M-A1、M-A2 按输入计，M-A3 在 6 项输入上按件统计错交。

## 第三章实验图表

从仓库根目录运行。使用带 Matplotlib 的 Python（本机默认 Python 3.10 + Matplotlib 3.10 可用）。`--out` 指向**全新目录**。在 Flow 中改为本轮 `thesis-runs/<flowId>/vN/figures/stage2`。

```powershell
python -B -X utf8 .agents/skills/thesis-figures/scripts/stage2_figures.py --input test/test2/algorithm/results/stage2-geometry-v3 --out thesis-runs/preview/figures/stage2
```

[复算脚本](scripts/stage2_data.py)按 `protocol.json` 对齐 `runs.json` 的场景、配置、方法和种子，再与归档汇总交叉核对。[绘图脚本](scripts/stage2_figures.py)输出同名 SVG、PDF、300 dpi PNG 和 `manifest.json`。清单保留未按版面舍入的统计量、输入与成图哈希、字体和版本。缺文件、缺字体、校验失败或缺清单时，不得引用本次成图。定位报错后另选新目录重新生成。

- **`search-costs` 三线表。** 核对 [efficiency.py](../../../test/test2/algorithm/src/stage2/efficiency.py) 和 `tables/search-costs.csv` 的 `search` 层。表题注明含自由变量的配置数。中位数与 P95 来自所有单次求解墙钟时间，回放另计。表注说明 5、30、120 s 内首次找到几何解的比例，以运行次数为分母。逆解按初值计，扫掠按运动段与被检对象对计。
- **`first-pass` 配对点图。** 核对 [statistics_report.py](../../../test/test2/algorithm/src/stage2/statistics_report.py) 和 `comparison.json`。以 `accepted` 表示首次联合通过，需几何可行且该验证范围的执行证据达到 `E2`。实体工作台配置核验工艺参数、动作回执与整单交付，限宽配置仅核验导航。全部配置的联合通过率不能解读为整单交付率。诊断回放成功也不能替代。先在配置内平均种子，再对配置等权，或在每个父场景内平均配置后对场景等权。图注说明点重合表示两种加权结果相同，三组配置有交集，全部配置含限宽导航实验。
- 按 [assessment.py](../../../test/test2/algorithm/src/stage2/assessment.py) 的 `NAMES` 在正文或图表注首次说明 B0、B1、B2 和 Ours。切勿把第三章参考程序的结果用于证明第四章生成程序的鲁棒性。

## 第四章实验图表

```powershell
python -B -X utf8 .agents/skills/thesis-figures/scripts/chapter4_figures.py --input test/test3/results/2026-12-16 --out thesis-runs/preview/figures/chapter4
```

[第四章脚本](scripts/chapter4_figures.py)按[第二轮统计实现](../../../test/test3/algorithm/ac3/optimize/analysis.py)读取生成与修复明细，和 `summary.json` 逐项核对。

- `generation` 仅用于名义工况。模型组按 18 个可行配置各 3 次计，未纳入原 S06 阻断样本。相同回答的原分组和依赖检查后结果配对，规则组每配置只计一次。尝试数、去重源码数、配置数分列，不外推至另一版本的跨工况表现。
- `repairs` 按稿件计，表注注明单位为份。单缺陷和自然失败的对照是原 R3，双缺陷的对照是单次编辑，扩展样本使用 v1 离线对照。局部、重排、大改仅统计主方法修复成功的稿件。自然失败组已用于开发。扩展组列出同一批 145 份初稿的 v1 离线对照（2/145）和冻结主方法（55/145），查看样本后的追加改进单独报告。

## 送审清单

在 Flow 中把命令的 `--out` 换成本版 `thesis-runs/<flowId>/vN/figures/<组名>`。用标准 Markdown 引用本版图片，如 `![首稿交付](figures/chapter4/generation.svg)`。提交的 `figures` 数组按正文实际引用列出同名预览，例如 `[{"path":"figures/chapter4/generation.png","kind":"data"}]`。方法图和真实场景图分别用 `method`、`scene`。

实验图使用脚本原样导出的 SVG、PDF、PNG 和同目录的 `manifest.json`，保留全部文件。`thesis-figures/1` 清单在 `inputs` 与 `sources` 中登记输入、脚本和样式的路径与 SHA-256，`sha256` 还登记成图摘要。送审时使用仓库内的输入或本版派生表。独立绘图可使用仓库外输入，其绝对路径不适用于送审。旧清单不含路径时重新生成。

统一导出脚本把数据图标识写入 SVG、PDF 和 PNG。送审检查正文图及同名文件，发现该标识、既有数据清单或旧版 Matplotlib 数据图结构时，不接受改标为 `method` 或 `scene`。重绘或改名仍应保留正确分类和清单。第三方图、截图及移除元数据的图可能缺少可识别标记，作者与审稿人须按实际内容核定类别。输入或绘图脚本变更后，使用当前版本重新导出。

## 交稿前

- 其他实验脚本用 `matplotlib.style.context` 加载[统一样式](styles/thesis.mplstyle)。默认白底、深蓝与深灰、浅灰网格，点型和线型辅助区分。默认宽 156 mm，9 pt。中文宋体可换思源宋体或 Noto Serif CJK SC，英文数字优先 Times New Roman。避免阴影、渐变、卡片和装饰性立体柱。
- 实际打开导出的图片，按插入宽度检查缺字、重叠、裁切、坐标轴范围、单位、灰度辨识度以及图例与正文一致性。数据变动时改源或脚本后重绘，禁止手改成图数字。方法图和场景图同时提供可直接查看的预览。
- 交付相对路径、可复现命令、数据版本、筛选与分母、舍入规则、图源与成图。Flow 中写入本轮 `evidence.md`，在 `draft.md` 中以相对链接引用所选版本。由主控处理审稿和写回。
