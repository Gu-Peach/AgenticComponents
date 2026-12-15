# 研究点二 · 面向三维场景的工艺路径规划

给定已搭建的数字孪生工作站和生产订单，算法先确定**物料沿途经过哪些设备**，再确定**上游将物料送到什么位置，下游才能接着取走或加工**。交付物是设备路径和带坐标系、参考物体与求解证据的工艺点表。研究点三接收这两项结果，由 Agent 生成行为 DSL 并验证程序鲁棒性。[研究点二方法路线](docs/研究点二方法路线_基于双视角场景图的工艺路线规划与工艺点求解.md) · [研究点三任务基线](../test3/docs/研究.md)

算法主入口是 [algorithm/main.py](algorithm/main.py)。第一阶段默认解析订单目标，从场景可供性图反查候选，再编排和校验带载荷、设备和前序依赖的工步 DAG。第二阶段沿通过的路线投影求工艺点。[第一阶段入口](algorithm/src/stage1/process_experiment.py) · [18 场第一阶段图册](algorithm/results/stage1-process-steps-v10/index.html) · [逐轮问题与修复](algorithm/results/stage1-process-steps-v10/实验复盘.md)

**[按场景查阅最新两阶段结果](report/index.html)**　[第一阶段工步](algorithm/results/stage1-process-steps-v10/index.html) · [第二阶段回放与对比](algorithm/results/stage2-geometry-v3/index.html) · [工艺落点图册](algorithm/results/stage2-geometry-v3/figures/index.html)

## 算法架构

![两阶段算法架构及其与研究点三的接口](docs/figures/architecture.svg)

| 阶段 | 主要输入与计算 | 交付物 |
| --- | --- | --- |
| 准备场景观测 | 从 GLB 和实例绑定渲染同一初态的俯视、斜视图，只标当时可见的设备；将实例 ID 对应到模型节点、类型及物理端口 | 双图、场景描述和独立的订单清单。[数据集输入格式](dataset/README.md) |
| 一、编排工步 | 目标解析、几何候选检索、双视图编排、因果与资源排序、单批符号仿真。 | 主产物为 `steps.json`，`Sxx-route.json` 供下游读取。[工步编排实现](algorithm/src/stage1/process_steps.py) |
| 二、确定工艺点 | 读取已核验的工步和逐批实物记录，解析固定接口，联合求机械臂停靠、载具槽位、滑轨升降和移动底盘路径。冻结后交工作台验证。 | [第二阶段入口](algorithm/src/stage2/planner.py)、[候选搜索](algorithm/src/stage2/search.py)、[工作台执行](algorithm/src/stage2/workbench.ts)和[执行核验](algorithm/src/stage2/assessment.py)。 |

## 第二阶段工艺落点与运动校验

第二阶段按机械臂、载具与仓储、滑轨与升降、AGV 四类组织。修改方案给出变量、输入边界、源码分工及 18 场验收条件。验证方案固定 v10 的工步和设备分配，比较几何默认值、逐步贪心、等预算联合采样与能力引导联合求解。[修改方案](algorithm/docs/stage2-Redesign.md) · [验证与对比方案](algorithm/docs/stage2-Validation.md) · [实验参数清单](algorithm/experiments/stage2-validation.json)

本轮固定 18 份原始订单、147 个工步、711 条转移。18 个原布局加上 30 个单因素变化，展开 4 个方法和随机组的 10 个种子，共 624 次主实验。工作台可重新计算关节轨迹，因此独立验收到工艺参数和整单动作一级。[实验总览](algorithm/results/stage2-geometry-v3/index.html) · [落点图册](algorithm/results/stage2-geometry-v3/figures/index.html) · [执行和复算说明](algorithm/docs/stage2-Run.md)

## S01 结果与证据

当前数据集的 C1 为共同停靠带。R2 将灰件送往 C3，R1 将棕件送往 C2。两类均清空后，托盘从 C1 退出。图中使用数据集编号，工作台回执使用发布实例名。[编号对照](dataset/S01/id-map.json) · [第一阶段工步](algorithm/results/stage1-process-steps-v10/S01/deterministic/stage1/steps.json) · [第二阶段执行核验](algorithm/results/stage2-geometry-v3/S01/index.html)

![S01 工艺落点](algorithm/results/stage2-geometry-v3/figures/S01.png)

## 目录

| 路径 | 用途 |
| --- | --- |
| [dataset/](dataset/README.md) | S01–S18 各自的场景观测、订单、俯视图和斜视图 |
| [algorithm/src/stage1/](algorithm/src/stage1/) | 准备双视图、按输入类型组装请求、生成和校验设备路线、绘制设备路线图 |
| [algorithm/src/stage2/](algorithm/src/stage2/) | 点位需求、目录解析、分类几何规则、S01 共享停位求解与回放、工艺点绘图 |
| [algorithm/tests/](algorithm/tests/) | 请求输入边界、物理连接、路径结构和逐槽求点回归测试 |
| [algorithm/results/](algorithm/results/) | [第一阶段 v10](algorithm/results/stage1-process-steps-v10/index.html) 和 [第二阶段 v3](algorithm/results/stage2-geometry-v3/index.html)，各阶段按场景归档。 |
| [algorithm/docs/](algorithm/docs/) | [第一阶段工步方案](algorithm/docs/stage1-Redesign.md)、[第二阶段修改方案](algorithm/docs/stage2-Redesign.md)、[验证与对比方案](algorithm/docs/stage2-Validation.md)、[S01 早期开发方案](algorithm/docs/第二阶段算法开发方案.md) |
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

**离线核验**　以下命令复查本地两阶段归档，无需请求模型或重新回放。

```powershell
python -B -X utf8 main.py verify --out results/stage1-process-steps-v10
python -B -X utf8 main.py stage2-benchmark --phase check --out results/stage2-geometry-v3
```

### 第一阶段工步实验

在 `test/test2/algorithm` 下运行。试点为 S01、S07、S09、S12、S17、S18。省略 `--pilot` 可运行 18 场。默认选原始订单，`--variants deterministic vague` 选择两种订单。新采样用 `--out` 指定新目录，续跑会沿用已留存的模型回答。可用 `--goals-only` 单测目标解析。显式指定 `--control-from` 时，只复用模型、参数、文字、图片及消息指纹均相同的历史请求。

```powershell
python -B -X utf8 main.py stage1 --pilot --ablation E
python -B -X utf8 main.py stage1 --variants deterministic --workers 4
python -B -X utf8 main.py verify --out results/stage1-process-steps-v10
python -B -X utf8 main.py report --out results/stage1-process-steps-v10
```

| 产物 | 内容 |
| --- | --- |
| `Sxx/sag.json` | 有向接缝、位置、设备算子、工作空间证据，每个场景构建一次。目标订单使用中性工艺点名。 |
| `Sxx/订单组/stage1/intent.json`、`goals.json`、`candidates.json` | 模型提取的业务动作、证据与程序的归一记录，按周期展开的目标、转移和兼容分配。 |
| `draft-0.json`、`selection.json` | 编排原答及选择展开。每个决策覆盖一组相互兼容的工步，程序再推导因果和资源先后。 |
| `steps.json`、`validation.json`、`execution.json` | 工步 DAG、路径与工步判定、逐批物料身份、占用及交付记录。总批数未知时验证完整周期，另标整单数量待核。 |
| `Sxx-route.json`、`flow.json`、`view.png` | 通过的工步导出正式路线，可读的失败方案另存 `candidate-route.json`。物流图保留多处交接，派生主支线用于展示和旧口径对照。 |
| `result.json`、`evaluation/Sxx/` | 独立参考 IR 的工步精确率/召回率、依赖一致率、设备邻接召回和非法编号率。工步匹配按去重的操作签名一对一计算。 |

程序只向模型提供订单原文、物料与载具初态、现场清单、候选转移和适用的双图。参考工艺、任务书、`environment` 及预期线路只在推理之外使用。确定性订单标注工艺编写点的来源，目标订单把这些点换成中性编号。人员活动区未发布时，需要走动的候选单列为待几何核对。符号通过表示已解析目标得到覆盖，现场交付另需物理回放。

2026-12-12 的 v10 试点 6/6、全量 18/18 均通过工步与逐批符号校验。全量独立采样 40 轮，含 4 轮目标修复。旧版 S18 原文未提供总盘数，同版对照的整单数量通过 17/18。当前 S18 补入同场目标订单已给出的四盘二十四箱。原始设备邻接命中 110/115，计入已登记的等价支线和联动点声明设备后命中 115/115。独立参考的动作匹配与依赖差异见复盘。[全量图册](algorithm/results/stage1-process-steps-v10/index.html) · [实验复盘](algorithm/results/stage1-process-steps-v10/实验复盘.md)

消融 A 使用旧运输链。B、C 沿用历史协议，分别单次和分两次提出目标与转移，模型返回后检查契约和几何。D 使用 SAG 筛选，E 再启用校验反馈，`E-no-images` 省去编排图片。目标修复与工步修复共享两次额外调用预算。只有一个工步且路径唯一时直接采用，多工步由模型结合双图排序。每轮模型请求、首答及回执分别存档。[工步方案](algorithm/docs/stage1-Redesign.md) · [目标解析技能](algorithm/docs/skills/parse-order-goals/SKILL.md) · [编排技能](algorithm/docs/skills/compose-process-steps/SKILL.md)

### 历史第一阶段运输链实验

S01–S18 原始订单的链路已逐场复核。Codex 以冻结双图、发布的工艺脚本、任务书和设备归属为依据整理预期，再由程序对照原始首答。S01、S02 沿用已确认的用户示例，另 16 场的依据是在本轮推理完成后补录。对只能可靠确定必经接续的复杂路径，缺失该接续即可判为未通过，满足必要条件仍需完整对照才能判为通过。[可复算对照表](algorithm/experiments/transport-examples.json)

`transport_chains[].devices` 表示沿线设备的邻接次序。整条线反向列写时，逻辑邻接相同。`links` 用 `from`、`to` 和 `at` 表达“父线上的设备 — 子线”，也兼容早期 `via` 记录。以 l0 为根，直接挂接为一级支线，挂在支线上的通道为副支线。图上位置用于标注设备。实际输送方向、接口间距、抓取位姿与 IK 由第二阶段处理。

千问给出线路，评测程序将其与维护者登记的预期逐项比较。按工作台源编号，S01 的参考工艺由 R1 向 C4 放件、R2 向 C3 放件，两条支线均挂在 C2。场景登记 F1 向 C1.entry 供盘，因此 `C1—C2` 和 `F1—C1—C2` 作为等价主线参与比较。评测新实验时，程序使用该次冻结的映射表将设备及挂点换为当前编号，然后执行同一判据。[参考工艺](../../apps/public/scene/S01/process.py) · [评测对照表](algorithm/experiments/transport-examples.json)

在 `test/test2/algorithm` 下显式选择 `transport-chains` 可复现运输链基线。可用 `--scenes`、`--variants` 选择场景与订单类型。

```powershell
python -B -X utf8 main.py stage1 --method transport-chains --variants deterministic --workers 4
python -B -X utf8 main.py verify --out results/stage1-transport-chains-guided-v1
python -B -X utf8 main.py report --out results/stage1-transport-chains-guided-v1
```

运输链基线默认使用 `SKILL-guided.md`、类型编号和每种物料一个定位标记的双视图，结果写入 `results/stage1-transport-chains-guided-v1/`。`protocol.json` 记录实际系统提示词、模型及选项，`planner-source.zip` 包含对应 Markdown 原件，`inputs.zip` 固定当次观测、订单、编号映射和物料术语表。[编号与输入格式](dataset/README.md)

使用 `python -B -X utf8 main.py stage1 --skill original --variants deterministic --workers 4` 可选择同目录的 `SKILL.md`，单独归档到 `results/stage1-transport-chains-original-new-data-v1/`。

`stage1/result.json` 给出每单设备链、挂点及判定，`validation.json` 可逐项查看预期与实际，`attempt-1/response.txt` 保存模型原文。链路完全匹配即通过，冲突时列出差异。未登记预期的可读线路显示“待预期对照”。新增对照表使用工作台源实例名，按 `python main.py report --out <实验目录> --expected <对照表路径>` 离线复评。[对照表格式](algorithm/experiments/transport-examples.json)

### 历史工作区与双输入对照

历史方法以 `--method work-areas` 显式选择。重跑时使用新的输出目录，旧归档可直接离线核验。

```powershell
python -B -X utf8 main.py stage1 --method work-areas --pilot --out runs/work-area-repeat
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

重新生成双输入对照后，可用 `python main.py verify --out $pairDir` 按原协议逐文件核对输入。应在使用归档输入与对应源码的独立目录中执行，其中九份载具场景的旧字节可从 `475edf7` 的检出版本取得。当前阶段一直接从冻结快照重建实际消息。历史主图的事后选点记录只参与绘图与反馈。

已归档实验的 `planner-source.zip` 与调用开始时的源码哈希一致。运行结束后补充了跨磁盘保存图片引用、自动归档源码、单场命令行的 `--variant` 选项和向新目录导出模糊订单。归档的模型请求、原始回答及成对结果继续采用实际运行版本。

**重现历史单订单批量实验。** 在 `algorithm/.env` 配置 `VLM_MODEL`、`VLM_BASE_URL`、`VLM_API_KEY`。以下命令使用首轮单订单协议，将历史方法的结果按场景写入临时目录。当前运输链方法使用上面的 `main.py stage1`。[配置模板](algorithm/.env.example) · [首轮批量入口](algorithm/src/run_catalog.py)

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
