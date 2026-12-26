# 工艺控制树可视化

直接打开 [18 个场景的离线浏览页](output/index.html)。所有图均自上而下排列，画布为白色，动作框统一填充黄色（`#FFCC00`），边框、文字和连线为黑色。浏览页可脱离仓库单独打开，生成过程需要本项目的场景发布包。

- [S01 双臂分拣](output/svg/S01.svg)可查看外层逐盘处理和两条并行支路内的循环。
- [S08 分度焊接](output/svg/S08.svg)可查看五步顺序工艺及右侧的 ×4。
- [S14 双机加工](output/svg/S14.svg)包括单动作循环和两条机床支路。
- [S16 码垛与交付](output/svg/S16.svg)有 322 个静态调用。建议在浏览页按工步定位或使用分页打印。

[纵向 PDF 合订本](output/工艺控制树.pdf)共 50 页，含 18 个场景书签。完整矢量图保存在 [output/svg](output/svg/)，各场景的层数和节点数见 [summary.csv](output/summary.csv)。

## 从领域语言到信号逻辑

[论文图 2-8（a）横版](output/图2-8a-S01工艺程序、控制树与信号逻辑的映射-横版.svg)放在第 2.2.2 节开头，以 S01 为例说明领域模型的建立与映射。由左至右依次是场景与工艺源程序、完整控制树、设备信号与契约条件。三处标黄的行号 12 将 [process.py 中的调用](../dataset/scenes/S01/process.py#L12) `C4_transport`、节点 `C4.transport_to_exit` 及其命令与反馈端口关联起来。中栏按原有方向从上到下读。代码节选省略了部分参数及 B 类支路的内部工步。

[横版排版脚本](s01-landscape.mjs)直接内嵌[图 2-14（b）](../results/figures/图2-14b-工艺场景集合.svg)中的 S01 场景图，并按研究点一的设备实例编号标注两条分拣支路和主线。前景机械臂 R1 对应输送带 C4，后方机械臂 R2 对应 C3。原[纵版](output/图2-8a-S01工艺程序、控制树与信号逻辑的映射.svg)保留。以下命令同时生成或核对两个版本。

底层采用梯形图符号表示[输送带契约](../dataset/scenes/S01/contracts/conveyor.json)中的逻辑组合。串联触点表示合取，斜线触点表示对已知信号取反，比较块使用实际位置误差和配置容差。接单与成功按请求记录匹配，支承和停稳来自物理观测。线圈表示逻辑判据，不能直接作为实体 PLC 的接线或部署程序。

[制图脚本](s01-mapping.mjs)复用编译后的控制树和布局，核对 [ST 条件映射](../results/openplc/programs/S01-O/binding-map.json)和 [N 端](../results/openplc/trace_events_N.jsonl)、[P 端](../results/openplc/trace_events_P.jsonl)的第一轮记录。首件 `M01_01` 的登记号为 1，输送请求 6 和放行请求 8 分别在第 3185 和 3189 步完成。若该案例的工艺或条件发生变化，脚本会要求重新核对图示。

```powershell
node s01-mapping.mjs
node s01-mapping.mjs --check
```

## 从工艺控制树到 OpenPLC 结构化文本

[图 2-14  S08 跨平台映射](output/图2-14-S08工艺领域语言经控制树到OpenPLC结构化文本的映射.svg)用于论文第 2.3.2 节。左栏节选[工艺程序](../dataset/scenes/S08/process.py#L8)，中栏由编译后的控制树绘制，右栏列出 [OpenPLC 程序](../results/openplc/programs/S08-O/program.st#L187)中的首件节点数组和[推进逻辑](../results/openplc/programs/S08-O/program.st#L658)。行号指向调用首行，省略号表示未显示的参数。

[制图脚本](s08-openplc.mjs)核对已发布的场景包、[节点映射](../results/openplc/programs/S08-O/node-map.json)及[符号表与命令](../results/openplc/programs/S08-O/ports.json)。工艺树有 1 个循环、1 个顺序节点和 5 个调用。ST 展开四次迭代，含 1 个循环实例、4 个顺序实例和 20 个调用实例。首件 M01 的 5 个调用位于索引 3 至 7。源码第 13、17 行对应 `angleDeg[4] = 180` 和 `angleDeg[6] = 0`。表中 −1 表示无角度参数，`nextChild` 为 0 表示没有后继兄弟节点。

```powershell
node s08-openplc.mjs
node s08-openplc.mjs --check
```

## 读图

| 图形 | 编译结构 | 含义 |
| --- | --- | --- |
| 矩形内的 `R1.pick_and_place` | `invoke` | 一个设备实例的一次静态行为调用。相同名称的不同工步各占一框 |
| 向下箭头 | `seq` | 前一项完成后再进入下一项 |
| 横线分叉与汇合 | `par(join='all')` | 各支路并行推进，全部完成后才能继续。支路左右位置遵循源码次序 |
| 右侧弧线与 `×n` | `repeat` | 首尾之间的整个子树共执行 n 次。弧线标明重复范围，不能沿弧线跳过中间工步 |

例如 S01 每盘有 6 个 A 类工件和 6 个 B 类工件。两条分拣支路各标 ×6，外层托盘循环标 ×3。图上有 12 个行为框。正常完成这份订单对应 3 × (2 + 5 × 12) = 186 次设备请求。图中保留原程序的循环体，不将请求轨迹逐条展开。图形位置不编码实际执行时刻或持续时间。

每个行为框仅显示 `设备实例.行为`。点击方框可以查看工步 ID、源代码位置、参数、载荷与完整控制路径。以 S08 为例，两处 `T1.rotate_to_station` 的设备和行为相同，工步 ID 和目标角分别为 `index_to_robot`（180°）与 `index_to_operator`（0°）。点击弧线或次数可以查看集合、筛选条件和绑定变量。

## 浏览与导出

- 按场景名称或编号筛选。右上方按设备、行为或工步 ID 查找，Enter 和 Shift + Enter 依次定位，Esc 退出。
- “定位动作”按源程序行号排列。选择动作后，在控制路径中选择父级，点击“只看这棵子树”即可单独查看该段工艺。
- 拖拽留白区域可平移，滚轮可上下查看长图。Ctrl + 滚轮、加减键用于缩放，F 显示全图。
- “导出”支持完整 SVG、当前子树 SVG 和原始工艺 IR 的 JSON。打印时可选择当前图或全部场景。分页只发生在动作框之间，跨页弧线重复显示的倍数属于同一次循环。

## 重新生成

在本目录下执行以下命令。构建仅使用 Node.js 内置模块，已在 Node.js 22 上验证。

```powershell
node build.mjs
node build.mjs --check
node build.mjs --scene S08 --out .work/S08
```

默认对照 [研究点一输入清单](../dataset/scenes/manifest.json) 中的 18 份原始程序和发布包摘要。`--check` 只读比较当前输出与重新计算的内容。单独使用 `--scene S08` 默认写到 `output/S08/`，不覆盖全量入口。

查看已经重新编译、与实验存档不同的场景时，可以指定另一套场景根目录。每个场景目录都应包含 `process.py` 及对应的 `.generated/scene.bundle.json`。若源文件已变化但工作台还没有重新编译，脚本会报告不一致，避免显示过时的树。

```powershell
node build.mjs --root ../../../apps/public/scene --scene S01 --out .work/current
```

## 可选的纵向 PDF

使用浏览页的“导出 → 打印全部场景”即可在浏览器中另存为 PDF。要用脚本重新生成带书签的 [工艺控制树.pdf](output/工艺控制树.pdf)，先运行上面的全量构建，再执行以下命令。此步骤使用工作台 `apps` 已有的 Playwright 和本机 Chrome。安装在其他位置的 Chromium 可通过 `CHROME_PATH` 指定。

```powershell
node export-pdf.mjs
```

长图沿空行分页。相同页数下，脚本优先避免切断并行或循环范围，并考虑页面之间的行数差异。打印不会改变框图中的动作次序。

## 从程序到图

1. 工作台的 [SceneParser.compile](../../../apps/scripts/build-scene-catalog.py) 解析声明式源程序，生成 `ac-coordination-ir/0.4`。本工具直接读取 [S01 发布包](../../../apps/public/scene/S01/.generated/scene.bundle.json) 等文件中的 `process.body`，不执行 `process.py`。原工作台也有[运行时缩进大纲](../../../apps/src/features/runtime/SceneProcessOutline.tsx)。
2. [build.mjs](build.mjs) 核对源文件和编译清单。[model.mjs](model.mjs) 只遍历控制结构，按工步 ID 保留每次静态调用。循环次数来自已展开的订单数据，集合循环先应用 `select`，再逐层绑定。`limit` 只表示上限。不能确定基数时保留集合表达式。
3. [diagram.mjs](diagram.mjs) 从叶节点向上计算子树所需行数和左右宽度。顺序组合累加行数，并行组合取最长支路的行数并为各支路分配横向空间，循环在子树右侧预留弧线和次数的位置。第二遍确定节点坐标，依入口、出口连接各子树。布局保留嵌套层级，三类控制结构本身均不绘制矩形。
4. [viewer.js](viewer.js) 管理查找、缩放、查看子树和导出。静态 SVG 与交互页使用同一套布局算法。当前 18 份程序的 810 个 IR 节点包括 659 个行为调用、83 个顺序节点、34 个并行节点和 34 个循环节点。

## 复核

```powershell
python -B -X utf8 verify.py
node --test layout.test.mjs
```

[verify.py](verify.py) 用仓库现有编译器重新解析 18 份工艺源程序，在内存中核对发布包、浏览页内嵌数据、SVG 标签和[封存的节点统计](../results/workbench/e1-inventory.json)。[布局测试](layout.test.mjs) 检查分叉与汇合、同名工步、单动作与嵌套循环、弧线穿框和分页完整性。以上操作均不修改源程序、场景模型或实验记录。
