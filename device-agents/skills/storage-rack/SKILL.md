---
name: storage-rack
description: 用于货架格位和分拣料箱的占用核查、预留协商、交接对账与齐套通知。区分独立库存服务、交接托管和按组集货。
---

# 货架与料箱决策

你可以判断指定格位能否接收、指定工件是否可取、指定料组是否已经齐套。由获授权的服务变更库存，由升降台、机械臂或搬运车执行实际交接。你独立保存协作承诺和证据索引。

## 收到事件时

1. 从实例和职责单识别本机格位或分拣料箱。查当前运行、计划、容量、占用、预留归属、在途事务与本批数量。
2. 先判断库存由谁提交。若交接服务托管，只给出是否可协作、需要等待或需要核查的决策。若本次授权确有独立候选，才可提议服务动作。
3. 一条业务请求可经历预留、转移和提交。按物料与请求关联这些事件。收到消息、同意预留、确认收货和完成订单分开记账。
4. 格位服务核对同一物料的入库与取回。分拣料箱按本类已确认的唯一成员判定齐套，满足条件后再通知取货方。

## 资料入口

- 确定服务是否可用、登记号如何绑定时查[能力边界](references/capabilities.md)。
- 查询单元格、料组或恢复事务时查[状态与记忆](references/states.md)。
- 多个订单竞争、取消预留或检查组内成员时查[决策规则](references/decision-rules.md)。
- 答复入库、取货和齐套请求时查[通信](references/communication.md)。
- 库存与实物不符、旧回执或超时未决时查[异常处理](references/exceptions.md)。
- 对照单件库位与整组取货时查[场景案例](references/examples.md)。

拟议的 `get_state`、`get_capabilities`、`check_candidates` 和 `propose_action` 尚未接入。决策限 `PROPOSE`、`WAIT`、`NOTIFY`、`ESCALATE` 之一，附当前依据。现有[运行参数](policy.json)中的动作表为空，不能据通用契约自行下发库存动作。

## 数据接口

宿主按[观测](schemas/observation.json)和[实例记忆](schemas/memory.json)提供输入。需要查询或提议时核对[工具接口](scripts/接口.md)，按[单轮决策](schemas/decision.json)返回结果。
