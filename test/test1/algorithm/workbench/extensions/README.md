# 相近技能框架与 ST 子任务的准入记录

本页说明补充实验的可比范围。数值结果见[补充对照](../../../results/workbench/extensions.csv)与[实验报告](../../../results/workbench/README.md)。主表中的 B1、B2 使用完整 Python 框架的状态机和行为树类，源码分别来自 [SMACH 3.0.3](https://github.com/ros/executive_smach/tree/f14c51a949519a6532125cc1fa5d026e07e210a0/smach) 与 [py_trees 2.3.0](https://pypi.org/project/py-trees/2.3.0/)。两者经相同的设备端口接入。没有为其中任一组启动 ROS 通讯。

## SkiROS2 在 S03、S08 的可比范围

[SkiROS2](https://github.com/RobotLabLTH/SkiROS2/tree/c4438e71a25978b14c30191539e4de68943fe863) 的本地试验固定该链接的提交。[接入代码](skiros.py)直接实例化原库的 SkillCore、Element、ConditionProperty 和 SerialStar。[实验入口](controllers.ts)按每帧实际观测推进这些对象。两场使用同一设备网关、同一物理世界与同一套离线验收。记作 **B3-core**。

| 对照点 | 框架提供或需补的能力 | S03 双臂交接 | S08 分度焊接 |
| --- | --- | --- | --- |
| 设备、技能参数 | 原生参数和类型机制，设备 ID、接口角色要映射 | 交方、接方与抓取角色 | 人员、转台、工装、工具、配方 |
| 前置、保持、后置 | 原生三阶段条件。接入器把状态映射为属性 | 首次请求时校验技能声明，持续检查该叶节点持有的请求，完工时查同件交接和接方持件 | 同一请求保持至完成。分度查实测角，加工查机器人回执及接口，搬运查同件、同请求、目标位置 |
| 顺序记忆 | 直接使用原库 SerialStar | 按瓶逐一执行，交接和倒置后再出线 | 按工件依次上料、分度、对接、回位、卸料 |
| 关联与资源 | 需设备侧适配 | 多参与者请求的 ID、物料与资源由试验端口仲裁 | 旧焊接回执由端口识别，未赋予离线技能额外全局知识 |
| 跨工步必做义务 | 需显式配置、扩展或其他执行层支持 | 本轮仅核验已激活的技能，未默认补齐被删掉的出线工步 | 局部焊接技能被删除时没有该技能的后置检查。未加入 M 的卸料前检查 |
| 出错与中止 | 物理停止确认和保留状态依赖公共后端 | 持件取消时，保留持件与待处置证据 | 转台取消时，核对保留支承、禁止后续人员动作 |
| 远程世界模型、规划、ROS 通信 | 未核实 | 未启动 ROS Master、远程世界模型、自动技能落地或消息传输 | 同左 |
| 其余四场的跨资源并行、设备替换 | 当前适配器未支持 | 未测，不给分 | 未测，不给分 |

框架依据可定位到 [SkillCore 条件求值](https://github.com/RobotLabLTH/SkiROS2/blob/c4438e71a25978b14c30191539e4de68943fe863/skiros2_common/src/skiros2_common/core/abstract_skill.py#L328-L387)、[属性与关系](https://github.com/RobotLabLTH/SkiROS2/blob/c4438e71a25978b14c30191539e4de68943fe863/skiros2_common/src/skiros2_common/core/conditions.py#L161-L277)、[顺序和并发处理器](https://github.com/RobotLabLTH/SkiROS2/blob/c4438e71a25978b14c30191539e4de68943fe863/skiros2_skill/src/skiros2_skill/core/processors.py#L50-L189)与[技能进度消息](https://github.com/RobotLabLTH/SkiROS2/blob/c4438e71a25978b14c30191539e4de68943fe863/skiros2_msgs/msg/SkillProgress.msg)。

本机没有完整 ROS 环境。原库的 [Element 模块](https://github.com/RobotLabLTH/SkiROS2/blob/c4438e71a25978b14c30191539e4de68943fe863/skiros2_common/src/skiros2_common/core/world_element.py#L110-L123)会在导入时引用 rospy。离线接入只为导入保留一个空模块，未模拟任何 ROS API。触发插件发现、消息服务等真实 ROS 调用将报错。设备支持、动作授权、物理停止、超时及部分完成判断来自共用设备端口，不能把这些能力归功于原库。论文以及工作台方法之间不存在跨平台耗时排名。

## 独立 ST 子任务

[单盘分拣](sort.st)和[单件焊接](indexed.st)均为独立手写 ST，使用带内部状态的功能块。程序经 [Open-Industry 的 ST 解释器](../../../../../../Open-Industry/src/plc/interpreter.ts)编译并逐扫描运行。外部源码为工作区同级目录 `Open-Industry` 的 `a882102c2b1e89ee04fb219b7dd0e1bddb3da632`。调用方见[扫描映射](scan.ts)。早期从 DSL 生成的 ST 示例没有进入本次对照。

| 约定 | 实现与证据 |
| --- | --- |
| 输入映像 | 每轮扫描从上一帧设备信号得到通过接受、完成和释放检查的请求序号。S01 分主线、灰件和棕件三个序号通道。输入数量取自一盘订单 |
| 输出与复位 | 程序在确认前保持同一个非零请求号，输出没有变化时不重复提交。每个新进程重新编译、初始化并复位全部状态。受控中止扫入 HaltAll 并清空新业务请求 |
| 周期与仲裁 | 正常编排阶段每个仿真步执行一次 `scan(1/60)`。控制器结束后仅由公共后端推进末态或停机确认。两侧按同一资源策略处理竞争与超时 |
| S01 单盘 | 原三盘中的第一盘，12 件。两个 SortLane 功能块在同一扫描推进，各自等待相符的序号，双方完成后再发盘。检查原单盘、替换完成反馈、双臂运行期失败 |
| S08 单件 | 原四件中的第一件，独立任务书。检查正常顺序、跳过加工、分度中取消。此处只统计图 2-20 中的三个单件 ST 输入 |
| 证据边界 | ST 控制功能块决定工步和并行汇合。端口提供资源、命令关联、设备交互、时限与停止。结果只适用于所测软件解释器、单件和单盘范围，未测试 PLC 硬件、现场总线或任意扫描周期的等价性 |

两个扩展的编译包由 [build.mjs](build.mjs) 构建，仍使用父目录中相同的物理回放与外部端口实现。代码仅在打包时导出两个内部类以便接入。所有角色在送入统一评分器时都只有冻结任务与原始账本，不使用框架给自己返回的成功位作为正确答案。
