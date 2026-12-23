# 研究点一论文导读 · 怎样比较工艺表示并验证执行结果

[第二章实验](../README.md) · [配对输入](../dataset/workbench/实验用例矩阵.json) · [实测证据](../results/README.md) · [BibTeX 引文](references.bib) · [来源、页数与 SHA-256](manifest.json) · [早期 PLC 背景笔记](papers.md)

2026-12-14 这份导读覆盖 **26 篇本地 PDF**，其中 7 篇为已有文件，19 篇为本次新增。前期调研的 17 篇核心论文中有 16 篇已归档，[P04](#p04) 仅能在线核读。另收录 8 篇实验补充材料和 2 篇规划背景。每条英文题名链接到本地 PDF，另列 DOI 或预印本记录。页码按本地文件计，含机构库封面。作者稿与出版社排版可能不同。

[BibTeX 文件](references.bib)含 27 条题录，24 条按 DOI 核对，另 3 条按本地对应的 arXiv 版本著录。引用键与导读编号对应，例如 `Iovino2025B01`。题录包含 P04，PDF 统计不含 P04。

## 先读哪几篇

| 想解决的问题 | 建议顺序 | 阅读时要找的证据 |
| --- | --- | --- |
| 为什么对比状态机和行为树 | [B01](#b01) → [B04](#b04) → [B06](#b06) | 同技能、同任务、不同控制结构。如何逐步增改需求，允许基线复用哪些代码 |
| 怎么和相近的技能框架对比 | [B02](#b02) → [B03](#b03) → [E02](#e02) | 哪一层检查前提、保持、完成与接口，哪个执行者产生证据 |
| 怎样证明确定性和正确性 | [V01](#v01) → [V02](#v02) → [V03](#v03) | 独立参照从哪里来，抽象性质如何落到实际事件，评分器会不会漏掉错误 |
| 如何设计变更与人因实验 | [E01](#e01) → [H01](#h01) → [H03](#h03) → [H04](#h04) | 比较的是输入量、维护量、完成率、工时还是理解。未完成者如何处理 |
| PLC 与规划论文放在哪里 | [工业控制](#plc) · [能力规划](#planning) | 分开看表示转换、验证工具、计划求解和闭环执行分别验证了什么 |

**这些论文的比较方式并不相同。** B01 自己实现多种控制方法并共享底层技能，H01 和 H03 让参与者使用不同工具完成共同任务，V01 检查实现与独立语义的一致性，V03 用变异考查验收规则。本文据此组合外部基线、消融和独立判据。没有哪一篇论文同时验证了本项目的全部设计，也不能把不同论文中不同任务的百分比拼成排行榜。

编号 B、V、E、H、P、L 是阅读索引。实验代号 B1、B2、B3 分别指状态机、行为树、SkiROS2。实验代号 E1–E4 分别指表达与复用、确定性和正确性、错误预防、变更成本。

<a id="comparison"></a>

## 一、控制表示与技能框架

直接对照优先看 B01。B02、B03 用于相近框架的能力对照，B04–B07 用于核对基线质量与表达范围。

<a id="b01"></a>

### B01　同一组技能上比较状态机和行为树

**Iovino 等**　[Comparison Between Behavior Trees and Finite State Machines](comparison/Iovino-Comparison-BT-FSM.pdf) · [DOI](https://doi.org/10.1109/TASE.2025.3610090)

IEEE T-ASE 2025，作者稿 · §III、§V，表 III，PDF 第 4、13–15 页 · 核心调研

作者用 SMACH 和 py_trees 调用同一批 ROS 动作服务。在移动操作任务上逐步加充电、对接，再把相同充电需求移到复杂结构上。表 III 中行为树与状态机的图编辑距离，简单结构加充电为 8 和 8，后续对接为 6 和 8，复杂结构加充电为 6 和 26。

**在本项目中**　这是 B1、B2 最直接的实验依据。先冻结可复用动作，再比较新增需求的差异。S08 与 S14 应分开看。图编辑距离取决于图的表示与编辑规则，无法直接换算成人时。

<a id="b02"></a>

### B02　技能的前置、保持与后置条件

**Mayr 等**　[SkiROS2: A skill-based Robot Control Platform for ROS](dsl/2306.17030v1.pdf) · [arXiv](https://arxiv.org/abs/2306.17030v1)

2023 年预印本 v1 · §IV-A · 核心调研

技能执行前检查前置条件，执行中随 tick 检查保持条件，完成后验证后置条件。文章还讨论了技能参数和语义世界模型如何协作。

**在本项目中**　B3 首先比较同一能力如何声明，再检查执行中失去支承时如何处置。三阶段条件已有先例。要单独展示请求身份、跨设备交接和逐件义务的额外作用，未实际适配前不能断言对方不支持。

<a id="b03"></a>

### B03　什么时候能发现错误的技能组合

**Rizwan 等**　[EzSkiROS: enhancing robot skill composition with embedded DSL for early error detection](dsl/frobt-11-1363443.pdf) · [DOI](https://doi.org/10.3389/frobt.2024.1363443)

Frontiers in Robotics and AI，2025 年 1 月发布 · §5.1、§6.1、§7，PDF 第 13、15 页起 · 核心调研

在 SkiROS2 上加入嵌入式语言，展示技能组合中的类型检查及定位。7 位开发者观看演示、讨论并反馈。另查 5 个已有复合技能，其中 4 个没有通过基础衔接检查。文章另述维护者反馈和待完善的衔接分析。

**在本项目中**　E3 将同一错误分到类型、绑定、运行和终验，记录第一次有用的诊断。4/5 的分母是抽查技能，未知实际错误总量，不能写成工具检出率 80%。

<a id="b04"></a>

### B04　从实际 ROS 项目定义公平的比较对象

**Ghzouli 等**　[Behavior Trees and State Machines in Robotics Applications](comparison/Ghzouli-2023-Behavior-Trees-State-Machines.pdf) · [DOI](https://doi.org/10.1109/TSE.2023.3269081)

IEEE TSE，2023，存档为 arXiv 修订稿 · PDF 第 7–8、15–19 页 · 补充推荐

对五种行为树或状态机 DSL 深入比较，再从开源项目提取模型。为结构比较选取 75 个行为树模型，并抽样 75 个状态机模型，考察语言概念、组织方式和复用。

**在本项目中**　给 B1 同样的层次化、并发和参数化能力。E1 分开记录语言提供什么和工程里实际用到什么。不同项目中的结构分布只能作为背景，不能推断哪一组在相同工艺上更快。

<a id="b05"></a>

### B05　行为树在工程中如何实现复用

**Ghzouli 等**　[Behavior Trees in Action: A Study of Robotics Applications](comparison/Ghzouli-2020-Behavior-Trees-in-Action.pdf) · [DOI](https://doi.org/10.1145/3426425.3426942)

SLE 2020 · PDF 第 9–11 页 · 补充推荐

研究者检查开源机器人项目中的树结构、控制节点及可复用子树。例如 25 个项目中有 10 个使用文件包含机制。文中展示了哪些重复由外部文件、节点实现或传参承担。

**在本项目中**　B2 允许复用子树和参数化叶节点。E4 同时盘点树文件、被引用的技能和自定义叶节点。本文与 B04 属于同一研究线，不能当成两次独立的优劣实验。

<a id="b06"></a>

### B06　怎样实现有复用能力的状态机基线

**Ridge 等**　[Rapid State Machine Assembly for Modular Robot Control Using Meta-Scripting, Templating and Code Generation](comparison/Ridge-2017-SMACHA.pdf) · [DOI](https://doi.org/10.1109/HUMANOIDS.2017.8246943)

IEEE-RAS Humanoids 2017 · 脚本示例与 Baxter 仿真实验 · 补充推荐

SMACHA 通过脚本、模板和代码生成组装 SMACH 状态机。Baxter 模拟器上的积木堆叠示例展示了变量、共享模板和生成代码之间的关系。

**在本项目中**　B1 可维护可复用状态模板。初次编写模板及后续实例化分开计，生成代码体积不计成人工输入量。该演示本身不能给出跨方法的可靠用时差。

<a id="b07"></a>

### B07　从已有任务检查表达力，再做用户研究

**García 等**　[High-Level Mission Specification for Multiple Robots](comparison/Garcia-2019-PROMISE.pdf) · [DOI](https://doi.org/10.1145/3357766.3359535)

SLE 2019 · §3、§6，PDF 第 4 页及评估部分 · 补充推荐

PROMISE 以多机器人任务和组合算子为核心，结合仿真、实际场景和两轮探索性用户研究。第一轮 9 位博士生，第二轮 6 人。训练之后既考单一算子，也考多机器人、多算子的组合任务。

**在本项目中**　E1 按工艺义务和控制构造检查表达力，E2 用小例补足未覆盖语义，E4 将培训和正式任务分开。目标级任务描述含规划工作，不能直接拿文本长度与已定路线的执行 DSL 比。

<a id="verification"></a>

## 二、语义、物理验收与变异

V01 和 V02 讨论模型与实现之间的证据。V03 和 V04 讨论怎样检验测试本身。V05 展示发生、处置和恢复的分母。

<a id="v01"></a>

### V01　独立语义如何避免两个实现一起出错

**Keshishzadeh 等**　[Industrial Experiences with a Formal DSL Semantics to Check the Correctness of Generated DSL Artifacts](verification/Keshishzadeh-2016-Formal-DSL-Semantics.pdf) · [DOI](https://doi.org/10.4204/EPTCS.205.2)

FESCA 2016 · §4.3、§5–6，PDF 第 9–12 页 · 核心调研

本文的 PDF 首页写作 “Generated DSL Artifacts”，[DOI 和 arXiv 题录](https://arxiv.org/abs/1603.08633)写作 “DSL Artifacts”。引文使用题录标题，两者是同一篇文章。

工业控制 DSL 经不同转换得到分析和仿真模型，作者用分支互模拟核对模型，在实现侧做输入输出一致性测试。文中的一份模型约有 4.5 万个状态和 35 万条转换。三踏板同时触发的测试暴露了优先级错误。

**在本项目中**　E2 的短事件表要依据规范独立编写。对照共享驱动时仍要核查物理回执和并发次序。项目现有差分重放只能覆盖实际走过的轨迹，不能宣称已经完成互模拟证明。

<a id="v02"></a>

### V02　模型性质与物理回放怎样对应

**Li 等**　[Formal Design, Verification and Implementation of Robotic Controller Software via RoboChart and RoboTool](verification/Li-2024-RoboChart-RoboTool.pdf) · [DOI](https://doi.org/10.1007/s10514-024-10163-7)

Autonomous Robots 2024 · §6，尤其 §6.3，PDF 第 18 页起 · 核心调研

RoboChart 和 RoboTool 从控制器模型生成用于分析的数学表示及实现代码。论文将探索任务的性质检查与仿真、两个实体机器人平台的实验对应起来。

**在本项目中**　把每条抽象性质写成可观测事件与容差，再决定证据来自模型、仿真还是实体。现有 S01–S18 支持工作台仿真层的结论，不能据此推断硬件部署性能。

<a id="v03"></a>

### V03　用变异测试验收规则本身

**dos Santos 等**　[AAT4IRS: automated acceptance testing for industrial robotic systems](verification/dos-Santos-2024-AAT4IRS.pdf) · [DOI](https://doi.org/10.3389/frobt.2024.1346580)

Frontiers in Robotics and AI 2024 · 表 2、3，PDF 第 10 页起 · 核心调研

围绕输送带机器人抓取任务建立验收测试，注入 26 个变异，每个运行 5 轮。作者报告平均变异分数 79%，并分析重复闭爪、容差范围内噪声等为何未导致测试失败。

**在本项目中**　E3 先测评分器，再测控制方法。为每个存活变异保存可达性、实际触发、等价性、容差和证据不足等原因。五轮运行不能当作 130 个独立缺陷。

<a id="v04"></a>

### V04　从变异算子到可审计的测试分母

**dos Santos 等**　[Mutation Testing for Industrial Robotic Systems](verification/dos-Santos-2025-Mutation-Testing.pdf) · [DOI](https://doi.org/10.4204/EPTCS.436.5)

FMAS 2025 · 表 3、4，PDF 第 10–12 页 · 补充推荐

同一研究团队进一步讨论修改动作、夹具和传感器读数等算子。论文第 11 页正文写 77%–81%，第 12 页表 4 的五轮却为 92%、85%、92%、88%、88%。此处保留两种原始表述。

**在本项目中**　用于设计 D 和 F 的分类、触发证据和存活原因。与 V03 有明显实验重叠，且文内数值冲突。未核对复现材料前，不将两个分数合并或当成独立重复。

<a id="v05"></a>

### V05　区分实际发生的故障与成功恢复

**Laursen 等**　[Modelling reversible execution of robotic assembly](verification/Laursen-2018-Reversible-Assembly.pdf) · [DOI](https://doi.org/10.1017/S0263574717000613)

Robotica 2018 · §8.4，PDF 第 28 页 · 核心调研

可逆机器人装配语言在两种产品上各连续装配 100 件。200 次装配中记录到 22 次错误，其中 18 次通过逆向执行解决。

**在本项目中**　处置率的分母取真实发生的故障，同时另报故障发生频度。S06 的净空拒绝、持件后待人工处置、自动恢复后完成和错误交付必须分别列出。受控停止不等于自动恢复。

<a id="reuse"></a>

## 三、工程复用与设备替换

区分规则覆盖、实际跨场复用、设备切换和人工输入。四种指标各有自己的统计单位。

<a id="e01"></a>

### E01　规则覆盖率与跨工厂复用率是两个问题

**Koziolek 等**　[Rule-based Code Generation in Industrial Automation: Four Large-scale Case Studies Applying the CAYENNE Method](industrial/Koziolek-2020-CAYENNE.pdf) · [DOI](https://doi.org/10.1145/3377813.3381354)

ICSE-SEIP 2020 · 作者预印本，图 6、表 3，PDF 第 8 页 · 核心调研

四个实际工厂案例以既有因果矩阵的互锁为参照。表 3 的 M1 给出可由规则生成的互锁占比 91%。M4 则考察有多少规则实际匹配了多个工厂，结果只有 7%。文章还区分规则是否通用、是否产生多个互锁。

**在本项目中**　E1 同时给出所需行为覆盖、跨场签名复用和必须新增原生代码的场景。E4 另测修改成本。大覆盖率本身不能推出跨场可移植或节省人时。

<a id="e02"></a>

### E02　相同技能接口下如何换设备

**Profanter 等**　[A Generic Plug & Produce System Composed of Semantic OPC UA Skills](industrial/Profanter-2021-Semantic-OPC-UA-Skills.pdf) · [DOI](https://doi.org/10.1109/OJIES.2021.3055461)

IEEE OJIES 2021 · 作者稿，§VIII.C–IX，PDF 第 11–12 页 · 核心调研

作者把语义 OPC UA 技能接进示范系统，平行夹具和真空夹具通过共同的抓放接口协作。文中还量化各组件从启动或上电到被其他组件发现技能的耗时，每项取 5 轮平均。

**在本项目中**　设计冻结工艺的兼容型号替换时，分别记录技能发现、接入标定、流程改写和交付结果。启动时延不能代替换型人时。作者稿首页保留占位 DOI，著录以期刊记录为准。

<a id="e03"></a>

### E03　如何统计人工要填写的信息

**Heuss 等**　[Concept for the automated adaption of abstract planning domains for specific application cases in skills-based industrial robotics](dsl/s10845-023-02211-3.pdf) · [DOI](https://doi.org/10.1007/s10845-023-02211-3)

Journal of Intelligent Manufacturing 2024，在线首发 2023 · 图 15，PDF 第 22–23 页 · 核心调研

三个应用案例展示从抽象能力到具体规划域的适配。第三个案例选 5 项任务，按目标或动作及所需参数估算人工输入量。作者报告按任务描述时信息量平均减少 63%。

**在本项目中**　E4 可记录任务参数、载荷、接口和条件的填写项数。要把规划自动展开、既有设备库和本次工艺编写的贡献分开。63% 不能解释为工时缩短 63%。

<a id="evaluation"></a>

## 四、受控比较与人因研究

这些论文提供实验设计参照。当前项目还没有参与者研究，暂时不能声称能缩短人类编程时间。

<a id="h01"></a>

### H01　选择成熟对照，并限制在共同能力范围内

**Hoffmann 等**　[An empirical evaluation of a novel domain-specific language – modelling vehicle routing problems with Athos](evaluation/Hoffmann-2022-Athos.pdf) · [DOI](https://doi.org/10.1007/s10664-022-10210-w)

Empirical Software Engineering 2022 · §4.4–5.4，PDF 第 18、24、32 页 · 核心调研

在车辆路径问题上比较 Athos 和 Java 领域库 JSprit，题目限定在双方能表达的功能内。参与者以不同顺序使用两种方法。四项组内得分比较中三项显著支持 Athos，剩余一项没有显著差异。

**在本项目中**　B1、B2 应允许成熟库、类型机制、辅助函数和封装复用。共同任务用于配对，无法覆盖的需求另报。有参与者时控制训练、经验和先后顺序。

<a id="h02"></a>

### H02　理解得更准不一定读得更快

**Heltweg 等**　[Can a domain-specific language improve program structure comprehension of data pipelines? A mixed-methods study](evaluation/Heltweg-2026-Jayvee.pdf) · [DOI](https://doi.org/10.1007/s10664-025-10746-7)

Empirical Software Engineering 2026，在线首发 2025 · §3–4 · 核心调研

57 人参加交叉实验，29 人按 AB、28 人按 BA 顺序，在 Jayvee 与 Python/Pandas 表示之间重建数据管道结构。正确性有显著差异，用时差异未达显著水平，论文报告 p = 0.546。

**在本项目中**　若做工艺理解实验，要求参与者还原依赖、并发汇合、物料交接和终止条件。先按遗漏、误加和错序判分，再单独分析用时。缺少显著差异不能证明两者等效。

<a id="h03"></a>

### H03　让两组完成同一双臂装配任务

**Fronchetti 等**　[Block-based Programming for Two-Armed Robots: A Comparative Study](evaluation/Fronchetti-2024-Duplo.pdf) · [DOI](https://doi.org/10.1145/3597503.3623329)

ICSE 2024 · §4–5，PDF 第 5–8 页 · 核心调研

52 人随机分到 Duplo 和 RobotStudio Online YuMi 两组。完成同一任务全部六个子任务者分别为 21/26 和 12/26。实验设 105 分钟上限，分析完成时间时保留限时未完成者。

**在本项目中**　E4 同时报告整项任务和分步是否完成，统一限时，把未完成者纳入分母。只平均成功者的时间可能掩盖难以完成的任务。该研究评价的是整套编程工具。

<a id="h04"></a>

### H04　工业从业者在哪些交互上需要帮助

**Mayr-Dorn 等**　[Assessing industrial end-user programming of robotic production cells: A controlled experiment](evaluation/Mayr-Dorn-2023-Industrial-End-User-Programming.pdf) · [DOI](https://doi.org/10.1016/j.jss.2022.111547)

Journal of Systems and Software 2023 · §3–4，图 6、7，表 1、2，PDF 第 8–9 页 · 核心调研

注塑行业参与者阅读、修改机器人和外围设备协作程序。熟悉的 EPL 基于顺序功能图，另一种语言基于 Blockly。理解任务有 11 人，修改任务有 9 人。两种表示理解时长接近，跨设备交互、所获提示和错误类型还需单独分析。

**在本项目中**　可把 S08 改工位或 S03 改交接角色做成修改题，记录需要提示的步骤。理解、修改和实际执行分别评分。该研究不提供 ST 与本项目 DSL 的控制性能对比。

<a id="h05"></a>

### H05　更换环境后重试原任务

**Paxton 等**　[Evaluating Methods for End-User Creation of Robot Task Plans](evaluation/Paxton-2018-Robot-Task-Plans.pdf) · [DOI](https://doi.org/10.1109/IROS.2018.8594127)

IEEE/RSJ IROS 2018 · PDF 第 4–7 页，图 5、6，表 III · 补充推荐

在 CoSTAR 平台中把参与者随机分到四种能力配置。40 人参加，5 人按文中标准排除，实际分析 35 人。完成积木等任务后，改变障碍物或物体位置测试方案的泛化表现。

**在本项目中**　同一后端上改变一种能力，可帮助区分表示和执行支持的贡献。将原条件与改变后的订单或布局分别验收，报告排除原因。任务绩效、主观易用性和复用性各自计量。

<a id="h06"></a>

### H06　把工具链的收益定位到具体操作

**Schiedermeier 等**　[REST in pieces: a controlled experiment to dissect the effects of a domain-specific language for code to cloud API migration](evaluation/Schiedermeier-2026-REST-in-Pieces.pdf) · [DOI](https://doi.org/10.1007/s10270-026-01391-9)

Software and Systems Modeling 2026 · 受控实验与开发活动分析 · 补充推荐

28 名参与者使用 DSL 和模型驱动工具链或传统手动方式迁移 REST 接口。研究者查看任务表现、具体开发活动、错误和参与者反馈，进一步定位哪些操作容易出错或耗时。

**在本项目中**　E4 可把工艺变更拆为定位设备、配置接口、修改依赖、调试和回归。给出成本在哪一步发生变化，避免把生成器、模板和编辑器的总收益全部归于 DSL 语法。

<a id="plc"></a>

## 五、PLC、控制代码生成与验证工具

这组文献用于界定 ST 扩展和历史验证器的证据范围。

<a id="p01"></a>

### P01　能生成 SFC 可以验证什么

**Schumacher 等**　[Formal representation of GRAFCET to automatically generate control code](1-s2.0-S0967066114002196-main.pdf) · [DOI](https://doi.org/10.1016/j.conengprac.2014.09.008)

Control Engineering Practice 2014 · §5，印刷页 91–92 · 核心调研

作者用旋转分度质检线的自动正常运行部分演示 GRAFCET 到 SFC 的转换。60 步、62 个转换得到 61 步、109 个转换，并导入 CoDeSys。

**在本项目中**　ST 扩展可先报告是否可生成、语法是否通过、工具是否能导入。要声称执行等价还须同扫描、同反馈和故障回放。无法由生成结果估算独立人工编写成本。

<a id="p02"></a>

### P02　比较代码生成方法前先核对输入输出

**Koziolek 等**　[A classification framework for automated control code generation in industrial automation](A%20classification%20framework%20for%20automated%20control%20code%20generation%20in%20industrial%20automation.pdf) · [DOI](https://doi.org/10.1016/j.jss.2020.110575)

Journal of Systems and Software 2020 · 分类框架与 13 种方法的应用 · 核心调研

按输入、转换和输出分析自动控制代码生成方法，区分依赖设备或工厂结构、行为模型及组合信息的路线。不同方法要求的前期建模和交付物范围有差异。

**在本项目中**　先在对照表注明哪些点位、设备库、任务规则和底层功能块已给定，哪些需要人工维护。本文提供比较维度，不能给出本项目相对 PLC 的性能结论。

<a id="p03"></a>

### P03　从结构化需求到 PLC 验证的前序工作

**Ádám 等**　[From Natural Language Requirements to the Verification of Programmable Logic Controllers: Integrating FRET into PLCverif](industrial/Adam-2023-FRET-PLCverif.pdf) · [DOI](https://doi.org/10.1007/978-3-031-33170-1_21)

NASA Formal Methods 2023 · 录用稿，§3，PDF 第 4–6 页 · 补充推荐

用 FRET 表述需求并接入 PLCverif。在 CERN 的 SM18 Cluster F 和 UNICOS OnOff 两个案例中分别演示需求校验与表达能力，每个案例展示两项性质。

**在本项目中**　可借鉴先写需求、用示例信号核验含义、再映射到控制程序的顺序。它与下面的 2024 年监视器扩展有独立题名和 DOI，不能用这份文件代替后者。

<a id="p04"></a>

### P04　同一批需求下比较不同验证后端

**Fink 等**　[Verifying PLC Programs via Monitors: Extending the Integration of FRET and PLCverif](https://doi.org/10.1007/978-3-031-60698-4_26) · [NASA 题录](https://ntrs.nasa.gov/citations/20230018367) · [NASA 公开原稿](https://ntrs.nasa.gov/api/citations/20230018367/downloads/NFM24Paper.pdf?attachment=true)

NASA Formal Methods 2024 · §4，表 1、2 · 核心调研 · **仅在线核读**

论文在 CERN 的 ELISA 与 UNICOS OnOff 两个 PLC 程序上，把同组要求交给采用监视器转换的 CBMC、ESBMC 和直接检查时序性质的 NuSMV。按每项要求区分反例、成立、仅在有限深度成立、未知、超时与不支持。

**在本项目中**　历史 P5、R1 若继续比较验证器，应锁定程序、要求与预算，逐项对比求解结论。本文无法证明某种工艺 DSL 更容易编写。NASA 原稿共 9 页，本机下载返回 HTTP 403，出版社页面仅提供预览，未保存本地文件。上面的 P03 是前序论文。

<a id="planning"></a>

## 六、相邻的能力规划研究

两篇均为仓库原有预印本，适合研究点二和研究边界讨论。

<a id="l01"></a>

### L01　语义能力到 SMT 规划的边界

**Köcher 等**　[Automated Process Planning Based on a Semantic Capability Model and SMT](dsl/2312.08801v1.pdf) · [arXiv](https://arxiv.org/abs/2312.08801v1)

2023 年预印本 v1 · 引言与方法 · 规划背景

论文将能力、状态和关系转化为 SMT 约束以寻求工艺计划。该版在引言中明确说明工作尚在进行，未包含正式评估。

**在本项目中**　可辅助研究点二思考如何表示能力和参数约束。找到可行计划与验证已有工艺在物理反馈下执行正确是不同问题。本文不作为 E2 或 E3 的性能基线。

<a id="l02"></a>

### L02　改变布局并重建规划输入

**Nabizada 等**　[From Capability Models to Automated Planning: An AAS-Native Approach for Automatic PDDL Generation](dsl/2606.02167v1.pdf) · [arXiv](https://arxiv.org/abs/2606.02167v1)

2026 年预印本 v1 · 表 II，PDF 第 6 页 · 规划背景

从资产管理壳 AAS 生成 PDDL。作者在实验室生产系统中改变输送带连接，比较四种布局下重新生成的规划结果与计划长度。

**在本项目中**　适合讨论研究点二的布局变化。研究点一若使用其思路，应冻结上游选出的路线后再比较执行。计划步数减少不能代替物理交付、互锁和正确停止的验证。
