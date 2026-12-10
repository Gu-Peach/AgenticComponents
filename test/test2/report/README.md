# S01–S18 实验结果图

[打开工艺路径与运输链图册](../algorithm/results/stage1-transport-chains-v1/index.html)。18 份原始订单分别展示主线、支线与副支线、绑定设备、需求和计划判定。

[逐场链路复核总表](../algorithm/results/stage1-transport-chains-v1/逐场链路复核.md)列出每场判定、首答中的具体差异，以及发布工艺或场景说明中的对应行。

[打开历史第一阶段工作区图册](../algorithm/results/stage1-work-areas-v3/index.html)。每个场景并排展示原始订单与目标订单，可打开完整规划、模型首答和校验反馈。[该版实验解读](../algorithm/results/stage1-work-areas-v3/实验解读.md)

[打开双输入对照图册](index.html)，可切换场景、阶段和视角，点击图片打开原图。

[阶段一处理流程图与文件链路](stage1-pipeline.md)

每个场景按 `deterministic`（确定性输入）和 `vague`（模糊输入）分目录，再分 `stage1`、`stage2`。第一阶段设备路线同时提供 PNG 和原始 SVG。第二阶段有最终点表的组提供主路线、工艺点俯视和斜视图。S01 模糊组的中间图单独放在 `stage2/ik-candidate/`。其余阶段失败或阻塞的组附状态说明。

| 场景 | 确定性 · Stage 1 | 确定性 · Stage 2 | 模糊 · Stage 1 | 模糊 · Stage 2 |
| --- | --- | --- | --- | --- |
| S01：三盘各十二件双臂分类拆垛 | [4 段候选路线](S01/deterministic/stage1/device-route.png) | [未产出最终点表](S01/deterministic/stage2/状态说明.md) | [4 段候选路线](S01/vague/stage1/device-route.png) | [IK 候选图](S01/vague/stage2/ik-candidate/main-route-top.png) |
| S02：六托盘三工位分层装载 | [7 段候选路线](S02/deterministic/stage1/device-route.png) | [50 条工艺点记录](S02/deterministic/stage2/main-route-top.png) | [7 段候选路线](S02/vague/stage1/device-route.png) | [131 条工艺点记录](S02/vague/stage2/main-route-top.png) |
| S03：双臂瓶体交接与倒置输送 | [3 段候选路线](S03/deterministic/stage1/device-route.png) | [11 条工艺点记录](S03/deterministic/stage2/main-route-top.png) | [3 段候选路线](S03/vague/stage1/device-route.png) | [9 条工艺点记录](S03/vague/stage2/main-route-top.png) |
| S04：三工位分层拆垛 | [4 段候选路线](S04/deterministic/stage1/device-route.png) | [57 条工艺点记录](S04/deterministic/stage2/main-route-top.png) | [8 段候选路线](S04/vague/stage1/device-route.png) | [57 条工艺点记录](S04/vague/stage2/main-route-top.png) |
| S05：托盘九件逐件加工回位 | [失败状态图](S05/deterministic/stage1/no-route.png) | [上游失败，未调用](S05/deterministic/stage2/状态说明.md) | [失败状态图](S05/vague/stage1/no-route.png) | [上游失败，未调用](S05/vague/stage2/状态说明.md) |
| S06：四件分层入库后按订单出库 | [失败状态图](S06/deterministic/stage1/no-route.png) | [上游失败，未调用](S06/deterministic/stage2/状态说明.md) | [8 段候选路线](S06/vague/stage1/device-route.png) | [13 条工艺点记录](S06/vague/stage2/main-route-top.png) |
| S07：双输送线单托盘九件装载 | [11 段候选路线](S07/deterministic/stage1/device-route.png) | [21 条工艺点记录](S07/deterministic/stage2/main-route-top.png) | [3 段候选路线](S07/vague/stage1/device-route.png) | [20 条工艺点记录](S07/vague/stage2/main-route-top.png) |
| S08：人工搬运与转台分度焊接 | [5 段候选路线](S08/deterministic/stage1/device-route.png) | [10 条工艺点记录](S08/deterministic/stage2/main-route-top.png) | [3 段候选路线](S08/vague/stage1/device-route.png) | [11 条工艺点记录](S08/vague/stage2/main-route-top.png) |
| S09：人机协作轮毂装配与加固 | [失败状态图](S09/deterministic/stage1/no-route.png) | [上游失败，未调用](S09/deterministic/stage2/状态说明.md) | [6 段候选路线](S09/vague/stage1/device-route.png) | [27 条工艺点记录](S09/vague/stage2/main-route-top.png) |
| S10：料箱活塞逐件抓取与输送 | [1 段候选路线](S10/deterministic/stage1/device-route.png) | [未产出最终点表](S10/deterministic/stage2/状态说明.md) | [1 段候选路线](S10/vague/stage1/device-route.png) | [19 条工艺点记录](S10/vague/stage2/main-route-top.png) |
| S11：四工位转台车门装配与加工 | [5 段候选路线](S11/deterministic/stage1/device-route.png) | [103 条工艺点记录](S11/deterministic/stage2/main-route-top.png) | [4 段候选路线](S11/vague/stage1/device-route.png) | [23 条工艺点记录](S11/vague/stage2/main-route-top.png) |
| S12：四路供料与五工位转台轮毂装配 | [10 段候选路线](S12/deterministic/stage1/device-route.png) | [30 条工艺点记录](S12/deterministic/stage2/main-route-top.png) | [失败状态图](S12/vague/stage1/no-route.png) | [上游失败，未调用](S12/vague/stage2/状态说明.md) |
| S13：四件成排横推的托盘装载线 | [5 段候选路线](S13/deterministic/stage1/device-route.png) | [未产出最终点表](S13/deterministic/stage2/状态说明.md) | [8 段候选路线](S13/vague/stage1/device-route.png) | [未产出最终点表](S13/vague/stage2/状态说明.md) |
| S14：双车床交替上下料 | [12 段候选路线](S14/deterministic/stage1/device-route.png) | [13 条工艺点记录](S14/deterministic/stage2/main-route-top.png) | [8 段候选路线](S14/vague/stage1/device-route.png) | [未产出最终点表](S14/vague/stage2/状态说明.md) |
| S15：车顶架装配与双臂点焊 | [5 段候选路线](S15/deterministic/stage1/device-route.png) | [18 条工艺点记录](S15/deterministic/stage2/main-route-top.png) | [6 段候选路线](S15/vague/stage1/device-route.png) | [18 条工艺点记录](S15/vague/stage2/main-route-top.png) |
| S16：双侧三层码垛、缠膜与叉车交付 | [64 段候选路线](S16/deterministic/stage1/device-route.png) | [未产出最终点表](S16/deterministic/stage2/状态说明.md) | [失败状态图](S16/vague/stage1/no-route.png) | [上游失败，未调用](S16/vague/stage2/状态说明.md) |
| S17：板料切割、三箱分拣与 AGV 集运 | [12 段候选路线](S17/deterministic/stage1/device-route.png) | [37 条工艺点记录](S17/deterministic/stage2/main-route-top.png) | [8 段候选路线](S17/vague/stage1/device-route.png) | [35 条工艺点记录](S17/vague/stage2/main-route-top.png) |
| S18：双线交替码垛与满盘末端停靠 | [32 段候选路线](S18/deterministic/stage1/device-route.png) | [未产出最终点表](S18/deterministic/stage2/状态说明.md) | [24 段候选路线](S18/vague/stage1/device-route.png) | [未产出最终点表](S18/vague/stage2/状态说明.md) |

数据来自本项目的 `test/test2/algorithm/results-input-comparison/`。图册中的路线和点位为规划结果，回放状态以原实验记录为准。
