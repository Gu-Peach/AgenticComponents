# 算法输入格式

S01–S18 各占一个目录。每个场景有两种订单，共用一份场景观测和一对同一初态的 PNG。每次运行的两个阶段使用同一个订单。[双输入对照结果](../algorithm/results-input-comparison/README.md) · [原实验](../algorithm/results/README.md)

```text
dataset/S01/
  scene.json    场景观测、实例目录、能力、拓扑和图片索引
  tasks.json        确定性组，原始订单数组
  tasks.vague.json  模糊组，生产目标订单数组
  top.png       俯视，带可见设备标签
  oblique.png   斜视，标签沿用相同实例 ID
  id-map.json   工作台源名到数据集编号的映射及 GLB 节点绑定，供本地核查
```

## 实例编号

每个场景内，每种类型从 1 开始编号。两张图、订单、连接和工艺点共用同一套编号。同类型设备依据场景号、类型及源实例名的稳定散列排序，编号与主支线、工位顺序和物料方向无关。跨场景引用设备时一起写出场景号，例如 `S02/C1`。

| 字母 | 实体类型 | 字母 | 实体类型 |
| --- | --- | --- | --- |
| C | 输送带 | R | 机械臂 |
| F | 供料站 | M | 机床 |
| G | 直线滑轨 | L | 升降台 |
| K | 货架 | T | 转台 |
| A | AGV | H | 操作人员 |
| P | 载具模板 | W | 具名物料、随工工具或物料模板 |
| J | 工作台（含固定工具支架） | | |

S02 的 11 段输送带统一为 `C1` 至 `C11`。例如，原 `S1A` 对应 `C1`，原 `S1B` 对应 `C9`，原 `C1` 对应 `C5`。S06 的入库侧滑轨 `T1` 对应 `G2`，货架 `STORE` 对应 `K1`。[S02 斜视图](S02/oblique.png) · [S02 对照表](S02/id-map.json) · [S06 对照表](S06/id-map.json)

具名点只改所属设备，保留 `.entry`、`.exit`、`.slot1` 等局部名称。订单里的物料类别（如 A、B）、运行批次（如 `M01`）及托盘实物身份（如 `P01`）保留业务含义。连接用 `E` 编号，联动组用 `D` 编号。工作台继续按发布时的源名执行，模型请求只使用本次观测编号，独立评分和工作台回放在本地用映射表对接。

### 工作台和物料名称

J 类的观测类型为 `workbench`，可以作为取放或装配的固定位置。S09 的 J1 是工作台，J2 是放置紧固工具的固定支架，也归入工作台类。两者在模型输入里都不携带物料契约。S09 的物料清单如下。[S09 俯视图](S09/top.png) · [S09 场景观测](S09/scene.json)

| 编号 | 名称 |
| --- | --- |
| W1 | 轮毂隔套 |
| W2 | 摩托车轮毂 |
| W3 | 摩托车制动盘 |
| W4 | 摩托车驱动齿轮 |
| W5 | 轮毂紧固工具 |

两阶段的模型请求都能读到 `display_name`。每张图按中文物料名称选一件代表件，只给这一件画引线，在图例中列一次。两图优先选同一件能看清的实物，先比较它在两个视角中较小的可见像素面积，再比较两者之和。如果两图各自只能看见不同的实例，则分别标注各自能看见的那一件。某种物料在当前视角完全被遮挡时，名称只在“其他物料（本视图未标点）”中出现一次。S11 的 30 个物料实例在每张图上对应门板、左支架和右支架三个标注。[S11 俯视图](S11/top.png) · [S11 斜视图](S11/oblique.png)

已装盘的物料从有初态绑定的槽内实物中选取，图上的 W 编号对应其物料模板。如果标注的是发布模型中绑定的模板样件，图例会附“样件”。已装入载具的每件实物仍分别记录 `material_name`、类别和模板编号。阶段一请求中代表件的 `marked_views` 给出可查到该编号的视角，订单数量和库存按各件的身份读取。

生成器按 GLB 指纹和源实例从模型目录取名，再用术语表对齐订单用词。例如 S10 的 `Piston` 按订单称作“活塞”，S02 复用同一外形的两种物料分别称作“下层阶梯车削件”和“上层阶梯车削件”。术语表只登记物料名称，设备选择和加工顺序由模型结合订单及现场观测推理。[发布模型目录](../../../apps/public/modles/scene-models.json) · [物料术语表](material-names.json)

**输入的区别。** 确定性组复用原始 `tasks.json`：S01 保留按类别指定的目的地和自由选臂条件，S02–S18 保留原任务书中的验收条件。模糊订单只保留产出、数量、产品组成、层序、姿态等生产要求，设备分工和具名工位留给规划器。S01 的结构化数量与单停约束也明写在自然语言中，其余模糊订单的 `requirements` 为空对象。例如 S12 只要求交付五套四种零件组成的紧固总成，原组明示的取件者、取放点及紧固工位都从模糊订单移除。[S12 原订单](S12/tasks.json) · [S12 模糊订单](S12/tasks.vague.json)

当前运输链方法对两类订单使用相同的双图、实体与能力、载具容量与占用、已声明连接，只切换订单原文。参考任务书用于离线评测，第二阶段再查询已标定点、坐标系和设备契约。[请求投影](../algorithm/src/stage1/planner.py)

模糊订单强调产品交付结果。例如 S16 保留每盘三层、层间垫板和缠膜数量，放开每次抓几箱的规定。S18 保留装箱数量和满盘停车目标，放开具体机械臂、逐件交替的调度方式和停车点编号。因此，与参考工艺分配不同的方案需要按模糊订单本身另验。

## 场景观测 `scene.json`

下表是 [S01 完整样本](S01/scene.json)的磁盘格式。第一阶段的请求构造器从中选取路线所需字段；第二阶段还需查询工作台的源几何与运动学数据。

| 字段与类型 | 含义与 S01 示例 |
| --- | --- |
| `scene_id: string`、`model_sha256: string`、`description: string` | 场景身份、源 GLB 文件的 SHA-256 和中性的布局说明。场景及订单的 `scene_id` 相同 |
| `instances: object` | 键为类型字母加编号。值含 `instance_id, device_type, asset_kind, locations`。有契约的观测实体提供 `skill_ref`，物料、载具和工作台另有 `display_name`。例如 S01 的 `C1` 是输送带，其具名点包含 `C1.entry` 与 `C1.exit`。源节点和绑定名见同场景的 `id-map.json` |
| `id_namespace: object` | `scheme` 为 `type-index/1`，`map_sha256` 绑定本场使用的映射表内容 |
| `skills: object` | 以 `skill_ref` 为键，每项有 `device_type` 和 `behaviors`。行为按 ID 索引，含可读 `name`、`requires: string[]` 和 `completion: string[]`。旧路线实验投影此摘要。工步方法从对应实例的结构化契约、已发布行为及几何生成候选转移 |
| `slots: array` | 槽位标明 `slot_id, category, carrier, material_template`。有 GLB 绑定的槽位可在映射表的 `slot_nodes` 中反查。空托盘可通过 `source_device` 或 `source_devices` 声明来料。S01 的十二个槽位属于同一托盘模板 |
| `initial: object`、`environment: array` | 初态含 `existing_carrier, carrier_template, placement`。供料记录以 `source_device/target` 表达，散件收料用 `sources`，空盘回收用 `source`，各记录以 `kind` 区分 |
| `connections: array` | 元素有 `id, a, b`。每端包含 `instanceId, interfaceId, role, locations`。两端描述物理接合，输送方向由具名入口、出口和设备声明确定 |
| `drive_groups: object` | 各组含 `members: string[]` 和 `mode`。S01 的 `D1` 包含 C4、C1，模式为 `coupled_motion` |
| `views: array` | 依序给出 `top`、`oblique`。每项含图名、尺寸、相机方向、实际 PNG 的 `sha256` 和可见实例的 `instance_id, anchor_px, visible_pixels`。物料记录的 `material_representative` 表示该件是否画了引线。模板的锚点及像素数取自单件，可追溯到槽内实物时附 `sample_id` |

S01 中，从 C4 出口到 C1 入口的物理接缝对应同一条连接。

```json
{
  "id": "E1",
  "a": {"instanceId": "C4", "interfaceId": "end_positive_x", "role": "conveyor_end", "locations": ["C4.exit"]},
  "b": {"instanceId": "C1", "interfaceId": "end_negative_x", "role": "conveyor_end", "locations": ["C1.entry"]}
}
```

## 任务清单 `tasks.json`

顶层是数组，每项含唯一 `task_id`、`scene_id`、自然语言 `instruction` 和结构化 `requirements`。自然语言与结构化要求应一致。以下是可直接用于现有 S01 求解器的订单格式。[完整任务清单](S01/tasks.json)

```json
[
  {
    "task_id": "S01-sort-001",
    "scene_id": "S01",
    "instruction": "处理三盘，每盘六件 A 类和六件 B 类。每盘在分拣区只停一次。A 件交付 C3.exit，B 件交付 C2.exit，每件交付一次。空盘从 C1.exit 退出，搬运设备由规划器选择。",
    "requirements": {
      "pallet_count": 3,
      "items_per_pallet": {"A": 6, "B": 6},
      "delivery_targets": {"A": "C3.exit", "B": "C2.exit"},
      "deliveries_per_item": 1,
      "sorting_stops_per_pallet": 1,
      "empty_pallet_target": "C1.exit",
      "handler_selection": "planner"
    }
  }
]
```

S01 保留原分拣订单，由规划器选臂。S02–S18 的 `requirements.expected` 与 `requirements.all` 取自工作台独立任务书。S12 原始订单的文字描述四路并发进料、五个工区和五套完整轮毂，具体取件者与工位记录在结构化的 `requirements.all[].installation` 中。当前第一阶段只取 `instruction` 原文。[S12 订单](S12/tasks.json)

S18 的初版订单只写了每盘六件，整单总盘数无法由单盘容量推出。2026-12-12 在原始订单文字中补充同一场景目标订单已给出的二十四个纸箱和四只托盘。历史原文及实验输入保存在 `stage1-process-steps-v7-original/inputs.zip`。补充项只含数量，规划时仍逐份独立读取订单。[当前原始订单](S18/tasks.json) · [数量来源](S18/tasks.vague.json)

## 两阶段如何使用这些输入

1. **工步规划**先从订单、物料与初态清单解析目标，再用设备契约和世界系几何检索候选转移。编排请求附双图并只接受候选编号，程序验证每批的工步依赖、数量和目标，输出 `steps.json` 及阶段二路线。历史运输链作为 `--method transport-chains` 对照。[工步技能](../algorithm/docs/skills/compose-process-steps/SKILL.md) · [实验与输入边界](../README.md#第一阶段工步实验)
2. **点位求解**结合路线和对应工作台场景的具名点、发布契约、GLB 与编译几何。S01 默认隐藏参考分拣坐标并求解共享停位，点表使用世界系。S02–S18 按千问选定的用途解析具名点、接口或点组，将有确定姿态的派生点换算到世界系，随工件或托盘运动的局部点标明自身参考系。位置单位均为米，`intent.json` 可用于离线复算。[S01 搜索需求](../algorithm/results/S01/stage2/intent.json) · [S03 双臂交接点表](../algorithm/results/S03/stage2/result.json)

在 `test/test2/algorithm` 下运行 `python -B -X utf8 main.py prepare --all` 可重建 18 场的编号、双视图与订单。用 `--scene S02` 可单独重建一场。历史实验图与模型原文使用当时的编号，可通过本场映射对读。[批量规划与验证](../README.md#启动算法)
