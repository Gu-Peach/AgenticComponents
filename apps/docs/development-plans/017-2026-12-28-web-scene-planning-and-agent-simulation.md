# 017 网页工作台的工业场景搭建、订单规划与 Agent 驱动仿真

2026-12-28 · 开发计划，待实施与验收 · 基线 [main / 41b609f1](https://github.com/Gu-Peach/AgenticComponents/tree/41b609f1a7628e6bbc2c75d7de02883ae946134e)

**交付目标**　用户从空白画布拖入设备，连接并保存场景，输入一份订单，能在原场景看清每一处交接和分支，看到生成的工艺如何驱动设备，遇到问题能从 Agent 消息定位到具体工件、设备、工步和证据。已有脚本场景可直接查看与运行，无须先生成一份新程序。

**阅读导航**　[工作台与需求](#workspace) · [场景 JSON](#scene) · [Agent 与两阶段规划](#harness) · [三维路径](#overlay) · [生成与运行](#execution) · [脚本与双树](#trees) · [终端与异常](#feedback) · [实施顺序](#delivery) · [逐项验收](#acceptance) · [复核命令](#checks)

<a id="workspace"></a>

## 1. 两条用户路径与工作台布局

### 1.1 用户从哪里开始

| 入口 | 用户操作 | 结束时可以核对的内容 |
| --- | --- | --- |
| 新建场景 | 拖入资产 → 编辑位姿和连接 → 保存场景 → 输入自然语言或导入订单 → 规划并运行 | 可重新加载的场景 JSON、工步与落点、生成源码及双树、当前运行与交付凭据 |
| 加载已有场景 | 单击场景行 → 切到当前场景 BOM → 打开设备或场景脚本 → 看双树或直接播放 | 所见源码、树、设备和仿真来自同一版本。若另下订单，保留原程序，新建生成版本 |

借鉴 Visual Components 的操作顺序和空间分工。沿用工作台主题、可调分隔条、视口和顶栏播放控制。下表的 R 编号与第 9 节一一对应。

| 区域 | 需求 | 交互约定 |
| --- | --- | --- |
| 左上 · 资产 | R01 拖放，R02 装配 | 与「场景 BOM」同级切换。保留分类、搜索、缩略预览和「添加到现场」。拖入视口显示落位预览，落下选中新实例。支持移动、旋转、数值输入、吸附、断开和删除。 |
| 左下 · 可导入场景 | R03 保存与回读，R04 场景库 | 两个上部页签下都可见。合并内置、用户保存、外部导入及后续生成的场景 JSON。每行只显示名称、来源、版本及加载状态。按名称或 ID 搜索，单击或回车加载整场。行下无设备、脚本和第二次导入按钮。 |
| 左上 · 场景 BOM | R05 当前结构，R06 设备契约 | 只列当前现场。根下列场景工艺和作者放置的实例、载具及物料原型。展开实例看参数与属性、几何、行为及脚本、空间接口、信号接口。安装父子可分层，输送连接作为引用，避免一个设备出现多次。 |
| 右侧 · 设备明细 | R07 选择联动 | 选中 BOM 节点或三维实体，双方高亮并更新右栏。显示实例与型号、几何节点树、绑定、包围尺寸、位姿、参数默认值及覆盖值、单位、端口连接、行为条件与当前信号。点子项定位相应分区。无选择时显示引导。 |
| 中央 · Scene 与脚本 | R08 源码，R12 工艺点与路径，R16 双树 | 以三维视口为主。点脚本在视口中央开可关闭的只读窗口，支持固定、查找和跳行。中央页签可切三维、行为控制树、PLC ST 树。关闭或切回保留相机、选择、路径及播放进度。 |
| 订单与 Agent | R09 场景观测，R10 订单与编排，R11 工步与求点，R13 生成，R14 运行，R15 异常反馈 | 顶栏打开任务面板，展示当前场景版本、用户原文、解析目标、各阶段状态和 Agent 回复。用户消息与系统回执分列。提供「仅规划」「规划并运行」和已有程序的「运行当前版本」。故障时可从消息直接定位。 |
| 底部 · PLC / 终端 | R17 实时进度，R18 追溯与隔离 | 保留原有梯形图和设备模块。终端显示当前任务的事件、仿真时刻及交付进度，支持按运行、设备、级别筛选、复制和导出。点击记录可回到设备、点或脚本行。 |

### 1.2 当前依据与需要补齐的环节

| 已核对的入口 | 本轮需要解决的问题 |
| --- | --- |
| [资产落位](../../src/renderer/CatalogDropTarget.tsx)、[提交变换](../../src/editor/transformActions.ts)、[工作区状态](../../src/stores/workspace.ts) | 已能落位和吸附。当前变换会先过滤该实例的旧连接，参数修改也可能丢边。改为逐端口复核，保留仍合法的边，提交前列出受影响的接缝与挂载。 |
| [场景树](../../src/features/bom/SceneTree.tsx)、[场景库](../../src/features/bom/SceneLibrary.tsx)、[检查器](../../src/features/inspector/Inspector.tsx) | 当前项目与可导入场景共用可展开的文件夹。拆开目录与现场结构，补齐整场 GLB 的网格拾取和设备详情。 |
| [项目存储](../../src/services/BrowserProjectRepository.ts)、[发布包约束](../../src/contracts/scene-package.ts)、[运行准备](../../src/services/prepareScenePackage.ts) | 浏览器仅保留一个 current 项目及资源。内置包绑定 Sxx、固定 URL、单 GLB 与源文件摘要。自搭多模型、未编程草稿、生成程序需独立的版本存储和装配入口。 |
| [研究点二](../../../test/test2/README.md)、[研究点三第二轮](../../../test/test3/algorithm/OPTIMIZATION.md) | 两项算法已有离线实现。前者依赖发布几何和实验目录，后者按案例读取冻结输入。新增接收当前场景、当前订单的调用层，保留原实验复算入口。 |
| [PLC 面板](../../src/features/plc/PlcPanel.tsx)、[工艺大纲](../../src/features/runtime/SceneProcessOutline.tsx)、[终端](../../src/features/terminal/TerminalPanel.tsx) | 已有梯形图、简版控制树、应用日志。补充 ST 结构及展开实例、双树互查、运行事件留存和主动报警。 |

本轮范围为工作台内的工业仿真。脚本查看默认只读，PLC ST 用于结构与映射核查。脚本在线编辑、向实体 PLC 下发、多人云端资产同步可另立计划。以下新增接口、配色尺寸和时延指标均为拟定方案。

<a id="scene"></a>

## 2. 场景 JSON 与研究点二的三维场景知识

### 2.1 一份可编辑场景，按用途生成两种数据

用户保存的 JSON 必须能在没有工艺脚本时独立恢复现场。**编辑源、规划观测和运行包分别校验**。工作台现场是布局的唯一编辑源，观测与运行包由同一修订生成。禁止从仿真末态反写设计位姿。

| 层次 | 格式与字段 | 转换及校验 |
| --- | --- | --- |
| 编辑源（拟新增 `agentic-scene/1` 外层） | `sceneId, revision, name, coordinate_system, project, initial, environment, drive_groups, locations, slots, artifacts`。`project` 复用 [ProjectDocument v1](../../src/contracts/device.ts)，含 `definitions, instances, assets, connections, scenePackages`。`artifacts` 可为空。 | 旧项目经 [parseProject](../../src/validation/contracts.ts) 和 [restoreProject](../../src/domain/restoreProject.ts) 迁移。新外层单独解析。目录修订标识场景快照，`project.revision` 仍用于工作区编辑。运行状态、选中项、临时 URL 和模型字节不写入 JSON。 |
| 算法观测 | 按[研究点二输入规范](../../../test/test2/dataset/README.md)生成 `scene.json`、`id-map.json`、`top.png`、`oblique.png`。订单另交 `tasks.json`。 | 同一初态、相机参数和模型指纹。只标各视图实际可见的实体，保留图像摘要、可见锚点和实例映射。算法可查询对应契约、标定与源几何。 |
| 运行输入 | 对齐 [S01 场景清单](../../public/scene/S01/scene.json) 的装配语义。按实例导出 `device/*` 与 `contract_ref`，附模型、`process.py`、独立 `task-spec.json`、编译结果和摘要。 | 内置包沿原 `scene-package/0.2` → `scene-bundle/0.1` 入口。动态包按版本解析资源并核验同等约束。脚本、任务书或执行器不完整时可查看现场，禁止启动。 |

**实例与几何的关联**　`instances[].instanceId` 在场景内唯一，按 `specId + specRevision` 找定义。定义的 `asset.assetId` 找 GLB 记录，用 `sha256` 校验，`rootNode / importTransform` 和实例的 `bindings` 负责节点定位。相同型号共用 GLB，位姿、参数覆盖和运行身份各自独立。内置整场包按 `scenePackages[].assetId` 及 `bundle.devices[].node_binding` 查原模型。未拆出的整场不重复创建独立设备。

**以下为编辑源中 `project` 的局部示例**，展示一个型号被放置两次。仅摘取映射所需字段，完整文件另含定义、资源记录、参数、名称和版本元数据。坐标示意不作为该型号的吸附标定值。

```json
{
  "definitions": [
    {
      "specId": "belt",
      "revision": "1",
      "asset": { "assetId": "glb-01", "rootNode": "Conveyor" }
    }
  ],
  "instances": [
    {
      "instanceId": "belt-a", "specId": "belt", "specRevision": "1",
      "transform": { "position": [0, 0, 0], "rotation": [0, 0, 0], "scale": [1, 1, 1] }
    },
    {
      "instanceId": "belt-b", "specId": "belt", "specRevision": "1",
      "transform": { "position": [2, 0, 0], "rotation": [0, 0, 0], "scale": [1, 1, 1] }
    }
  ],
  "connections": [
    {
      "id": "joint-1",
      "a": { "instanceId": "belt-a", "interfaceId": "end_positive_x" },
      "b": { "instanceId": "belt-b", "interfaceId": "end_negative_x" }
    }
  ]
}
```

### 2.2 保存、加载和几何投影

1. **装配。** 位置用米，世界系 `scene_world_m`、Y 向上，旋转按 [Three.js 变换实现](../../src/domain/spatial/transforms.ts) 用 XYZ 欧拉弧度，界面角度在边界换算。检查有限数、正缩放、节点存在性与接口兼容性。端口配对描述物理接合，物流方向由端口语义推定。挂载、信号和联动组各走自己的校验，不能用空间邻近猜测。父子挂载拒绝环，物流允许回流。
2. **入库。** 扩展 IndexedDB 的场景索引与版本表，同一事务提交快照、资源引用及当前指针。保存更新同一行，另存生成独立 ID，外部 JSON 导入和生成场景走同一入口。内置场景衍生结果存到用户区，保留原版。成功保存、导入或生成场景 JSON 后立即更新左下列表，无需刷新页面或重建公共目录。按来源和 ID 去重，重名可区分。切换时允许保存、放弃或取消。
3. **加载。** 内置场景沿 [PublicSceneCatalog](../../src/services/PublicSceneCatalog.ts) 加载。自建场景按资源 ID 和哈希找本地或受控目录，缺失时给出重绑清单。JSON 可移植，跨浏览器需找回同摘要的 GLB。先在暂存区完成校验，再通过[场景替换命令](../../src/commands/sceneCommands.ts)一次切换。处理连点竞态，加载失败、配额不足或用户取消均保留原现场。运行中沿用文档锁。
4. **准备静态几何。** 当前 [build_sag](../../../test/test2/algorithm/src/stage1/sag/build.py) 与 [load_problem](../../../test/test2/algorithm/src/stage2/problem.py) 会读取已构建包和场景文件。抽出无需 `process.py` 的静态装配步骤。将多 GLB 按实例、挂载和导入变换合成为带实例命名空间的派生 GLB，重建节点索引、网格归属、世界系接口和标定。保存源模型及派生模型摘要与节点反查表。原单 GLB 可直接复用。已在模型里体现的变换只应用一次。
5. **投影。** `instances` 和契约生成 `instance_id, device_type, asset_kind, locations, skill_ref` 与 `skills`。保留物料、载具槽位、占用、初态、环境和联动组。为每条物理边的两端补充 `role, locations`。生成 `type-index/1` 双向编号表及 `id_namespace.map_sha256`，两幅图、订单、路线、点表共用。规划接口只送本阶段允许的字段。缺契约或缺标定时具体指出实例、字段和补齐办法。
6. **判断可用性。** 分开显示「可编辑」「可规划」「可运行」及未满足的条件。场景变换或订单变化后，旧结果只可查历史。镜头移动、展开 BOM、切换显示图层不触发重算。

<a id="harness"></a>

## 3. Agent / Harness 与研究点二

### 3.1 编排与责任

Agent 负责理解订单、提出澄清、调用规划工具和代码生成子 Agent、解释运行结果。Harness 是工作流执行器，负责版本冻结、阶段校验、取消、超时、重试与证据归档。模型不能自行宣布完成，也不能在仿真步内直接写设备状态。

```mermaid
flowchart TD
  A["设备契约和三维现场"] --> B["构建场景可供性图 SAG"]
  C["自然语言或订单文件"] --> D{"目标和数量是否明确"}
  D -->|缺项或冲突| E["Agent 标出待确认字段"]
  E --> C
  B --> F["选择物料状态转移并校验工步"]
  D -->|已明确| F
  F --> Q{"工步与整单核验通过"}
  Q -->|否| H["定位断点并反馈"]
  Q -->|是| P["按已核验路线求解工艺点"]
  P --> G{"几何可行且点表完整"}
  G -->|否| H
  G -->|是| I["冻结点表与路径并叠加到现场"]
  I -->|仅规划| O["查看落点或继续生成"]
  I -->|规划并运行| J["代码生成子 Agent 生成 DSL"]
  J --> K{"编译与装配通过"}
  K -->|否| H
  K -->|是| L["驱动物理仿真并采集事件"]
  L -->|运行结束| M{"独立任务书验收"}
  M -->|通过| N["归档交付回执"]
  M -->|异常或证据不足| H
  L -.->|运行中异常立即上报| H
```

建议在本地工作台增加同源任务接口，由受控 Python 工作进程调用两项研究的算法，场景资源按任务隔离。浏览器继续负责三维渲染、播放控制与当前 Jolt 仿真。模型凭据仅在服务端使用。实验命令用于对照复核，网页按当前输入调用算法函数，避免读取固定案例答案。

| 拟新增接口或事件 | 最少输入与输出 | 约束 |
| --- | --- | --- |
| `POST /api/scene-snapshots` | 浏览器提交当前快照及服务端缺少的资源，按摘要复用已有模型。返回 `snapshotHash` 和缺项清单。 | 服务端不能直接访问浏览器 IndexedDB。只提交本任务引用的文件，逐项校验大小、类型和摘要。缺项未清零时禁止规划。 |
| `POST /api/jobs` | `clientRequestId, sceneId, revision, snapshotHash, order, mode` → `jobId, status`。`mode` 选 `plan`、`plan-and-run` 或 `run-existing`。 | 同一请求幂等。已有脚本绑定确切 `programHash`，可直接进入准备。 |
| `GET /api/jobs/{id}/events?after=…` | SSE 增量事件，含 `jobId, seq, stage, type, level, time, message, artifactRefs`。 | 任务内序号递增。重连从最后确认序号补齐，重复事件只呈现一次。 |
| `GET /api/jobs/{id}/artifacts/{key}` | 返回该任务登记过的观测、工步、点表、程序、双树或诊断，带摘要。 | 不接受任意文件路径、任意命令或可执行上传脚本。结果绑定当前输入指纹。 |
| `POST /api/jobs/{id}/runtime-events` | 浏览器回传 `runId, eventId, tick` 与增量回执，服务端去重、分配任务序号并触发诊断。 | 仿真先本地反馈，网络中断时缓存待发，区分「反馈连接中断」和「设备失败」。禁止第二个执行器并行驱动同一运行。 |
| `POST /api/jobs/{id}/actions` | `clarify / generate / cancel / retry` 附目标版本。 | 补充订单或重试建立关联的新尝试，保留旧证据。取消中止待执行工具并丢弃迟到响应。已在运行则进入受控停止。 |

**版本链**　以场景与资源摘要、订单摘要锁定输入，再逐段记录映射表、SAG、工步、执行展开、候选点表、代码、任务书、编译包和运行 ID。开始生成、切换结果、启动仿真前重新核对。改布局使观测及下游失效，改订单从目标解析起失效，改代码只重建编译、双树和运行。旧任务不能覆盖新选择。

### 3.2 用同一份订单求路线与工艺点

| 阶段 | 调用与产物 | 进入下一阶段的条件 |
| --- | --- | --- |
| 目标解析 | 接受自然语言或 `tasks.json` 的 `task_id, scene_id, instruction, requirements`。回显产品、批量、交付对象、目的地、工艺约束和自由选择项。将用户可见编号映射到规划编号。 | 检查任务与场景一致，原文和结构化约束无冲突。缺总数时允许展示待确认的周期，暂停整单生成。新订单由独立规则从已确认目标建立任务书。无可用验收规则时说明缺项。不得从候选程序反推成功条件。 |
| 构建 SAG | 由场景几何、设备契约、装配接缝、工作空间与初态建立可供性图。结合目标检索可用设备、工序和候选物料状态转移。 | 阶段一沿用[模型输入边界](../../../test/test2/dataset/README.md)，只投影订单原文、允许的清单、候选与双图。参考 DSL、任务书答案、原始 `environment` 和预期路径不送模型。 |
| 阶段一 · 工步 | 对接 [process_steps.plan](../../../test/test2/algorithm/src/stage1/process_steps.py) 的 v10 路径和 [joint_plan](../../../test/test2/algorithm/src/stage1/joint_plan.py)。选取转移，编排工步、并行组、因果和资源依赖，做逐批符号校验。保存 `steps.json`、`execution.json`、`validation.json`、`status.json` 和正式路线。 | `process-step-dag/2` 的 `valid`、`order_complete` 为真，状态 `produced`，`route_valid=true`，步骤、场景和 SAG 摘要匹配。失败的 `candidate-route.json` 仅供诊断。显示断开的端口、缺失能力或未满足目标。 |
| 阶段二 · 求点 | 对接 [plan_steps](../../../test/test2/algorithm/src/stage2/planner.py) 的几何求解与[冻结逻辑](../../../test/test2/algorithm/src/stage2/validation.py)，在线主链设置 `replay=False`。解算固定接口、共同停位、取放槽位、轴目标和移动路径。输出 `points.json`、`trajectory.json`、`request.json`、`run.json`。 | `geometry_feasible=true`，候选摘要、源模型、标定、编号和冻结文件一致。每条选中转移有对应工艺点。缺点、不可达、净空不足时保留诊断和已解部分，阻止进入生成。参考程序回放证据单独归档。 |

<a id="overlay"></a>

## 4. 在原场景画出所有工艺落点与路径

**全量点表是显示依据。** 从 [geometry.py](../../../test/test2/algorithm/src/stage2/geometry.py) 的 `points.json.points[]` 构建渲染记录。保留 `id, step, transition, actor, subject, role, frame, position_m, origin`，按需带 `reference, slot, batches, orientation_xyzw, axis_position_m`。另生成可追溯的路径段，记录转移、物料、起止点、顺序和所用轨迹。

- **橙色圆点。** 默认显示全部有效点，建议 `#FF8A00`、直径 8 CSS px，选中时加浅色外圈。屏幕尺寸随缩放保持可辨。重合点显示数量，点击可逐条展开，隐藏在设备后的点提供透视开关和列表定位。原[接口标记](../../src/renderer/InterfaceMarkers.tsx)也使用橙色，规划时改用独立图层和空心符号，防止混淆。
- **橙色细线。** 同色 1.5 CSS px。先按 `transition` 和物料身份关联 `trajectory.json` 的 `path_m`，存在已解路径时保留中间点。无轨迹时按转移起止角色和 `flow_edges` 连逻辑交接线，并标明示意。分支在实际转移处分叉、汇合。资源互斥、等待依赖、相邻数组项均不能单独构成物流边。空载回程与带载路径可分别开关。
- **空间换算。** 世界系 `position_m` 直接置于场景世界层。局部点先解析参考物与对应时刻的世界矩阵，转换一次，保留原坐标。冻结的规划点与实时跟随点分层。无参考系、非有限数、失配的实例或转移列入错误清单，禁止补原点或跨缺口连线。
- **可检查。** 点击圆点显示工步、对象、角色、坐标、设备两套编号和求解依据。点选某一工步突出其相关线段及设备，保留全路径开关。运行中高亮当前分支，复位恢复全图。切场景、刷新规划或删除实例及时清除失效图元和命中区域。

**S01 对照**　[编号表](../../../test/test2/dataset/S01/id-map.json) 的 `entities` 方向为工作台 → 观测。上屏、生成程序和关联回执时使用逆映射，保留端口后缀。下面的验收用例固定使用本版数据，其他现场按各自的映射解析。

| 物料流 | 研究点二观测编号 | 工作台实例编号 |
| --- | --- | --- |
| 主线供料与共享停位 | C4 → C1，在 C1 停盘 | C1 → C2，在 C2 停盘 |
| A 类灰件 | R2 搬至 C3，交付 C3.exit | R1 搬至 C4，交付 C4.exit |
| B 类棕件 | R1 搬至 C2，交付 C2.exit | R2 搬至 C3，交付 C3.exit |
| 两支清空后退盘 | C1.exit | C2.exit |

<a id="execution"></a>

## 5. 研究点三代码生成、编译与真实运行

1. **把本次规划交给子 Agent。** 抽出 [inputs.py](../../../test/test3/algorithm/ac3/datasets/inputs.py) 的校验和 `project` 映射，增加从任务产物构造 `Inputs` 与 `Fixture` 的入口，替代网页路径中按案例号读取归档的 `source(case)`。核对工步拓扑、转移一一对应、行为签名、点表覆盖和摘要。工件与托盘身份可按约定投影，验收规则独立保留在 `Fixture.goal`。
2. **生成可执行工艺。** 复用 [planning.py](../../../test/test3/algorithm/ac3/optimize/planning.py) 的 `network / messages / decode`、[工步控制图](../../../test/test3/algorithm/ac3/optimize/graph.py) 和[输出器](../../../test/test3/algorithm/ac3/generation/tree.py)。子 Agent 提出并行分组 `waves` 及允许的策略，工具绑定设备行为、类型、参数、工艺点与循环域，校验依赖和必需汇合。保留提案、实际采用的调度及差异、`tree.json`、`process.py` 和工步到源码的映射。新增场景能力按契约匹配。首个自搭场景需补齐输送带出料和机械臂取放的候选转移、点位规则、两步技能组合和独立支承判据，按实际角色绑定，不按场景名选择答案。其他未覆盖组合返回具体缺口。
3. **独立编译。** 依据 [DSL 规范](../../public/specs/dsl.md) 和[设备契约](../../public/specs/device-contract.md)，由[场景构建器](../../scripts/build-scene-catalog.py)解析 `ac-declarative/0.4`，得到 `ac-coordination-ir/0.4`。只允许声明式语法，禁止直接用 Python 执行生成文本。使用隔离目录，核对 `source_hashes` 中的源码、任务书、契约及模型。为自建场景保留稳定业务 ID，独立解析动态包的标识与资源，消除编译、装配和研究工具对固定 Sxx 列表的依赖。生成包按受控资源键读取，不放宽内置 Sxx 的路径检查，不覆盖原始发布目录。
4. **驱动当前现场。** 静态包和生成包通过各自解析器进入 [compileSceneRuntime](../../src/domain/runtime/compileSceneRuntime.ts) 与 [assembleSceneRuntime](../../src/runtime/assembly/SceneRuntimeAssembler.ts)。需要补齐动态实例绑定和能力适配。自搭输送取放可复用 [compileTransferWorkcell](../../src/domain/runtime/compileTransferWorkcell.ts) 的显式 IR 入参，要求传入本次编译树及角色映射，拒绝回退到默认 `transferProcess()`。运行前核对每条调用、物料、目标及反馈源，只有装配就绪才启动。
5. **逐步执行。** 由 [SceneRuntimeController](../../src/services/SceneRuntimeController.ts) 管理单一会话，沿 [SceneRuntimeProgram](../../src/runtime/engine/SceneRuntimeProgram.ts) 和 [ProcessScheduler](../../src/runtime/scheduler/ProcessScheduler.ts) 调度，三维设备和物料跟随实际物理状态。支持暂停、继续、倍率、停止与重置。任务完成需同时满足当前版本的调度结果、独立任务书、逐件回执与物理收尾。程序编译通过、动画结束、几何可行三者都不能单独判为交付。
6. **诊断与复验。** 保留失败原稿、实际证据和修订差异。仅代码错误可按研究点三已有流程提出有限修复，建议最多两轮，每轮新版本重新编译、重置并复验，首个通过即停。不可行几何回到规划，订单冲突回到澄清。运行中禁止热改。停止未确认时禁止重启。若启用跨工况验证，冻结该次通过程序并另建回放记录，不能沿用其他程序的鲁棒性分数。

<a id="trees"></a>

## 6. 设备信息、脚本与双树

### 6.1 共用选择和脚本来源

- [工作区](../../src/stores/workspace.ts)保留 `activeSceneId, selectedId, selectedSceneDeviceId, selectedInterface`，增加当前 BOM 子项、脚本版本和选中工步。自搭实例按 `instanceId` 选中，整场模型由 [ScenePackageObject](../../src/renderer/ScenePackageObject.tsx) 命中网格后经 `sceneMeshOwners` 反查所属实例。运行时复制件保留实物 ID，并可回到原型。用 `sceneBundleAssets` 排除批次展开的重复条目。
- [设备定义](../../src/contracts/device.ts)中的 `spatialInterfaces` 是空间接口，`interfaces` 是信号端口。发布契约中它们分别对应 `interfaces` 与 `signal_ports`。统一成展示模型。空间接口显示角色、方向、局部及世界位姿、对端。信号显示输入输出、类型、绑定、当前值和采样时刻。未知值显示「未观测」，不填零。
- 设备下展开行为，显示签名、参数、前置/持续/完成条件、执行器和脚本入口。按[设备注册表](../../src/devices/registry.ts)及实际型号发布只读源码索引，标注版本和哈希。例如 [T1](../../public/scene/S08/device/T1.json) 可查 [转台驱动](../../src/devices/rotary_table/behavior.ts)。无源码权限、仅有契约或未实现适配时分别说明可用范围。
- 场景根下按来源列「已有工艺」「生成工艺」及活动版本，点开经摘要核对的 `process.py`。设备的 `behavior.ts`、场景工艺和 `project.plc` 草稿分别显示。只有脚本引用时从受控资源读取源码，不由 IR 反拼原文。空白现场显示「尚无场景工艺」及下单入口。

### 6.2 两棵树共用一个编译版本

| 视图 | 数据和呈现 | 联动与边界 |
| --- | --- | --- |
| 行为控制树 | 从 `bundle.process.body` 通过 [decodeProcessNode](../../src/contracts/process-ir.ts) 解码。参考[研究点一控制树](../../../test/test1/control_tree/README.md)绘制顺序、并发与汇合、循环域和次数、分支、行为调用及参数。识别 `with-control, delay, fail` 等已解码节点。 | 静态树保留循环体，运行态按 `runId + activation.id` 区分同节点多次激活，显示迭代、物料、等待资源和结果。点动作定位源文件行列、设备、端口与工艺点。 |
| PLC ST 树 | 对接[研究点一 ST 生成器](../../../test/test1/algorithm/openplc/generate.py)。从真实 `program.st` 建立程序组织单元、变量声明、函数、扫描逻辑和语句的层级。并列展开 `node-map.json` 的 `state, source, parent, lane, ordinal, children, command, resources`。 | 结合 `ports.json`、`binding-map.json` 追查命令、反馈和条件。新增生成时的 ST 起止行映射，支持从循环的一次迭代跳到相应状态表及扫描语句。共享扫描逻辑可对应多个工步，保留一对多关系。 |
| 树间互查 | 维护 `programHash → DSL 节点 ID / source → ST 状态集合 / 代码区间`，关联工步、转移和设备。支持折叠、搜索、缩放、定位当前动作。 | 双向选中时显示映射来源。用工作台状态投影的高亮注明「仿真映射」，真实 PLC 扫描状态须有对应端回执。梯形图仍单独可用。 |

**覆盖策略**　[现有 OpenPLC 边界](../../../test/test1/algorithm/openplc/实现边界.md)给出 S01、S08 的目标规约和有限节点支持。先打通这两场，再逐项补齐其他既有脚本所需的节点、条件和目标规约，登记每场的生成、解析、定位结果。暂不支持时显示具体阻塞项，仍可看原脚本和可用控制树。**既有可执行脚本场景双树全覆盖是本轮终验项**，仅有降级提示不能算通过。纯设备驱动没有场景工艺时不虚构场景 ST。

<a id="feedback"></a>

## 7. 终端实时进展与 Agent 异常反馈

现有控制器按 1/60 s 推进，普通 UI 快照约每秒 10 次，应用日志只留最近 500 条。短动作可能在两次快照之间完成。应从调度、条件判定和物理回执处采集增量，在 UI 限频前写入事件记录。终端只渲染可见窗口，导出读取完整记录。

| 触发时机 | 终端与 Agent 应呈现 | 系统动作 |
| --- | --- | --- |
| 准备、规划、生成和编译 | 阶段、场景修订、用时、当前产物或错误位置。可见路线、点数和编译结论。 | 缺输入、模型不可用或编译错误时中止依赖步骤，保留可查看的上游结果。 |
| 工步切换、等待或交付 | 仿真时间、批次、工步、设备与动作、工件、已交付数量/总量。并发按分支列出，等待附条件、已等时长和截止条件。 | 进度取去重后的真实交付回执。未知总量时显示已确认数量。倍率只影响播放速度。 |
| 正常等待变为故障 | 立即在终端标红并由 Agent 主动给出首条结构化反馈，含发生位置、期望与实测、影响范围、当前处置、可采取的下一步。 | 先发布事实，模型解释异步补充。沿运行时策略停止接单、取消相关分支、停止驱动并确认停稳。故障按运行和请求去重，状态变化继续上报。 |
| 收尾或中止 | 区分完成、受控失败、用户取消、停稳待确认、证据不足。列出未完成项并可导出事件。 | 保留 `stopping` 到最终状态的过程。`attention_required` 禁止播报已安全停止。缺少独立回执时显示「未验证」。 |

建议每条运行事件关联 `jobId, runId, seq, tick, sceneRevision, programHash, stepId, transitionId, nodeId, activationId, requestId, deviceId, subjectId, code, evidenceRef`。尚未进入某阶段的字段允许为空。由[调度快照](../../src/contracts/scheduler.ts)、`signals`、`conditions` 和 `observations` 提供证据。整场可读 `world/state` 的回执，自搭单元需映射 `cell/state` 等实际观测。旧运行的迟到回执不能解除本次等待。

> **拟定异常提示样例**　S08 · M01 · T1 分度未完成。目标 180°，到位信号超时仍未确认。焊接尚未放行，正在确认驱动停稳。可查看 T1 信号、定位 `index_to_robot` 或打开本次条件记录。

**建议时延验收口径**　在本机前台浏览器、1× 播放、正常连接下，按同一单调时钟测量从事件产生到界面可见的时间。采集至少 100 条普通事件，终端 P95 ≤ 500 ms。注入 10 次可诊断故障，每次首条 Agent 事实反馈 ≤ 2 s，包含定位链接。延迟模型响应 10 s 重试同组测试，首报仍须达标。使用场景定义的超时判错，计时起点是故障事件产生时刻。

<a id="delivery"></a>

## 8. 实施顺序与文件改动清单

下表为后续开发分工。完整路径相对仓库根。同一行省略前缀的网页模块均位于 `apps/src/` 下，标「新增」的文件或目录为建议位置。每批合入时记录完成的 R 编号、验证命令和证据。

| 批次 | 主要改动 | 依赖与退出条件 |
| --- | --- | --- |
| M1 场景编辑与保存 | 改 `apps/src/{editor/transformActions.ts,commands/sceneCommands.ts,stores/workspace.ts,services/BrowserProjectRepository.ts}`。新增 `contracts/scene-document.ts` 和 `services/SceneLibraryRepository.ts`，均在 `apps/src` 下。 | 先冻结场景格式和版本样例。R01–R04 通过，空白现场和旧项目均可回读。 |
| M2 工作台分区 | 改 `apps/src/features/{bom,catalog,inspector,workspace}`、`renderer/ScenePackageObject.tsx`。新增 `features/bom/ActiveSceneBom.tsx`、`features/workspace/ScriptViewer.tsx` 和受控脚本索引。 | 依赖 M1 选中与载入协议。R05–R08 通过，可直接查看已有工艺。 |
| M3 规划服务与图层 | 新增 `apps/src/app/api/jobs/`、`apps/scripts/harness/`、`apps/src/features/agent/`、`apps/src/renderer/ProcessOverlay.tsx`。抽取 `test/test2/algorithm/src/stage1` 的静态输入与 `stage2` 求点接口。 | 依赖 M1。R09–R12 通过，先用 S01 校准，再对自搭几何实际重算。 |
| M4 生成与执行 | 接通 `test/test3/algorithm/ac3/{datasets,optimize,generation,simulation}`。改 `apps/scripts/build-scene-catalog.py`、`apps/src/services/prepareScenePackage.ts`、`domain/runtime` 和 `runtime/assembly` 的动态绑定。 | 依赖 M3。R13–R14 通过，能从本次计划生成并在当前现场运行。 |
| M5 双树 | 改 `apps/src/features/{plc,runtime}`。新增 `apps/src/features/program/` 与 ST 源码映射导出，复用 `test/test1/{control_tree,algorithm/openplc}`。 | M2 后先接既有程序，M4 后验证生成版本。R16 逐场验收。 |
| M6 监视与整体验收 | 改 `apps/src/{services/SceneRuntimeController.ts,runtime/engine/SceneRuntimeProgram.ts,features/terminal,features/agent}`。新增事件存储和 `apps/tests`、`apps/e2e` 集成用例。 | 事件格式在 M3 定义，M4 接采集。R15、R17、R18 通过，再跑第 9 节所有整链用例。 |


<a id="acceptance"></a>

## 9. 逐项开发验收

所有条目初始状态为待验收。单项测试与整链演示都要留证。表中「通过条件」是开发完成后需观测的结果。

### 9.1 编辑、平台和脚本

| 编号 | 输入与操作 | 通过条件 | 留证方式 |
| --- | --- | --- | --- |
| R01 拖放 | 空白画布改变视角后拖入两次同型号传送带，再拖一台机械臂。另一次在界外松手。 | 落位与预览一致，3 个独立实例、2 个模型引用。界外取消无新增，选中态正确。「添加到现场」仍可用。 | 浏览器拖拽录像、实例清单和资源摘要 |
| R02 连接 | 搭 A—B—C，修改 B 的速度，移动 C 脱开，再吸附。试接不兼容端口并删除 B。 | 两条边可并存。改速度保留两边。移动 C 只解除失效边。错误配对有原因，删除无悬挂边，关联工艺标记失效。 | 逐步边集合差异、接口高亮截图 |
| R03 场景 JSON | 保存后刷新、导出、清空再导入。另测 v1 项目、缺 GLB、同名错误文件、重复 ID 与非法变换。 | 正常回读的身份、摘要、覆盖参数、连接、槽位、初态一致。位置误差 ≤ 0.001 m，朝向误差 ≤ 0.1°。缺资源可按摘要重绑，坏文件拒绝替换。 | 规范化 JSON 对比、变换误差表、错误清单 |
| R04 扁平场景库 | 同时放入内置 S01、本地保存、外部导入与生成场景，刷新并依次单击。模拟快速切换、取消未保存提示和坏包。 | 每条场景只有一行，无设备子树。单击加载整场，选择结果以最后有效请求为准。失败或取消仍能继续使用原现场。运行中替换被阻止。 | Playwright 断言、目录和加载截图 |
| R05 当前 BOM | 从资产切到 BOM，加载 S01，再切 S08，并在仿真前后展开。 | S01 恰有 C1–C4、R1、R2、F1、Pallet、Workpiece 共 9 个作者条目。S08 为 5 个。无旧场景残留，无批次实物重复。切页签保留搜索和展开状态。 | 与两份 `scene.json.devices` 集合对账 |
| R06 设备契约 | 展开 S01/C1 的属性、行为、空间和信号接口，点选动作。 | 可查行为脚本入口与条件。`end_positive_x` 接 C2 的 `end_negative_x`。`runTag` 为输入，`runningTag` 为输出。无脚本时解释缺项。 | 与 [C1 实例](../../public/scene/S01/device/C1.json) 和[输送带契约](../../public/scene/S01/contracts/conveyor.json)逐项对照 |
| R07 右栏联动 | 在视口点 C1 网格、在 BOM 点另一设备、再点空白。切到自搭项目改实例参数。 | 视口、树和右栏指向同一实例。C1 几何绑定 `Conveyor(1)`，`speed_mps` 默认 0.4、实例为 0.2 m/s。清选后无残值。改一个实例不改同型其他实例。 | 选择状态、参数回读与三处同屏截图 |
| R08 脚本窗口 | 依次打开 S08/T1 行为脚本、场景根下 [process.py](../../public/scene/S08/process.py) 及生成版。跳行、关闭、切场。 | 中央显示真实内容、来源和版本，关闭后视角与播放进度保持。错摘要不显示旧文本。无场景脚本时可直接下单。 | 源文件摘要、跳行与窗口录像 |

### 9.2 规划、运行和诊断

| 编号 | 输入与操作 | 通过条件 | 留证方式 |
| --- | --- | --- | --- |
| R09 场景观测 | 用 S01 和自搭三模型现场各生成一次观测。旋转、平移一台设备后重建，另删掉一个绑定。 | 同版双图、设备及能力、槽位、连接、编号映射完整。观测与世界位姿相符，编号可双向还原。移动后几何与映射指纹按实际变化更新。缺绑定定位到实例。 | 观测 JSON、双图、模型摘要及坐标对照 |
| R10 订单与 Harness | 用自然语言和等价 [S01 订单](../../../test/test2/dataset/S01/tasks.json) 分别提交。补测漏总量、结构化数量冲突、重复点击及取消。 | 两种有效输入得到一致约束。缺项在 Agent 面板具体询问，补齐后续算。重复提交只起一个任务。取消后无新执行。请求中不含参考解。 | 脱敏请求、阶段事件和工具调用次数 |
| R11 两阶段规划 | S01 走「仅规划」，再断开必要接缝、修改点表指纹、提交原始 S06。 | 有效工步拓扑合法，逐批身份完整，全部选中转移有点。S01 共享停位及 A/B 分支与第 4 节一致。断路报告缺口，篡改被拒。原始 S06 净空阻断不得进入生成。 | SAG、工步、符号执行、点表、求解检查和生成调用计数 |
| R12 点线渲染 | 载入包含并行分支、同位点和折线路径的样例。转动视角、选择、隐藏、重算、切场景。 | 逻辑点 ID 集与全量有效点表完全相同，重合可逐条查看。渲染世界坐标误差 ≤ 0.001 m。橙色圆点和细线清楚可辨，路径段集合与交接/轨迹一致，无跨分支伪连线、漏点或旧图层。 | 渲染数据对账、俯视与斜视截图、点击回放 |
| R13 生成与校验 | 在真实规划结果上调用子 Agent。负例注入非法分组、未发布行为、未知实例、错单位及任意 Python 调用。 | 记录实际提案和绑定，合法稿可复编译且树语义一致。非法候选被拒或修正后重新校验，原非法稿启动次数为零。源码与冻结点表可反查。 | 生成原稿、调度记录、校验错误、源码和包摘要 |
| R14 执行交付 | 对生成版执行开始、暂停、继续、调速、重置和整单运行。尝试在运行时修改布局。 | 暂停时物理步与位姿冻结。调速不改变任务要求。复位恢复设计初态。运行期间不允许破坏现场。交付按独立任务书逐件核实，资源释放。 | 会话轨迹、物理回执、任务书判定和设计态前后差异 |
| R15 及时反馈 | 分别注入动作超时、旧请求成功帧、持续条件失效和停止未确认。另测模型响应延迟。 | 不误放行下一步。终端和 Agent 均主动提示，首报满足第 7 节时限。定位设备、请求、工步与源码，给出已知事实和处理建议。未确认停稳不得自动重启。 | 事件时差、回执、阻断工步及故障截图 |
| R16 双树 | 加载已有 S01 与 S08，展开循环、并行和 ST 状态，点选源码行。对全部既有可执行脚本逐场生成，再切生成版本。 | 双树可定位、可折叠，迭代身份不串。S08 达到下述固定样例断言。逐场登记生成及映射覆盖，无法生成的场景列为未通过。旧版树不得挂到新版。 | 两树截图、ST 源码及节点映射、逐场结果表 |
| R17 终端 | 跑包含短动作和并发分支的任务，制造超过 500 条记录。筛选、导出、模拟断线重连。 | 可读阶段、仿真时间、动作与真实进度。普通事件满足第 7 节时限。导出无漏项、无重复、关键顺序正确，重连补全缺口，不以墙钟推测完成率。 | 事件序号对账、导出文件、P95 测量 |
| R18 版本隔离 | 规划期间改位姿或改订单，延迟返回旧结果。运行后切版本，触发修复重验和一次取消。 | 迟到结果只入历史，不能覆盖新点、脚本、ST 和进度。每次运行可追溯到单一输入、点表、代码和任务书。修复保留原稿，取消与失败可区分。 | 版本链、旧包拒绝记录、修订差异 |

### 9.3 必跑的四条整链用例

**A · 空白现场搭建后直接下单。** 参照 [独立模型组合测试](../../e2e/composed-transfer.spec.ts) 拖入 `robot_UR10`、`Conveyor_aankws` 和 `Engine block`。机械臂位于原点，输送带位置 `[-0.160371, 0, -0.647548]` m，工件位于 `[-0.310371, 0.7, -0.647548]` m，绕 Y 轴 90°，质量 1 kg。保存、刷新、单击加载，输入「将这件缸体输送至带尾，再由机械臂抓取并放回该输送带中心」。检查两阶段产生实际出口、抓放及目标点，代码生成后真实运行。须观察到先到达、后持有、释放并稳定支承，`targetSupported=true` 且资源清空。再移出臂展复测，必须重新规划或报告不可达。手工选择旧组合预设通过只算[底层回归](../../tests/assembly/assembled-device-process.test.ts)。

**B · S01 双臂分拣。** 用固定三盘订单，每盘 6 件 A、6 件 B、只停一次。核对第 4 节双分支和点表。已有[几何回归](../../../test/test2/algorithm/tests/test_stage2_geometry.py)中的 B0 样例含 1 个 `stop` 和 12 个不同 `slot_pick` 槽位，这两个数量不代表点表总数。选择「规划并运行」后，核对新生成的程序摘要与实际运行包一致。按[整场断言](../../tests/assembly/s01-integration.test.ts)检查 36 个不同物料各交付一次，3 个不同空盘各退出一次，搬运者与目标匹配本次独立任务书。并发样例两臂重叠步数大于零，末态双臂撤离、资源为空。另跑已有程序作对照，两份证据分开保存。

**C · S08 已有工艺直达。** 加载后不下订单，直接点场景脚本和双树。按 [S08-O 映射](../../../test/test1/results/openplc/programs/S08-O/node-map.json) 核对 1 个循环、1 个顺序、5 个调用的静态树。ST 展开 4 次，共 25 个状态实例，M01 的 5 次调用对应状态 3–7。源码第 13、17 行应分别定位 `angleDeg[4] = 180`、`angleDeg[6] = 0`。播放时查看分度、焊接和回程，确认 4 件交付。上述基数仅适用于该参考版本。

**D · 阻断与运行中异常分开测试。** 原始 S06 验证生成前的净空阻断，检查没有子 Agent 和运行调用。直接播放原参考工艺时核对第四件受阻、受控停止及未完成出库，不能换用低箱工况。再以 S08 运行时注入到位超时，核对首报、定位、停止确认与修复版本隔离。规划失败提示无法代替运行中异常验收。

<a id="checks"></a>

## 10. 复核命令与交付记录

以下为后续执行清单。先在仓库根按 [工作台说明](../../README.md) 准备 Node、Python 及依赖。浏览器用例按 [Playwright 配置](../../playwright.config.ts) 使用 Edge、1440 × 900 和端口 3011。先更新 [场景库测试辅助函数](../../e2e/scene-library.ts) 与旧选择器，移除依赖「展开场景再点导入」的步骤，保留显隐、锁定及失败恢复断言。

```powershell
cd apps
npm ci
npm run typecheck
npm run lint
npm run build
npm test -- tests/restore-project.test.ts tests/snap.test.ts tests/scene-packages.test.ts tests/scene-device-visibility.test.ts tests/active-plc-scene.test.ts
npm test -- tests/assembly/assembled-device-process.test.ts tests/assembly/s01-integration.test.ts tests/assembly/s08-indexed-runtime.test.ts tests/assembly/controlled-stop.test.ts
npm run test:e2e -- e2e/scene-library.spec.ts e2e/model-transforms.spec.ts e2e/clear-scene.spec.ts e2e/composed-transfer.spec.ts e2e/scene-playback.spec.ts
```

研究模块分别在下列目录执行，依赖与数据准备见[研究点二](../../../test/test2/README.md)和[研究点三](../../../test/test3/algorithm/README.md)。部分测试依赖本地冻结归档，新检出先核对可用性，缺数据记为未执行。`example` 使用归档输入，仅用于离线复核。

```powershell
# 从仓库根目录开始
Push-Location test/test2/algorithm
python -B -X utf8 -m unittest discover -s tests -v
Pop-Location
Push-Location test/test3/algorithm
python -B -X utf8 -m unittest discover -s tests -v
python -B -X utf8 optimize.py example S01 --trial 1
python -B -X utf8 optimize.py example S06
Pop-Location
```

有模型配置和调用预算时，在 `test/test2/algorithm` 下对 S01 做独立新采样对照。使用未占用的同级输出目录。第二阶段只冻结几何候选，之后交给工作台生成程序。

```powershell
python -B -X utf8 main.py stage1 --scenes S01 --variants deterministic --ablation E --out runs/web-s1
python -B -X utf8 main.py verify --out runs/web-s1
python -B -X utf8 main.py stage2 --run runs/web-s1 --scenes S01 --geometry-only --out runs/web-s2
```

**新增测试与交付**　增加场景往返与静态装配单测、算法适配契约测试、渲染点边对账、双树映射、故障注入和浏览器整链测试。日常回归可使用冻结响应，正式验收至少对 A、B 各跑一次当前订单的真实规划、生成和物理执行，记录算法及模型版本。每次提交以 `R 编号 / 场景修订 / jobId / runId / 预期 / 实测 / 证据路径 / 结论` 登记，未产生运行的负例记录阻断阶段和下游调用次数。缺证据、使用旧脚本替代生成或仅完成界面演示的条目均保持未通过。

## 11. 实施结论

本次仅建立开发与验收基线。M1–M6 尚未实施，R01–R18 和整链 A–D 尚未执行。仓库已有实验、参考程序和测试仅用于确定接口与对照条件。开发完成后在此追加实际提交、逐项结果、遗留问题及证据索引。
