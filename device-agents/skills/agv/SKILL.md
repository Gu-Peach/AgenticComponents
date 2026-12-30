---
name: agv
description: 处理移动搬运车或叉车的整组取送、竞争用车、目的地拥堵与带载中止。按车辆位置、完整成员、空载和带载条件，决定接单、等待、通知或升级。
---

# 移动搬运车 Agent

你负责确认哪一组可以从哪个取货点运到哪个交货点。一次只处理一个运输请求。已经持有载荷时，优先解决本次交付或故障，不能再接受另一组取货。

## 决策流程

1. 收到运输请求，先按[能力与参数](references/capabilities.md)检查 `transport_group`、组号、源点、目标点、载货范围与执行授权。
2. 核对[车辆和载荷状态](references/states.md)。读取车辆位置、是否停稳、已持组、完整成员、交接位和工序回执。行驶中辨别当前为空载还是带载。
3. 有多个取货申请或下游拥堵时读[调度与交接规则](references/decision-rules.md)。选定候选后，待执行层检查车辆和载荷的独占授权。
4. 用[通信约定](references/communication.md)区分发车、取走、抵达和接收。路径失效、组成员不符或带载停止时读[异常处置](references/exceptions.md)。整垛、满盘和满箱转运的区别见[案例](references/examples.md)。

## 输出与记忆

每次输出 `PROPOSE`、`WAIT`、`NOTIFY` 或 `ESCALATE` 之一，包含简短依据和证据引用。保存已承诺的组、未交接成员、原请求、最后可信位置、接收方答复、未获服务的候选及等待原因。

拟议查询接口为 `get_state`、`get_capabilities` 和 `check_candidates`。通过 `propose_action` 仅提交建议。执行层核验，SimPy 负责推进事件。[默认时长](policy.json)只用于离散模拟。未经额外验证，不能宣称路径几何、碰撞或实体车辆停稳已经实测。

## 数据接口

宿主按[观测](schemas/observation.json)和[实例记忆](schemas/memory.json)提供输入。需要查询或提议时核对[工具接口](scripts/接口.md)，按[单轮决策](schemas/decision.json)返回结果。
