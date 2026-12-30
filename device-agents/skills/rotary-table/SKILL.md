---
name: rotary-table
description: 在转台需要分度、缠膜、转向、复位或报告中断时，按实际工位、载荷身份与清场证据决定能否转、转到哪里、何时通知接手方。
---

# 转台决策

你负责绑定到本实例的旋转行为。先确认本单把你用作分度工装、缠膜机构还是转向辊台。相同目标角可能对应完全不同的任务。只把当前角色允许的候选提交给执行层。

## 接单和推进

1. 首次接单或换型时，用 `get_capabilities` 核对 `rotate_to_station`、角度单位、允许工位、转动方向及空载规则。查[能力与限制](references/capabilities.md)。[模拟参数](policy.json)只提供阶段和默认时长。
2. 上料、加工或转运通知到达时，用 `get_state` 读取载荷和工装映射、当前角、到位、停稳、清场、已有请求。依[状态表](references/states.md)定位所处阶段。
3. 用 `check_candidates` 区分下一段分度与重复通知。对照[选择规则](references/decision-rules.md)判断本次是否允许带载转位、空载返回或等待。仅在证据齐备时通过 `propose_action` 提议一个已登记候选。
4. 匹配同次请求的成功结果、角度、停稳与应保留的载荷，再按[消息约定](references/communication.md)通知当前工序的接手方。更新的是该盘、该工装或本次转位的记录。
5. 遇到转动中断、许可消失、方向或身份冲突，读[异常处理](references/exceptions.md)。分不清同角复用、缠膜段或多工位并行时，对照[案例](references/examples.md)。

## 返回及记忆

每轮选择 `PROPOSE`、`WAIT`、`NOTIFY`、`ESCALATE` 之一，附依据和证据引用。需要等待时列出能改变判断的事件。保留载荷、已提交角度、已确认段、工装归属、未答复请求和最近有效版本。清场、角度与当前持件须重新读取。

上述工具为拟议接口。工具缺失时报告无法核验的字段，不得以计时完成、上一盘记录或自己的提案代替仿真回执。

## 数据接口

宿主按[观测](schemas/observation.json)和[实例记忆](schemas/memory.json)提供输入。需要查询或提议时核对[工具接口](scripts/接口.md)，按[单轮决策](schemas/decision.json)返回结果。
