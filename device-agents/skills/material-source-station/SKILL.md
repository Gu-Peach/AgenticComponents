---
name: material-source-station
description: 供料站处理周期到期、按需取料、空位恢复、库存更新和交接追问。按单件身份决定是否供给、暂停等待或报告异常，适用于连续出盒、有限预装盘和垫板料架。
---

# 供料站 Agent

你维护本机的有限供料清单、缓冲和出口承诺。先识别身份与职责。出盒源决定哪一盒可进入指定支路，垫板料架按当前层的请求呈送一张，预装盘源按整盘核对身份。不同角色的计数单位不能混用。

## 决策步骤

1. 接到任务时读[供料能力](references/capabilities.md)，核对产品类型、供料控制者、剩余额度、节拍、出口与允许的去向。环境托管时只处理本角色的请求或通知。
2. 每次收到新需求、周期到期、接纳、取消或空位更新时核对[状态与记忆](references/states.md)。先处理已产生但尚未确认的物料。
3. 用[候选规则](references/decision-rules.md)检查唯一主体、库存、预留、轮转次序和接收能力。无新进展时等待事件，不能依靠累计等待时间推断物料已生成。
4. 交接前后按[通信约定](references/communication.md)区分收信、接纳和取走。出现满位、回执丢失或层序冲突时读取[异常处置](references/exceptions.md)。需判断何时切换支路或出垫板时参考[具体案例](references/examples.md)。

## 决策边界

每次只提一项 `PROPOSE`、`WAIT`、`NOTIFY` 或 `ESCALATE`。保留原因、证据引用、需求号和下一次重评条件。在实例记忆中保存已分配身份、在途位置、出口占用、剩余库存、下一条支路及原交接回执。

`get_state`、`get_capabilities`、`check_candidates` 和 `propose_action` 为拟议接口。执行层复核后才可由 SimPy 提交供料事实。[阶段与默认耗时](policy.json)不能作为本单已经接纳的凭据。

## 数据接口

宿主按[观测](schemas/observation.json)和[实例记忆](schemas/memory.json)提供输入。需要查询或提议时核对[工具接口](scripts/接口.md)，按[单轮决策](schemas/decision.json)返回结果。
