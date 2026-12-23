# 研究点三 · 数据来源与分项实验清单

[任务基线](../docs/研究.md) · [方法与验收方案](../docs/研究点三方案评估与实验设计.md)

每个场景共用模型、设备实例、契约、订单、工步、点位和独立任务书。**3.1 的一条样本是一份生成任务，3.2 是一份待检查程序，3.3 是一份固定程序在某个工况下的一次测试。** 同一订单可以产生多份候选程序，一份程序也可对应多个工况。用来源 ID 和哈希关联，不复制三套场景。

## 本轮已交付数据

| 文件 | 内容与使用范围 |
|---|---|
| [generation.jsonl](generation.jsonl) · [public-inputs.zip](public-inputs.zip) | 37 个任务输入，含 18 个原始任务、1 个 S06 低箱正例、12 个批量变更和 6 个能力缺失输入。模型仅接收本地生成器输入的[字段投影](../algorithm/ac3/generation/prompts.py)。 |
| [upstream.zip](upstream.zip) | 可恢复本轮引用的 v3 工步、逐批记录、映射、点表、几何请求及轨迹。工作台 GLB 和契约仍使用仓库原件。 |
| [labels.jsonl](labels.jsonl) · [evaluation-only.zip](evaluation-only.zip) | 独立验收预期、阻断类别和各任务的完整验收目标。 |
| [repair.jsonl](repair.jsonl) · [defect-labels.jsonl](defect-labels.jsonl) | 24 份受控缺陷和 241 份去重自然失败记录。受控缺陷全量及其中 18 份有源码的自然失败用于七组配对，共 294 条结果。标签独立保存。 |
| [conditions.jsonl](conditions.jsonl) · [robustness.jsonl](robustness.jsonl) | 工况定义及实际程序配对，共 77 个任务与程序组合、240 条测试记录。每次独立世界最多 500,000 步，仿真步长 1/60 秒。 |

实际生成源码、匿名初稿、各轮修改和独立回执按索引存入[实验归档](../results/2026-12-15/evidence.zip)的 `study/` 和 `physical/`。受控缺陷的标签和原始参考程序不进入在线提示。

## 1. 共用来源索引

以 [v10 工步](../../test2/algorithm/results/stage1-process-steps-v10/实验复盘.md)与 [v3 原布局 Ours](../../test2/algorithm/results/stage2-geometry-v3/summary.md)为首批输入。点场景号看实际工步，点点数看对应点表。点数按记录行计，同一物理位置可重复出现。此表只列上游参考回放。

| 场景 | 工步 | 转移 | 点记录 | 参考核验 | 重点检查 |
|---|---:|---:|---:|---|---|
| [S01](../../test2/algorithm/results/stage2-geometry-v3/S01/upstream/steps.json) | 4 | 17 | [111](../../test2/algorithm/results/stage2-geometry-v3/S01/original/Ours/points.json) | 整单通过 | 联动输送、逐盘分拣和清空退盘 |
| [S02](../../test2/algorithm/results/stage2-geometry-v3/S02/upstream/steps.json) | 7 | 40 | [237](../../test2/algorithm/results/stage2-geometry-v3/S02/original/Ours/points.json) | 整单通过 | 多工位分层装盘 |
| [S03](../../test2/algorithm/results/stage2-geometry-v3/S03/upstream/steps.json) | 3 | 9 | [18](../../test2/algorithm/results/stage2-geometry-v3/S03/original/Ours/points.json) | 整单通过 | 双臂交接、持件及倒置出料 |
| [S04](../../test2/algorithm/results/stage2-geometry-v3/S04/upstream/steps.json) | 7 | 40 | [237](../../test2/algorithm/results/stage2-geometry-v3/S04/original/Ours/points.json) | 整单通过 | 分层卸料与取件次序 |
| [S05](../../test2/algorithm/results/stage2-geometry-v3/S05/upstream/steps.json) | 3 | 15 | [157](../../test2/algorithm/results/stage2-geometry-v3/S05/original/Ours/points.json) | 整单通过 | 机加工后回原槽 |
| [S06](../../test2/algorithm/results/stage2-geometry-v3/S06/upstream/steps.json) | 8 | 84 | [84](../../test2/algorithm/results/stage2-geometry-v3/S06/original/Ours/points.json) | 几何阻断 † | 带载升降与库位交接 |
| [S07](../../test2/algorithm/results/stage2-geometry-v3/S07/upstream/steps.json) | 3 | 19 | [90](../../test2/algorithm/results/stage2-geometry-v3/S07/original/Ours/points.json) | 整单通过 | 双线供料、每槽一件 |
| [S08](../../test2/algorithm/results/stage2-geometry-v3/S08/upstream/steps.json) | 5 | 6 | [8](../../test2/algorithm/results/stage2-geometry-v3/S08/original/Ours/points.json) | 整单通过 | 分度角、工装与焊接接口 |
| [S09](../../test2/algorithm/results/stage2-geometry-v3/S09/upstream/steps.json) | 9 | 19 | [35](../../test2/algorithm/results/stage2-geometry-v3/S09/original/Ours/points.json) | 整单通过 | 装配次序、紧固和工具归还 |
| [S10](../../test2/algorithm/results/stage2-geometry-v3/S10/upstream/steps.json) | 2 | 6 | [101](../../test2/algorithm/results/stage2-geometry-v3/S10/original/Ours/points.json) | 整单通过 | 料箱取件与清空 |
| [S11](../../test2/algorithm/results/stage2-geometry-v3/S11/upstream/steps.json) | 9 | 14 | [23](../../test2/algorithm/results/stage2-geometry-v3/S11/original/Ours/points.json) | 整单通过 † | 多工位分度、工件身份 |
| [S12](../../test2/algorithm/results/stage2-geometry-v3/S12/upstream/steps.json) | 14 | 24 | [36](../../test2/algorithm/results/stage2-geometry-v3/S12/original/Ours/points.json) | 整单通过 | 多路进料与装配依赖 |
| [S13](../../test2/algorithm/results/stage2-geometry-v3/S13/upstream/steps.json) | 10 | 68 | [80](../../test2/algorithm/results/stage2-geometry-v3/S13/original/Ours/points.json) | 整单通过 † | 成排横推与轴行程 |
| [S14](../../test2/algorithm/results/stage2-geometry-v3/S14/upstream/steps.json) | 6 | 16 | [36](../../test2/algorithm/results/stage2-geometry-v3/S14/original/Ours/points.json) | 整单通过 | 双机交替、同件加工回执 |
| [S15](../../test2/algorithm/results/stage2-geometry-v3/S15/upstream/steps.json) | 5 | 13 | [22](../../test2/algorithm/results/stage2-geometry-v3/S15/original/Ours/points.json) | 整单通过 | 装配与双臂焊接 |
| [S16](../../test2/algorithm/results/stage2-geometry-v3/S16/upstream/steps.json) | 37 | 187 | [772](../../test2/algorithm/results/stage2-geometry-v3/S16/original/Ours/points.json) | 整单通过 † | 分组抓取、分层码垛与转运 |
| [S17](../../test2/algorithm/results/stage2-geometry-v3/S17/upstream/steps.json) | 9 | 39 | [132](../../test2/algorithm/results/stage2-geometry-v3/S17/original/Ours/points.json) | 整单通过 † | 跨批库存、分类与集运 |
| [S18](../../test2/algorithm/results/stage2-geometry-v3/S18/upstream/steps.json) | 6 | 95 | [191](../../test2/algorithm/results/stage2-geometry-v3/S18/original/Ours/points.json) | 整单通过 | 双线交替及满盘停车 |
| **合计** | **147** | **711** | **2,370** | **17 场通过、1 场阻断** | 18 个父场景 |

† 对照 v3 各场 `original/Ours/replay.json` 的 `reference_program_sha256` 与 `program_sha256`，这五场在参考回放注入后程序内容有变化。新程序必须在冻结前完成绑定，冻结后核实控制树和生效参数。不得通过沿用注入器给候选程序补写命令。

**版本核对。** 18 场的归档订单、工步与逐批记录已和 v10 对照，编号映射、GLB 和独立任务书指纹与 v3 记录相符。工步和逐批计划按[规范化 JSON](../../test2/algorithm/src/artifact_io.py)计算内容摘要，编号映射及模型按[原文件字节](../../test2/algorithm/src/stage2/problem.py#L201)核对。正式运行前另冻结当前发布契约、设备配置、评分器、引擎、模型与提示版本，避免将不同运行环境的回执合并。

### 输入隔离

| 分区 | 可用材料和处理 |
|---|---|
| 可见的任务与规划 | 读取 [S01 订单](../../test2/algorithm/results/stage2-geometry-v3/S01/upstream/input.json)、工步图、[逐批记录](../../test2/algorithm/results/stage2-geometry-v3/S01/upstream/execution.json)和点表的必要字段。保留数量、物料、分类、必要工序、去向和时序要求。区分生产要求和原先要求输出路线的提示语，保存原文与投影差异。 |
| 可查询的能力 | [场景观测](../../test2/dataset/README.md#L66)和[设备算子](../../test2/algorithm/docs/skills/device-skill-operators.json)用于查找能力。由 `device/<实例>.json` 的 `contract_ref` 查发布型号、参数、载荷、接口、联动及运行能力。只向生成器提供与本任务关联的结构化信息。 |
| 仅供本地映射与检查 | [S01 编号表](../../test2/algorithm/results/stage2-geometry-v3/S01/upstream/id-map.json)由工作台源编号指向数据集编号。工作台 C2、R1、C4 对应观测 C1、R2、C3。在明确的转换边界转换一次，校验双向映射。`request.json` 仅供核对。 |
| 仅供评测 | 隔离参考 `process.py`、已编译的参考控制树、原始回放、判分程序、缺陷标签、正确补丁、隐藏工况与期望。任务书按需投影给定的生产要求，完整原件保持只读。注意 [S02–S18 的结构化订单](../../test2/dataset/README.md#L106)带任务书派生字段，[DSL 规范](../../../apps/public/specs/dsl.md#L60)内含完整 S08 示例。生成侧使用去示例的语法说明。 |

## 2. 生成清单 · 3.1

**一行一份输入。** `generation.jsonl` 记录任务 ID、父场景、分组、订单与输入指纹。索引中的订单保留原始编号，`public-inputs.zip` 中的投影已转换到工作台编号。方法与采样次数写在运行表，不能把重复采样算成新订单。

- **原始任务。** 18 份全部登记。17 份有参考交付见证，正式评测前复核任务和绑定是否相容。S06 原布局要求正确传递已知几何阻断，另用 [0.30 m 箱高配置](../../test2/algorithm/results/stage2-geometry-v3/S06/variation-01/Ours/points.json)补充仓储交付正例。分别列报。
- **开发样例。** S01、S03、S08 验证联动、交接和工装接口，S06 检验阻断。已参与开发的输入在 18 场汇总中标明。先导代码和答案只供评测与开发诊断。
- **迁移实验。** S01 取 1、2 盘，S03 取 1、3 件，S05 取 2、3 盘，S08 取 1、3 件，S16 取 4、6 盘，S17 取 2、4 张。保留局部工艺点，按订单调整批次归属、实物身份及所需分组。每场另移除一种必需技能，检查确定性准入门槛。12 个批量变更全部有规则程序交付见证。该实验只说明已见工艺上的批量与组合适应性。[构造实现](../algorithm/ac3/datasets/transfer.py)

**首测核对。** S01 在数据集编号中要求 A 到 C3.exit、B 到 C2.exit、空盘到 C1.exit。检查实际使用的托盘停靠点、每盘一次有效分拣到位、每件身份和出口、清空后退盘。按同一托盘的请求与到位回执去重，不能累计静止帧。订单硬约束和工作台[并发测试](../../../apps/tests/assembly/s01-integration.test.ts#L94)的附加断言分列，避免把软偏好计入任务失败。

## 3. 校验修复清单 · 3.2

**一行一份匿名输入。** `repair.jsonl` 记录 `program_id`、`case_id`、初稿来源、指纹、是否形成源码及是否配对。模型未形成可读源码时按原响应计算指纹。独立标签保存已知缺陷类别、设备、技能和变异前的基准指纹。

研究点一的[用例矩阵](../../test1/实验用例矩阵.json)、[归档程序](../../test1/results/2026-12-14/evidence.zip)和[结果表](../../test1/results/2026-12-14/matrix.csv)可以用于校准。按 `confirmed` 批次、`M0` 方法在 S01、S03、S05、S06、S08、S14 中每个输入只取一次。

| 已有输入 | 数量 | 本轮用途 |
|---|---:|---|
| O 原任务与 V1–V3 合法变更 | 6 + 18 | 22 份交付对照用于误拒与回归。S06 原单及改名版本 2 份用于阻断归因。 |
| D1–D4 程序缺陷 | 24 | 归档 `inputs/edits/Sxx-Dn/process.py` 有 24 份。原实现 12 份静态拒绝、1 份准备拒绝、11 份进入运行。新评分器须自行检出。 |
| F1、F2 运行注入 | 12 | 转入 3.3 作候选工况，不算代码缺陷。 |

S06 原始四件任务单列故障归因。正式受控样本均在通过验收的规则程序上新构造，S06 采用已实测可交付的低箱配置。研究点一的 86 项账本负对照仅供复核旧判据。研究点三另对 18 份新回放构造 54 条负对照。

**正式样本。** 收集 3.1 各方法的全部失败初稿，按任务与初稿内容去重后做同稿配对，保留每次出现的原始运行 ID 供端到端计分。另从通过的生成程序构造单因素缺陷及合法替代解。按动作、主体、位置和作用域定位，避免[原变异器](../../test1/experiments/candidates.py#L23)依赖参考节点名称。用 [S01 先导包](../evidence/S01-pilot.zip)的两个超时版本及四个通过版本做评分器自测。公开给修复器前清除能揭示根因的变体名和注释。

## 4. 跨工况清单 · 3.3

**一行一份程序与一条工况。** 先独立登记工况目录，再与符合准入条件的冻结提交配对。`conditions.jsonl` 保存工况参数和预期。`robustness.jsonl` 将任务、程序指纹、冻结包指纹、工况 ID 和工况指纹关联。实际触发、观测、回执、终态和判定见[工况表](../results/2026-12-15/tables/conditions.csv)及原始证据。

| 来源 | 计划覆盖 | 如何计数 |
|---|---|---|
| 所有冻结程序 | 同一名义初态复验 | 每份程序一次，重复一致性检查单列。 |
| 已有参数变化 | S01、S03 两种输送速度，S05、S14 两种机床周期 | 四项候选变化，只配对各自场景。 |
| S01 目标偏移 | −25、0、+25 mm 三档 | 0 与名义记录共用，另两项作为敏感性探测。 |
| 研究点一 F1、F2 | 六场共 12 项旧反馈、错身份、并发失败或取消 | 逐例确认触发器能作用于新程序。未触发单列，禁止按原场景编号直接推定合规。 |
| 工作台独立停止试验 | S03 接收臂悬持，S08 分度中、加工中取消 | 与 F2 逐项比较设备、持有者与物理阶段，等价事件只计一次。不同事件分别预设停稳或持件待人工。 |

首批工况数取决于通过准入的冻结程序和每场适用条件。不能把研究点二的 48 项配置全部当成整单工况，其中 10 项仅做导航。运行前固定分母并列出适用条件。生成失败或未通过名义验收的原任务仍由端到端表追踪。

## 5. 串联一条 S01 样本

1. 生成清单固定 `s1/t7` 的 `t7.stop.7`、三盘订单与两条分拣支路。首稿的动作、参数、树和哈希一起归档。
2. 若首稿卡在空盘退出，修复清单保留同一哈希。对照两臂是否撤离以及本盘 12 件交付证据。修改后生成新哈希，全量复验。若首稿已通过，保留原哈希并记零次修复。
3. 将首个通过版本与本场工况配对。每项回放前复核程序哈希，分别记录参数变化与真实触发。程序或绑定被意外改写时将本次结果标记为实验配置错误。
4. 最终仍按原始生成尝试计一次端到端结果。人工缺陷、同一程序的不同工况及重复回放分别留在对应的独立实验中。
