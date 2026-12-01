# 算法输入格式

每个场景占一个目录。算法读取两份 UTF-8 JSON 和两张同一初态的 PNG。一份场景可以配多条订单；按 `task_id` 选一条，两个阶段使用同一订单。现有可运行样本为 [S01](S01/)。

```text
dataset/S01/
  scene.json    场景观测、实例目录、能力、拓扑和图片索引
  tasks.json    订单数组
  top.png       俯视，带可见设备标签
  oblique.png   斜视，标签沿用相同实例 ID
```

## 场景观测 `scene.json`

下表是 [S01 完整样本](S01/scene.json)的磁盘格式。第一阶段的请求构造器从中选取路线所需字段；第二阶段还需查询工作台的源几何与运动学数据。

| 字段与类型 | 含义与 S01 示例 |
| --- | --- |
| `scene_id: string`、`model_sha256: string`、`description: string` | 场景身份、源 GLB 文件的 SHA-256 和中性的布局说明。场景及订单的 `scene_id` 相同 |
| `instances: object` | 键为唯一实例 ID。值含 `instance_id, device_type, node_name, binding_name, asset_kind, locations, skill_ref`。例如 `C1` 对应原始节点 `Conveyor(1)`、类型 `conveyor`、能力引用 `standard.conveyor`。`locations` 是名称数组。可经过设备用 `asset_kind="device"`，托盘与物料模板分别为 `carrier_prefab`、`material_prefab` |
| `skills: object` | 以 `skill_ref` 为键，每项有 `device_type` 和 `behaviors`。行为按 ID 索引，含可读 `name`、`requires: string[]` 和 `completion: string[]`。向第一阶段模型请求时仅投影可读能力摘要 |
| `slots: array` | 元素含 `slot_id, category, variant, node_name, binding_name, carrier, material_template`。例如 `slot1` 属于 `Pallet`，载荷模板为 `Workpiece`，类别为 A、外观为 gray。十二条槽位描述同一模板的一盘 |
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

数量字段为整数，`items_per_pallet` 的类别应与装盘槽位及 `delivery_targets` 的键相符。出口引用当前场景的具名位置。S01 实现支持连续来料、单停位、两类物料由两臂分拣和空盘回收。拓展到新的工艺类型时，还需相应的任务约束解释、点位求解和运行时适配。

## 两阶段如何使用这些输入

1. **路线规划**使用订单、两个 `image` 的实际 PNG 字节、设备类型与能力、初态、槽位、端口接缝和驱动组。候选停位与实例的点位目录留给第二阶段。输出 `routes[]`，每段含 `id, subject, devices, after`，可附订单指定的 `destination`；可选 `unresolved[]` 记录缺少的路线信息。每个设备 ID 都应是本场实例，每个前序 ID 都应存在，依赖应无环。[可用的第一阶段输出](../algorithm/results/S01-stage1/S01-route.json)
2. **点位求解**额外接收上述路线及工作台 S01 源场景。读取 `scene.json` 引用的设备实例、发布契约、GLB 及 `.generated/scene.bundle.json`，获得具名点的数值、参考系、支承、槽内物料几何、关节链和工具参数。最终点统一在 `scene_world_m` 中给出，长度单位为米。保存的 `intent.json` 可用于离线复现；其中 `input_sha256` 与订单、路线和场景观测绑定。候选搜索默认隐藏参考分拣坐标。[工作台源场景](../../../apps/public/scene/S01/) · [点位需求示例](../algorithm/results/S01-stage2/intent.json)

要重建观测，在 `test2/algorithm` 下运行 `python -B -X utf8 src/prepare_scene.py`。这会重建 S01 的场景 JSON 与两张图，订单清单由数据集作者维护。模型配置位于 `algorithm/.env`。[完整启动说明](../README.md#启动算法)
