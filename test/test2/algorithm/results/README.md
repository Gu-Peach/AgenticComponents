# S01–S18 两阶段规划实验

**[打开 18 个场景的主路线图和结果视图](结果视图.md)**。点击预览可查看布局上的主工艺路径、主要点号和物料流向。每个场景还附有第一阶段设备路线图、全部工艺点的俯视图和斜视图。主路线连线表示工位间的候选流向，重复批次采用代表件展示。

2026-12-07，18 份订单，36 张初态图。两阶段均使用项目配置的千问 `qwen3.8-flash`。第一阶段得到 **174 段设备路线**，第二阶段得到 **667 条工艺点记录**，其中 477 条采用世界系（含法兰位姿），190 条采用随物料、托盘或接口运动的局部系。每个场景内按点 ID 去重，相同用途跨场景分别计数。路线段数受批次展开方式影响，例如 S11 按十套车门展开为 50 段。

| 场景与订单 | 阶段一 · 路线段 | 阶段二 · 工艺点 | 世界系 / 局部系 | 订单具名点覆盖 | 参考程序物理回放 |
| --- | ---: | ---: | ---: | ---: | --- |
| S01 · 三盘各十二件双臂分类拆垛 | [4](./S01/stage1/S01-route.json) | [95](./S01/stage2/result.json) | 95 / 0 | 3/3 | [订单完成](./S01/stage2/replays.json) |
| S02 · 六托盘三工位分层装载 | [10](./S02/stage1/S02-route.json) | [56](./S02/stage2/result.json) | 56 / 0 | — | [订单完成](./S02/stage2/reference-replay.json) |
| S03 · 双臂瓶体交接与倒置输送 | [6](./S03/stage1/S03-route.json) | [11](./S03/stage2/result.json) | 9 / 2 | 1/1 | [订单完成](./S03/stage2/reference-replay.json) |
| S04 · 三工位分层拆垛 | [5](./S04/stage1/S04-route.json) | [56](./S04/stage2/result.json) | 56 / 0 | 3/3 | [订单完成](./S04/stage2/reference-replay.json) |
| S05 · 托盘九件逐件加工回位 | [3](./S05/stage1/S05-route.json) | [28](./S05/stage2/result.json) | 19 / 9 | 10/10 | [订单完成](./S05/stage2/reference-replay.json) |
| S06 · 四件分层入库后按订单出库 | [8](./S06/stage1/S06-route.json) | [13](./S06/stage2/result.json) | 13 / 0 | 5/5 | [第四件受控停止](./S06/stage2/reference-replay.json) |
| S07 · 双输送线单托盘九件装载 | [4](./S07/stage1/S07-route.json) | [22](./S07/stage2/result.json) | 22 / 0 | — | [订单完成](./S07/stage2/reference-replay.json) |
| S08 · 人工搬运与转台分度焊接 | [4](./S08/stage1/S08-route.json) | [10](./S08/stage2/result.json) | 4 / 6 | 2/2 | [订单完成](./S08/stage2/reference-replay.json) |
| S09 · 人机协作轮毂装配与加固 | [8](./S09/stage1/S09-route.json) | [25](./S09/stage2/result.json) | 14 / 11 | 5/6 | [订单完成](./S09/stage2/reference-replay.json) |
| S10 · 料箱活塞逐件抓取与输送 | [2](./S10/stage1/S10-route.json) | [18](./S10/stage2/result.json) | 17 / 1 | 1/1 | [订单完成](./S10/stage2/reference-replay.json) |
| S11 · 四工位转台车门装配与加工 | [50](./S11/stage1/S11-route.json) | [94](./S11/stage2/result.json) | 39 / 55 | 5/5 | [订单完成](./S11/stage2/reference-replay.json) |
| S12 · 四路供料与五工位转台轮毂装配 | [10](./S12/stage1/S12-route.json) | [32](./S12/stage2/result.json) | 19 / 13 | 14/14 | [订单完成](./S12/stage2/reference-replay.json) |
| S13 · 四件成排横推的托盘装载线 | [8](./S13/stage1/S13-route.json) | [44](./S13/stage2/result.json) | 32 / 12 | 2/2 | [订单完成](./S13/stage2/reference-replay.json) |
| S14 · 双车床交替上下料 | [6](./S14/stage1/S14-route.json) | [12](./S14/stage2/result.json) | 6 / 6 | 1/1 | [订单完成](./S14/stage2/reference-replay.json) |
| S15 · 车顶架装配与双臂点焊 | [5](./S15/stage1/S15-route.json) | [14](./S15/stage2/result.json) | 7 / 7 | 2/2 | [订单完成](./S15/stage2/reference-replay.json) |
| S16 · 双侧三层码垛、缠膜与叉车交付 | [22](./S16/stage1/S16-route.json) | [78](./S16/stage2/result.json) | 24 / 54 | 0/1 | [订单完成](./S16/stage2/reference-replay.json) |
| S17 · 板料切割、三箱分拣与 AGV 集运 | [8](./S17/stage1/S17-route.json) | [37](./S17/stage2/result.json) | 30 / 7 | 3/3 | [订单完成](./S17/stage2/reference-replay.json) |
| S18 · 双线交替码垛与满盘末端停靠 | [11](./S18/stage1/S18-route.json) | [22](./S18/stage2/result.json) | 15 / 7 | 4/4 | [订单完成](./S18/stage2/reference-replay.json) |

## 怎样解读结果

- **订单具名点覆盖 61/63。** 对每份订单的 `requirements` 提取与已登记位置 ID 完全匹配的值，按场景去重。检查这些位置是否出现在点表的 ID、来源或锚点中，运行实例的槽位允许引用对应模板。S02、S07 的验收条件按托盘清单表述，没有显式位置 ID。S09 漏选工具归还位 `Stand.rest`，S16 漏选末端出口 `End.exit`。这个计数只衡量显式位置引用，设备归属和使用时序另需核对。[S09 点位需求](S09/stage2/intent.json) · [S16 点位需求](S16/stage2/intent.json)
- **S01 的回放直接检验了求解点。** 隐藏参考停位后，两臂共用停位距 C2 入口 1.000004 m。把该点和沿线 ±25 mm 的两个偏移分别装入参考程序，三次均完成 36 件交付和三个空盘退出。[搜索记录](S01/stage2/search.json) · [偏移回放](S01/stage2/offset-replays.json)
- **S02–S18 逐段解析候选点。** 千问先选点并说明用途，Python 从发布场景解析数值，将能确定参考位姿的槽位、抓取点或加工点变换到世界系。其余局部点保留 `owner` 和 `frame`，供执行时结合实测位姿使用。每个场景的 `stage2/intent.json` 保存模型需求，`result.json` 的 `segments[].uses` 将路线关联到点，`unresolved` 保存模型提出的缺口，仍需按场景核验。
- **参考程序对照共 17 场完成订单，1 场受控停止。** S02–S18 的 `reference-replay.json` 记录本轮直接执行发布 DSL 的终态及源文件哈希。要验证各场新路线，还需把候选设备路径及点位绑定到对应执行程序。路线 ID、依赖无环和点引用均已检查，以下对照展示了这些检查之后仍存在的路线偏差。[回放入口](../src/reference_replay.ts) · [离线核验入口](../src/verify_catalog.py)

## 逐项对照中观察到的差异

| 场景 | 观察 |
| --- | --- |
| S02 | 下层 12 件、盖板 1 块、上层 12 件对应三个不同的主线支承带段。点表按三个工位展开了 25 个世界系槽位。参考程序完成六盘、150 件，耗时 247096 仿真步。[点表](S02/stage2/result.json) · [回放](S02/stage2/reference-replay.json) |
| S03 | 按瓶头、瓶尾两抓取帧及交接姿态，得到 `R1.handoff` 两侧各自的世界坐标。模型也在来料段使用了交接锚点，实际抓取工步还需核对首带端点与接触方向。[按段点位](S03/stage2/result.json) |
| S05 | 路线要求在 C1 上取件加工，已登记的 `C3.station` 停盘点却由 C2 支承。此处需要修订设备路线与停靠绑定。[设备路线](S05/stage1/S05-route.json) · [工位定义](../../../../apps/public/scene/S05/device/C3.json) |
| S06 | 两套挂载机构的数值轴目标见 `axis_targets`。第四层需要相对升降基座约 2.64 m，位移仍在轴行程内。实际带载运动与 L1 门架相交，原四件任务在第 7706 步以 `TARGET_UNREACHABLE` 停止。[数值轴目标](S06/stage2/result.json) · [停止回执](S06/stage2/reference-replay.json) |
| S17 | 从三种切件各自的 GLB 上表面提取四角并闭合轮廓。与同版工作台保存的五张板、15 条轮廓共 75 个刀尖采样点逐点对照，最大距离约 7.15 mm。路线仍将排废分配给 R1，参考工艺由上料龙门取走余料。[规划点](S17/stage2/result.json) · [实测刀路](../../../../apps/public/scene/S17/evidence/cutting-replay.json) · [场景工艺](../../../../apps/public/scene/S17/README.md) |
| S18 | 模型把抓箱起点放在 `Lane1Out/Lane2Out`，现场规定 R1、R2 应分别在 `Belt.near/Belt.far` 取箱。参考程序完成四盘末端停车，这条候选路线的取料段仍需修订。[设备路线](S18/stage1/S18-route.json) · [取料与停车约束](../../../../apps/public/scene/S18/scene.json) |

输入、重跑命令和算法适用范围见[实验说明](../../README.md)。
