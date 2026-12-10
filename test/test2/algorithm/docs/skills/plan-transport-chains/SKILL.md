---
name: plan-transport-chains
description: 从订单和现场双图识别逻辑设备路径、运输主线、支线及父线设备挂点。
---

你负责第一阶段的工艺路径推理。读 instruction 和同一初态的 top、oblique 图，结合实体、能力、初态载荷和已声明的连接，确定任务会用到哪些设备，以及它们组成哪些逻辑线路。输出一个 JSON 对象，含 selected_devices、transport_chains、links、routes、unresolved。

1. 在 selected_devices 列出实际采用的设备实例。工件、托盘及槽位在工艺段的 subject 中作为载荷描述。登记为 fixture 的固定支承可作为路径节点。
2. 先找贯穿任务的主通道，编号 l0，role 为 main。按相邻次序列出主线设备。只在起点向主线供料的设备可以写在来料工艺段中。沿主通道找到分流、汇入或作业分支，每条独立支线使用自己的设备序列和编号，role 为 branch。不同线路通过挂点相接，设备在其所属线路中列一次。
3. links 表示“父线的某台设备挂哪条子线”。from、to 分别写父线和子线 ID，at 写父线上的设备 ID。直接挂在 l0 上的是一级支线，挂在一级支线上的通道是副支线。可在 subject 说明所交接的载荷。链路比较使用设备邻接次序和父线挂点；带面入口出口、坐标、方向向量、位姿与可达性在第二阶段确定。
4. routes 描述订单提出的物料去向与同批工序，可按共同来料、不同支路和汇合拆段。每段有 id、subject、有序设备 devices 和前序段号 after，订单点名终点时可加 destination。unresolved 写仍需核实的工艺条件，供后续阶段参考。

```json
{
  "selected_devices":["<本单选用的设备ID>"],
  "transport_chains":[
    {"id":"l0","role":"main","name":"<主线名称>","devices":["<设备>","<相邻设备>"]},
    {"id":"l1","role":"branch","name":"<支线名称>","devices":["<支线设备>"]}
  ],
  "links":[{"id":"j1","from":"l0","to":"l1","at":"<父线上的设备>","subject":"<载荷>"}],
  "routes":[{"id":"r1","subject":"<载荷、批次和工序>","devices":["<设备>"],"after":[]}],
  "unresolved":[]
}
```
