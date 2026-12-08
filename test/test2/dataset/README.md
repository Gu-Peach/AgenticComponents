# 算法输入格式

S01–S18 各占一个目录。每个场景有两种订单，共用一份场景观测和一对同一初态的 PNG。每次运行的两个阶段使用同一个订单。[双输入对照结果](../algorithm/results-input-comparison/README.md) · [原实验](../algorithm/results/README.md)

```text
dataset/S01/
  scene.json    场景观测、实例目录、能力、拓扑和图片索引
  tasks.json        确定性组，原始订单数组
  tasks.vague.json  模糊组，生产目标订单数组
  top.png       俯视，带可见设备标签
  oblique.png   斜视，标签沿用相同实例 ID
```

**输入的区别。** 确定性组复用原始 `tasks.json`：S01 保留按类别指定的目的地和自由选臂条件，S02–S18 保留原任务书中的验收条件。模糊订单只保留产出、数量、产品组成、层序、姿态等生产要求，设备分工和具名工位留给规划器。S01 的结构化数量与单停约束也明写在自然语言中，其余模糊订单的 `requirements` 为空对象。例如 S12 只要求交付五套四种零件组成的紧固总成，原组明示的取件者、取放点及紧固工位都从模糊订单移除。[S12 原订单](S12/tasks.json) · [S12 模糊订单](S12/tasks.vague.json)

模糊组的观测投影保留双视图、可见实例、能力、初态、物理连接、基础供收口与联动组。库位的预指定进出设备、槽位绑定的供料器及复合配置中预排的路线不进入该组请求。第二阶段仍可查询已标定点、坐标系和设备契约。完整的运行时参考任务书在统计参考一致性时单独读取。[请求投影](../algorithm/src/stage1/planner.py)

模糊订单强调产品交付结果。例如 S16 保留每盘三层、层间垫板和缠膜数量，放开每次抓几箱的规定。S18 保留装箱数量和满盘停车目标，放开具体机械臂、逐件交替的调度方式和停车点编号。因此，与参考工艺分配不同的方案需要按模糊订单本身另验。

## 场景观测 `scene.json`

下表是 [S01 完整样本](S01/scene.json)的磁盘格式。第一阶段的请求构造器从中选取路线所需字段；第二阶段还需查询工作台的源几何与运动学数据。

| 字段与类型 | 含义与 S01 示例 |
| --- | --- |
| `scene_id: string`、`model_sha256: string`、`description: string` | 场景身份、源 GLB 文件的 SHA-256 和中性的布局说明。场景及订单的 `scene_id` 相同 |
| `instances: object` | 键为唯一实例 ID。值含 `instance_id, device_type, node_name, binding_name, asset_kind, locations, skill_ref`。例如 `C1` 对应原始节点 `Conveyor(1)`、类型 `conveyor`、能力引用 `standard.conveyor`。`locations` 是名称数组。可经过设备用 `asset_kind="device"`，托盘与物料模板分别为 `carrier_prefab`、`material_prefab` |
| `skills: object` | 以 `skill_ref` 为键，每项有 `device_type` 和 `behaviors`。行为按 ID 索引，含可读 `name`、`requires: string[]` 和 `completion: string[]`。向第一阶段模型请求时仅投影可读能力摘要 |
| `slots: array` | 槽位标明 `slot_id, category, carrier, material_template`。已装料且有节点绑定时还提供 `node_name, binding_name`。空托盘可通过 `source_device` 或 `source_devices` 声明来料。S01 的十二个槽位属于同一托盘模板 |
| `initial: object`、`environment: array` | 初态含 `existing_carrier, carrier_template, placement`。供料记录以 `source_device/target` 表达，散件收料用 `sources`，空盘回收用 `source`，各记录以 `kind` 区分 |
| `connections: array` | 元素有 `id, a, b`。每端包含 `instanceId, interfaceId, role, locations`。两端描述物理接合，输送方向由具名入口、出口和设备声明确定 |
| `drive_groups: object` | 各组含 `members: string[]` 和 `mode`。例如 `mainline` 的成员为 C1、C2，模式为 `coupled_motion`。驱动联动和物理接合分别记录 |
| `views: array` | 当前入口依序要求 `top`、`oblique`。每项含 `view, image, width, height, camera_direction_from_target, visible`。图片路径相对于样本目录。可见记录含 `instance_id, anchor_px: [x,y], visible_pixels`，像素原点在左上角；遮挡时允许同一设备仅出现在一个视角 |

C1 与 C2 的接缝在输入中表示如下。第一阶段用它理解物料会沿两段带面通过。

```json
{
  "id": "C1-C2",
  "a": {"instanceId": "C1", "interfaceId": "end_positive_x", "role": "conveyor_end", "locations": ["C1.exit"]},
  "b": {"instanceId": "C2", "interfaceId": "end_negative_x", "role": "conveyor_end", "locations": ["C2.entry"]}
}
```

## 任务清单 `tasks.json`

顶层是数组，每项含唯一 `task_id`、`scene_id`、自然语言 `instruction` 和结构化 `requirements`。自然语言与结构化要求应一致。以下是可直接用于现有 S01 求解器的订单格式。[完整任务清单](S01/tasks.json)

```json
[
  {
    "task_id": "S01-sort-001",
    "scene_id": "S01",
    "instruction": "处理三盘，每盘六件 A 类和六件 B 类。每盘在分拣区只停一次。A 件交付 C4.exit，B 件交付 C3.exit，每件交付一次。空盘从 C2.exit 退出，搬运设备由规划器选择。",
    "requirements": {
      "pallet_count": 3,
      "items_per_pallet": {"A": 6, "B": 6},
      "delivery_targets": {"A": "C4.exit", "B": "C3.exit"},
      "deliveries_per_item": 1,
      "sorting_stops_per_pallet": 1,
      "empty_pallet_target": "C2.exit",
      "handler_selection": "planner"
    }
  }
]
```

S01 保留原分拣订单，由规划器选臂。S02–S18 的 `requirements.expected` 与 `requirements.all` 分别取自工作台同场景独立任务书的数量、物料身份和验收条件。订单已经指定的设备、层序、加工接口或交付端按原值保留。统计自主设备选择能力时需考虑这些约束。例如 S12 的订单已明确四条来料支路的取件者和工位。[S12 订单](S12/tasks.json)

## 两阶段如何使用这些输入

1. **路线规划**使用订单、两个 `image` 的实际 PNG 字节、设备类型与能力、初态、槽位、端口接缝和驱动组。候选停位与实例的点位目录留给第二阶段。输出 `routes[]`，每段含 `id, subject, devices, after`，可附订单指定的 `destination`；可选 `unresolved[]` 记录缺少的路线信息。每个设备 ID 都应是本场实例，每个前序 ID 都应存在，依赖应无环。[可用的第一阶段输出](../algorithm/results/S01/stage1/S01-route.json)
2. **点位求解**结合路线和对应工作台场景的具名点、发布契约、GLB 与编译几何。S01 默认隐藏参考分拣坐标并求解共享停位，点表使用世界系。S02–S18 按千问选定的用途解析具名点、接口或点组，将有确定姿态的派生点换算到世界系，随工件或托盘运动的局部点标明自身参考系。位置单位均为米，`intent.json` 可用于离线复算。[S01 搜索需求](../algorithm/results/S01/stage2/intent.json) · [S03 双臂交接点表](../algorithm/results/S03/stage2/result.json)

在 `test2/algorithm` 下运行 `python -B -X utf8 src/prepare_scene.py --scene S17` 可重建该场景的观测与双图，现有订单可独立维护。模型配置位于 `algorithm/.env`。[批量规划与验证](../README.md#启动算法)
