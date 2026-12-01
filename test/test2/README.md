# 研究点二 · 面向三维场景的工艺路径规划

给定已搭建的数字孪生工作站和生产订单，算法先确定**物料沿途经过哪些设备**，再确定**上游将物料送到什么位置，下游才能接着取走或加工**。交付物是设备路径和带坐标系、参考物体与求解证据的工艺点表。研究点三接收这两项结果，由 Agent 生成行为 DSL 并验证程序鲁棒性。[研究点二方法路线](docs/研究点二方法路线_基于双视角场景图的工艺路线规划与工艺点求解.md) · [研究点三任务基线](../test3/docs/研究.md)

## 算法架构

![两阶段算法架构及其与研究点三的接口](docs/figures/architecture.svg)

| 阶段 | 主要输入与计算 | 交付物 |
| --- | --- | --- |
| 准备场景观测 | 从 GLB 和实例绑定渲染同一初态的俯视、斜视图，只标当时可见的设备；将实例 ID 对应到模型节点、类型及物理端口 | 双图、场景描述和独立的订单清单。[数据集输入格式](dataset/README.md) |
| 一、选沿途设备 | 视觉语言模型结合双图、订单、能力和连接，从交付端反推载荷的设备序列。检查设备身份、分支和依赖。供料口、收料口和 C1/C2 的接缝提供拓扑依据 | 设备路径 `routes[]`。已有点的适用性、新点搜索和动作选择留给后续阶段。[第一阶段实现](algorithm/src/stage1.py) |
| 二、确定工艺点 | LLM 逐段推导通过、停靠和交接需求。Python 解析已有点，对共享停位采用 EMOS 式正运动学采样、逐槽逆运动学（IK）和整盘回放 | 具名点、求解点、派生点及其来源；可交给 DSL 生成模块的引擎目标。[第二阶段实现](algorithm/src/stage2.py) |

## S01 实验结果

订单要求处理三盘，每盘 6 件灰色 A 件和 6 件棕色 B 件。每盘只在分拣区停一次，A 件交付到 `C4.exit`，B 件交付到 `C3.exit`，清空的托盘从 `C2.exit` 退出。选臂权交给规划器。[订单原文](dataset/S01/tasks.json)

**第一阶段得到四段路径。** 满盘经过 F1、C1、C2；R1 接灰件并送 C4，R2 接棕件并送 C3；两条分支清空托盘后，空盘从 C2 退出。三盘复用这一结构。[模型输出 JSON](algorithm/results/S01-stage1/S01-route.json)

![S01 第一阶段设备路线，满盘共享来料，两类件分流，清空后托盘退出](algorithm/results/S01-stage1/device-route.svg)

**第二阶段求得一个两臂共用的停位。** 隐藏参考停位后，沿 C2 输送方向从入口前进 **1.000004 m**，托盘原点的世界坐标约为 **(−0.331930, 0.199889, −1.196711) m**。图中蓝色 01–07 是主要具名点，红色 09 是本次求得的共同停位。[主路径原图](algorithm/results/S01-stage2/views/main-route-top.png)

![S01 主要工艺点和物料流向](algorithm/results/S01-stage2/views/main-route-top.png)

| 核查项目 | 本次结果 |
| --- | --- |
| 可达性搜索 | 每台机械臂采样 15,625 组关节角。22 个沿线候选均通过全盘 12 槽的位置 IK 检查。[搜索记录](algorithm/results/S01-stage2/search.json) |
| 点位结果 | 95 条工艺点记录，覆盖入口、接缝、停靠、逐槽抓取、抬升、放置和退出。[完整点表](algorithm/results/S01-stage2/result.json) · [场景目标](algorithm/results/S01-stage2/scene-target.json) |
| 回放证据 | 名义停位及沿线 −25 mm、+25 mm 两个离散偏移均完成三盘、36 件交付及三个空盘退出。回放使用临时场景副本、参考 DSL 和虚拟夹具，完整连杆避碰尚未覆盖。[名义回放](algorithm/results/S01-stage2/replays.json) · [偏移回放](algorithm/results/S01-stage2/offset-replays.json) |

全部 25 张图及可查看点位层级的模型见[截图索引](algorithm/results/S01-stage2/截图索引.md)与[带标记的 GLB](algorithm/results/S01-stage2/S01-points.glb)。这些结果验证 S01 规划点在当前仿真配置下可用。研究点三将另外对 **Agent 实际生成的 DSL** 固定版本并做扰动实验。

## 目录

| 路径 | 用途 |
| --- | --- |
| [dataset/](dataset/README.md) | 按场景组织的算法输入，已提供 S01 |
| [algorithm/src/](algorithm/src/) | 观测生成、两个阶段的命令入口、可达性、回放和绘图源码 |
| [algorithm/tests/](algorithm/tests/) | 请求输入边界、物理连接、路径结构和逐槽求点回归测试 |
| [algorithm/results/](algorithm/results/) | S01 两阶段实验结果和证据；[history](algorithm/results/history/) 保存早期按行为展开的输出 |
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

**复现保存的实验（离线）。** 下列第一条检查双图请求，第二条使用已保存的设备路线和真实千问点位需求，重新求点、回放并出图。默认输出到 `algorithm/results/S01-<时间戳>/`，终端会打印实际路径。

```powershell
python -B -X utf8 src/stage1.py --task S01-sort-001
python -B -X utf8 src/stage2.py --intent results/S01-stage2/intent.json
```

**用千问重新规划（在线）。** 在 `algorithm/.env` 配置 `VLM_MODEL`、`VLM_BASE_URL`、`VLM_API_KEY`，文件格式见[模板](algorithm/.env.example)。使用新的运行目录，使本轮的路线与点位一一对应。

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# 在 .env 填好本地配置后继续
$runDir = Join-Path results ("S01-live-" + (Get-Date -Format yyyyMMdd-HHmmss))
New-Item -ItemType Directory -Path $runDir | Out-Null
$routeFile = Join-Path $runDir "route.json"
python -B -X utf8 src/stage1.py --send --task S01-sort-001 --plan-out $routeFile
if ($LASTEXITCODE -eq 0) {
    python -B -X utf8 src/stage2.py --send --route $routeFile --out (Join-Path $runDir "points")
}
```

已有的 S01 图片可直接使用。要从模型重建数据，运行 `python -B -X utf8 src/prepare_scene.py`。在同一目录运行 `python -B -X utf8 -m unittest discover -s tests -v` 可执行回归测试。
