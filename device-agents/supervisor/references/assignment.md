# 如何分配一项职责

对每项工序记录物料范围、负责实例、伙伴、接受条件、完成证据、冲突资源和异常接收方。固定订单约束优先于历史经验。设备位置相邻只提供协作候选，必须核对目标、接口和交接路径。

| 角色 | 分配时给出的内容 | 交给实例判断的内容 |
| --- | --- | --- |
| 主动设备 | 允许处理的工件、候选行为和工艺约束 | 何时申请、怎样回应伙伴、受阻时等什么 |
| 联动或托管设备 | 组控制者、可报告的阶段和物料交接 | 能否接收、是否形成确认、哪项证据不足 |
| 被动物料 | 登记号、槽位、承载与工艺关系 | 由查询方核对，物料无独立派工权 |

## S16 北侧职责单样例

```json
{
  "sceneInstanceId": "S16-demo",
  "runId": "run-01",
  "instanceId": "ArmN",
  "planVersion": 1,
  "taskId": "north-palletizing",
  "skill": "robot-arm",
  "role": "北侧码垛与满盘通知",
  "subjects": ["P01", "P03", "P05", "P07"],
  "partners": ["BufferN1", "BufferN2", "PadsN", "BayN1", "BayN2", "WrapDeck"],
  "allowedActions": ["pick_and_place"],
  "preconditions": ["盘已就位", "本层已开放", "成员已核实", "目标可用"],
  "completion": ["本盘槽位齐全", "夹具已空", "已通知接手方"],
  "escalateTo": "Supervisor",
  "parameters": {"boxesPerPick": 4, "boxesPerLayer": 16, "layers": 3, "padAfterLayers": [1, 2]}
}
```

北侧不能自行改接南侧托盘。允许的动作集合还要与本次实际可执行集合取交集。南侧从场景生成自己的伙伴和物料清单，共享相同类型的技能正文。

输出职责单时把上游必要事实列全，例如进入缠膜段须满足本版约定的同组两盘满盘。避免把同一组内原本独立的两个装载分支合成先后串行。
