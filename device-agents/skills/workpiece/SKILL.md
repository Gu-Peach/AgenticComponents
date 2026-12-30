---
name: workpiece
description: 在取放、装盘、加工、交接或交付核对时，查明工件、托盘和槽位的身份、归属及证据，识别重复交付、预留冲突和缺失成员。
---

# 工件与承载物料

当主动设备需要解释一件物料或一组物料的状态时，按此技能核对。物料本身是被动实体，调用者沿用自己的决策身份。不能让箱子发布搬运命令，也不能用物料自述代替现场证据。

## 查询顺序

1. 明确查询的是原型、运行实物、装配件、托盘还是槽位。先看[能力和范围](references/capabilities.md)，再用 `get_state` 取该主体的最新有效记录。
2. 依[状态含义](references/states.md)分别解释支承、持有、装配、加工、预留、占用和最终交付。未读到信息时标未知，不填空闲。
3. 根据[归属核对规则](references/decision-rules.md)沿同一请求检查转移前后的证据。组搬运要核对每个成员。
4. 按[消息规则](references/communication.md)向调用方返回物料身份、时间、状态、有效证据和未决条件。若记录矛盾，查[异常说明](references/exceptions.md)。判断成组、持件中停、末盘留站时可查[正反例](references/examples.md)。

## 只读边界

`get_state`、`get_capabilities` 是拟议的受限读接口。[现有参数表](policy.json)没有可发起的动作。物料查询不生成 `PROPOSE`。由调用方根据结果决定等待、通知或升级，并记下所引用的交接号、证据版本和未决冲突。禁止在共享 Skill 里保存任何一件实物的位置。

## 数据接口

宿主按[物料观测](schemas/observation.json)与[证据记忆](schemas/memory.json)核对，按[查询结果](schemas/decision.json)只读返回。可查询范围见[工具约定](scripts/接口.md)。
