# 研究点二 · 面向三维场景的工艺路径规划

给定已搭建的数字孪生工作站和生产订单，算法先确定**物料沿途经过哪些设备**，再确定**上游将物料送到什么位置，下游才能接着取走或加工**。交付物是设备路径和带坐标系、参考物体与求解证据的工艺点表。研究点三接收这两项结果，由 Agent 生成行为 DSL 并验证程序鲁棒性。[研究点二方法路线](docs/研究点二方法路线_基于双视角场景图的工艺路线规划与工艺点求解.md) · [研究点三任务基线](../test3/docs/研究.md)

算法主入口是 [algorithm/main.py](algorithm/main.py)。当前第一阶段从原文与双视图开始，推断工作区、运输链、交接和逐段依赖。可沿[请求投影](algorithm/src/stage1/planner.py)、[校验](algorithm/src/stage1/validation.py)、[实验调度](algorithm/src/stage1/experiment.py)追踪模型原文如何生成计划与结果图。[新版第一阶段结果索引](algorithm/results/stage1-work-areas-v3/README.md) · [逐单覆盖](algorithm/results/stage1-work-areas-v3/订单覆盖.md)

**[新实验 · 18 场景 × 两种订单的结果与失败反馈](algorithm/results-input-comparison/README.md)**。每个场景的 `deterministic/` 保留原始订单，`vague/` 仅给生产目标。两组各有 15 份结构有效的设备路线，最终分别生成 10 份和 11 份点表。每组均可追溯到实际请求和模型原文。[配对主路线图册](algorithm/results-input-comparison/结果视图.md) · [分类几何规则](algorithm/src/stage2/rules/README.md)

上一轮每个场景使用一份订单，共生成 174 段路线、667 条工艺点记录。S01 将求出的停位用于回放，S02–S18 另行运行工作台参考程序作为对照。[上一轮 18 场实验](algorithm/results/README.md)

**[查看 S01–S18 的主路线图、设备路线图和工艺点双视图](algorithm/results/结果视图.md)**。每个场景的 `stage2/views/main-route-top.png` 用箭头标出关键工位间的物料流向。`stage1/device-route.svg` 展示各段设备顺序，`stage2/截图索引.md` 可查工艺点及图上编号。

## 算法架构

![两阶段算法架构及其与研究点三的接口](docs/figures/architecture.svg)

| 阶段 | 主要输入与计算 | 交付物 |
| --- | --- | --- |
| 准备场景观测 | 从 GLB 和实例绑定渲染同一初态的俯视、斜视图，只标当时可见的设备；将实例 ID 对应到模型节点、类型及物理端口 | 双图、场景描述和独立的订单清单。[数据集输入格式](dataset/README.md) |
| 一、选沿途设备 | 视觉语言模型结合双图、订单、能力和连接，从交付端反推载荷的设备序列。检查设备身份、分支和依赖。供料口、收料口和 C1/C2 的接缝提供拓扑依据 | 设备路径 `routes[]`。已有点的适用性、新点搜索和动作选择留给后续阶段。[第一阶段实现](algorithm/src/stage1/planner.py) |
| 二、确定工艺点 | LLM 按路线段提出工艺点需求。Python 解析具名点和局部接口，按支承位姿变换槽位，计算交接抓取位置、分度位置、仓储轴目标或切割角点。S01 另做逐槽 IK 搜索及整盘回放 | 带坐标系和来源的点表、逐段引用和待求约束。[跨场景求点](algorithm/src/stage2/catalog_points.py) · [S01 共享停位求解](algorithm/src/stage2/sorting.py) |

## S01 实验结果

订单要求处理三盘，每盘 6 件灰色 A 件和 6 件棕色 B 件。每盘只在分拣区停一次，A 件交付到 `C4.exit`，B 件交付到 `C3.exit`，清空的托盘从 `C2.exit` 退出。选臂权交给规划器。[订单原文](dataset/S01/tasks.json)

**第一阶段得到四段路径。** 满盘经过 F1、C1、C2；R1 接灰件并送 C4，R2 接棕件并送 C3；两条分支清空托盘后，空盘从 C2 退出。三盘复用这一结构。[模型输出 JSON](algorithm/results/S01/stage1/S01-route.json)

![S01 第一阶段设备路线，满盘共享来料，两类件分流，清空后托盘退出](algorithm/results/S01/stage1/device-route.svg)

**第二阶段求得一个两臂共用的停位。** 隐藏参考停位后，沿 C2 输送方向从入口前进 **1.000004 m**，托盘原点的世界坐标约为 **(−0.331930, 0.199889, −1.196711) m**。图中蓝色 01–07 是主要具名点，红色 09 是本次求得的共同停位。[主路径原图](algorithm/results/S01/stage2/views/main-route-top.png)

![S01 主要工艺点和物料流向](algorithm/results/S01/stage2/views/main-route-top.png)

| 核查项目 | 本次结果 |
| --- | --- |
| 可达性搜索 | 每台机械臂采样 15,625 组关节角。22 个沿线候选均通过全盘 12 槽的位置 IK 检查。[搜索记录](algorithm/results/S01/stage2/search.json) |
| 点位结果 | 95 条工艺点记录，覆盖入口、接缝、停靠、逐槽抓取、抬升、放置和退出。[完整点表](algorithm/results/S01/stage2/result.json) · [场景目标](algorithm/results/S01/stage2/scene-target.json) |
| 回放证据 | 名义停位及沿线 −25 mm、+25 mm 两个离散偏移均完成三盘、36 件交付及三个空盘退出。回放使用临时场景副本、参考 DSL 和虚拟夹具，完整连杆避碰尚未覆盖。[名义回放](algorithm/results/S01/stage2/replays.json) · [偏移回放](algorithm/results/S01/stage2/offset-replays.json) |

全部 25 张图及可查看点位层级的模型见[截图索引](algorithm/results/S01/stage2/截图索引.md)与[带标记的 GLB](algorithm/results/S01/stage2/S01-points.glb)。这些结果验证 S01 规划点在当前仿真配置下可用。研究点三将另外对 **Agent 实际生成的 DSL** 固定版本并做扰动实验。

## 目录

| 路径 | 用途 |
| --- | --- |
| [dataset/](dataset/README.md) | S01–S18 各自的场景观测、订单、俯视图和斜视图 |
| [algorithm/src/stage1/](algorithm/src/stage1/) | 准备双视图、按输入类型组装请求、生成和校验设备路线、绘制设备路线图 |
| [algorithm/src/stage2/](algorithm/src/stage2/) | 点位需求、目录解析、分类几何规则、S01 共享停位求解与回放、工艺点绘图 |
| [algorithm/tests/](algorithm/tests/) | 请求输入边界、物理连接、路径结构和逐槽求点回归测试 |
| [algorithm/results/](algorithm/results/README.md) | 每个场景单独一个目录，`stage1/` 保存设备路线，`stage2/` 保存点位需求、求解结果和回放记录。[S01 历史输出](algorithm/results/S01/history/) |
| [algorithm/docs/](algorithm/docs/) | [第一阶段开发文档](algorithm/docs/第一阶段算法开发文档.md)与[第二阶段开发方案](algorithm/docs/第二阶段算法开发方案.md) |
| [docs/](docs/) · [papers/](papers/) | 任务基线、两阶段方法路线、文献与实验对照 |

## 启动算法

以下 PowerShell 命令从仓库根目录开始。复用已有的 Python 3.11 虚拟环境即可。第二阶段整场回放使用工作台本地安装的 Node.js 依赖。

```powershell
cd test/test2/algorithm
if (-not (Test-Path .venv/Scripts/python.exe)) { uv venv --python 3.11 .venv }
.\.venv\Scripts\Activate.ps1
uv pip install -r requirements.txt
# 首次使用，且 apps/node_modules 尚未安装时执行
npm --prefix ../../../apps ci
```

**离线核验。** 第一条逐场核对图片、订单、路线与回放来源哈希，复算 S02–S18 点表，并核对 S01 的已选停位与回放回执。第二条从 S01 保存的模型需求重新搜索、回放并出图，结果写入新的时间戳目录。

```powershell
python -B -X utf8 src/verify_catalog.py
python -B -X utf8 src/stage2.py --intent results/S01/stage2/intent.json
```

### 双输入对照实验

在 `test/test2/algorithm` 下执行。主入口支持 `stage1`、`stage2` 和 `both`，默认覆盖 S01–S18 的两种订单。用 `--scenes`、`--variants` 可缩小运行范围。例如分两次运行 S12 的模糊订单：

```powershell
python main.py stage1 --scenes S12 --variants vague --out runs/s12-vague
python main.py stage2 --scenes S12 --variants vague --out runs/s12-vague
```

两次使用同一 `--out`。Stage 2 读取该目录中通过校验的路线文件。默认工作区实验目录为 `algorithm/results/stage1-work-areas-v3/`。以下命令依次运行三场配对试点、全量 18 场的两种订单并生成结果索引。已经取得的首答会复用，额外订单和路线基线仅在试点调用。需要重做独立实验时，各条命令传入相同的新 `--out`。

```powershell
python -B -X utf8 main.py stage1 --pilot
python -B -X utf8 main.py stage1
python -B -X utf8 src/work_area_report.py --handoff --report
python -B -X utf8 main.py verify --out results/stage1-work-areas-v3
```

在线推理使用项目的 `.env`。各组的 `stage1/view.png` 为双栏结果图，`validation.json` 记录结构与证据诊断，`attempt-*/` 保留模型正文和服务回执。正式组的目录为 `Sxx/deterministic/` 与 `Sxx/vague/`，试点基线位于 `baseline/`。以下是历史双阶段协议的运行方式。

```powershell
$pairDir = Join-Path $PWD ("paired-" + (Get-Date -Format yyyyMMdd-HHmmss))
python -B -X utf8 main.py both --historical --out $pairDir
Push-Location ../../../apps
try {
    foreach ($i in 1..18) {
        $sid = 'S{0:D2}' -f $i
        node node_modules/vite-node/vite-node.mjs --config vitest.config.ts ../test/test2/algorithm/src/reference_replay.ts $sid (Join-Path $pairDir "$sid/reference")
        if ($LASTEXITCODE -ne 0) { throw "参考回放出错 $sid" }
    }
} finally { Pop-Location }
python -B -X utf8 src/paired_views.py --out $pairDir
python -B -X utf8 src/paired_report.py --out $pairDir
```

旧双阶段归档的 `python main.py verify` 按原协议逐文件核对输入。应在使用归档输入与对应源码的独立目录中执行，其中九份载具场景的旧字节可从 `475edf7` 的检出版本取得。当前阶段一归档使用上面的显式 `--out`，直接从冻结快照重建实际消息。历史主图的事后选点记录只参与绘图与反馈。

已归档实验的 `planner-source.zip` 与调用开始时的源码哈希一致。运行结束后补充了跨磁盘保存图片引用、自动归档源码、单场命令行的 `--variant` 选项和向新目录导出模糊订单。归档的模型请求、原始回答及成对结果继续采用实际运行版本。

**重现历史单订单批量实验。** 在 `algorithm/.env` 配置 `VLM_MODEL`、`VLM_BASE_URL`、`VLM_API_KEY`。以下命令使用首轮单订单协议，将历史方法的结果按场景写入临时目录。当前工作区方法使用上面的 `main.py stage1`。[配置模板](algorithm/.env.example) · [首轮批量入口](algorithm/src/run_catalog.py)

```powershell
$scenes = 1..18 | ForEach-Object { 'S{0:D2}' -f $_ }
$runDir = Join-Path $env:TEMP ("test2-" + (Get-Date -Format yyyyMMdd-HHmmss))
python -B -X utf8 src/run_catalog.py stage1 $scenes --out $runDir
if ($LASTEXITCODE -eq 0) {
    python -B -X utf8 src/run_catalog.py stage2 $scenes --out $runDir
}
```

批量规划结束后，打开新结果目录下的 `结果视图.md` 即可看图。已有结果可用 `python -B -X utf8 src/result_views.py` 离线重绘 S02–S18 并更新图册，指定单场可加场景 ID，例如 `S03`。这些场景的 `stage2/main-route.json` 记录主图展示的物料分支、来源路线段和主要点 ID。路线与点表的哈希均匹配时可复用这份选点，新结果则按本轮绑定自动取点。红色点号标出关键工位，箭头概括物料在工位间的流向。S01 的主路线与各阶段状态图由其专用求解器在回放时生成。

**重新运行参考程序对照。** S01 的物理回放包含在共享停位求解中。对 S02–S18，以下命令单独运行工作台发布的参考 DSL，保存独立任务书的验收终态。之后可对新一轮产物运行 `python -B -X utf8 src/verify_catalog.py --results $runDir`。

```powershell
Push-Location ../../../apps
try {
    foreach ($scene in $scenes | Where-Object { $_ -ne 'S01' }) {
        node node_modules/vite-node/vite-node.mjs --config vitest.config.ts ../test/test2/algorithm/src/reference_replay.ts $scene (Join-Path $runDir "$scene/stage2")
        if ($LASTEXITCODE -ne 0) { throw "参考程序运行出错 $scene" }
    }
} finally {
    Pop-Location
}
```

数据集附有本轮使用的双图。在 `test/test2/algorithm` 下可运行 `python -B -X utf8 src/prepare_scene.py --scene S06` 从 GLB 重建该场景的观测。回归测试命令为 `python -B -X utf8 -m unittest discover -s tests -v`。
