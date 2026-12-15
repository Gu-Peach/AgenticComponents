# 第二阶段工艺落点实验

[本轮总览](../results/stage2-geometry-v3/index.html)　[18 场工艺落点](../results/stage2-geometry-v3/figures/index.html)　[方法对比](../results/stage2-geometry-v3/tables/method-summary.csv)　[运行明细](../results/stage2-geometry-v3/tables/runs.csv)　[实验结论](../results/stage2-geometry-v3/summary.md)

## 输入与产物

阶段一选择执行设备、传递关系、物料与批次。阶段二读取 v10 原始订单的工步 DAG 和执行账本，求可以传给设备控制器的坐标或参数。它不向模型发请求，也不依据当前订单的回放成败修改候选。工艺点落在哪个坐标系、如何取证，见 [修改方案](stage2-Redesign.md) 和 [验证方案](stage2-Validation.md)。

~~~mermaid
flowchart LR
    A["工步、批次账本、场景图"] --> B["核对设备版本并隐藏待求值"]
    B --> C["固定标定点与自由变量域"]
    C --> D["机械臂逆解与进退路径"]
    C --> E["载具支承、槽位与库存"]
    C --> F["直线轴、升降与扫掠"]
    C --> G["空载和带载 A*"]
    D & E & F & G --> H["按约束复核整组候选"]
    H -->|尚有预算| C
    H --> I["冻结点表、运动和执行请求"]
    I --> J["工作台执行和独立任务书"]
    J --> K["核对动作、物料、落位和交付"]
    K --> L["逐场图册、回读表和配对统计"]
~~~

同一个工艺锚点可以产生多条点记录。以装盘为例，停位是载具原点，槽位是物料中心，抓放和进退是工具中心。位置一律按世界系 X、Y、Z 记录，单位为米，Y 为高度。四元数依次为 x、y、z、w，关节角为弧度。装配和转台接触点使用相对工装的变换。人只参与动作模拟，不评价人体碰撞。

| 模块 | 做了什么 | 边界 |
|---|---|---|
| [问题投影](../src/stage2/problem.py) 和 [参考系](../src/stage2/frames.py) | 比对冻结工步、GLB 和设备发布版本，丢弃待求停位、排序和探针。区分控制器名、实际支承带段、整线出口。 | 允许读取实物设计、固定工艺接口、供料位置和设备模型。板料轮廓来自子件网格。 |
| [接触帧](../src/stage2/solvers/contacts.py)、[运动学](../src/stage2/solvers/kinematics.py)、[机械臂](../src/stage2/solvers/arm.py) | 按设备关节、工具中心和抓取区域初始化近邻种子，验证工具位置和声明的轴向。多解之间按关节代价选路径，冲突时尝试绕行。 | 没有声明接近轴时按位置求解。工具滚转自由，不等同完整六维姿态约束。未声明关节限位的模型不能证明真实硬件行程。 |
| [碰撞](../src/stage2/collision.py) | 每轴不超过 0.09 rad 插值，检查非相邻枢轴代理、末端与带面、水平载荷与非目标输送面。共同操作点复核臂间代理距离。 | 未逐帧证明所有连杆网格、环境细节及并发时序无碰。回放独立处理控制器的接触和支承。 |
| [载具与仓储](../src/stage2/solvers/carrier_storage.py) | 逐批保留固定槽位与成组身份，检查占用、遮挡、层间支承、货格和末端排队。按取料点、甲板朝向及停位算世界坐标。 | 载具表面和外廓主要采用正交代理。给定槽位、指定接收站和料箱保持不变。 |
| [滑轨和升降](../src/stage2/solvers/linear_axes.py) | 分解母轴和升降位移，计算推板各排接触、刀头闭合轮廓。仓储载荷按相对运动对立柱及横梁作连续包围盒扫掠。 | 仓储接放为虚拟横移。未发布绝对限位的机构只给出接驳或相对移动校验。 |
| [AGV](../src/stage2/solvers/agv.py) | 通过 [规划桥](../src/stage2/solvers/navigation.mjs) 调用 [工作台寻路器](../../../../apps/src/devices/agv/planRoute.ts)。按实际车程分别验证空载和带载，复核折线间距。 | 车辆采用工作台 XZ 圆形包络。限宽配置仅改变导航障碍，不创建实体障碍。 |
| [联合搜索](../src/stage2/search.py) | B0 默认值，B1 逐步贪心，B2 等预算均匀采样，Ours 按工作空间排序、共享变量联解和独立块回溯。 | 有限样本最优不代表连续域最优。未找到解不等于证明无解。自由度均已冻结时，方法差距可能为零。 |
| [执行请求](../src/stage2/validation.py)、[参数注入](../src/stage2/injection.ts)、[工作台](../src/stage2/workbench.ts) | 候选冻结后才加载独立任务书和参考控制程序。在内存副本上绑定停靠、取放、轴位、库存、分箱和装载请求。 | 控制程序来自工作台。新 DSL 的生成与验收属于研究点三。 |
| [执行核验](../src/stage2/assessment.py) 和 [统计](../src/stage2/statistics_report.py) | 追溯点表、动作、注入目标、停止或交付证据。抽出可与目标直接比较的实物中心。 | 整单交付要求几何通过和 E2。控制器重算关节运动，本轮未声称达到 E3。 |

### 如何排查一场结果

从任一场景目录打开 index.html。图中编号映射在 views/anchors.json。小圆点完整标注槽位，接近位、抬离位和重复工步可在逐点定位中展开。场景页的标准方案为 original/Ours。变体 variation-01 至 variation-05 的含义按 [配置清单](../experiments/stage2-validation.json) 中的顺序确定。

| 文件 | 内容 |
|---|---|
| run.json、search.json | 候选序号、归一化余量、输入与几何指纹、各类查询次数、5 / 30 / 120 秒检查和预算终止原因。 |
| points.json、trajectory.json | 设备编号、槽位、位姿、逆解、关节运动、推程、折线、约束和失败见证。无解时保留诊断样本。 |
| request.json、replay.json | 注入目标、执行器版本、候选 SHA-256、程序差分、独立任务书摘要、停止原因与仿真步数。 |
| actions.json、observations.json、receipts.json | 动作、材料、开始和完成时序、完成帧及终态物理回执。编译时拒绝的配置没有终态。 |
| audit.json | 执行证据等级、锚点回读误差、同槽和分组核验、导航折点误差和适用限制。 |

## 复算

在 test/test2/algorithm 运行。Python 依赖见 [requirements.txt](../requirements.txt)。工作台使用 apps 已安装的 vite-node、Three.js 与 Jolt。导航桥需要支持 --experimental-strip-types 的 Node.js。本轮的实际版本和执行器哈希在 protocol.json 中。

~~~powershell
# 核验上游工步归档，不发送模型请求。
python -B -X utf8 main.py verify --out results/stage1-process-steps-v10

# 单场或多场求解和回放。加 --geometry-only 可只做几何求解。
python -B -X utf8 main.py stage2 --run results/stage1-process-steps-v10 --scenes S01 S06 S17 --out results/stage2-local

# 对全量清单重新做独立实验。新实验目录避免混用历史结果。
python -B -X utf8 main.py stage2-benchmark --out results/stage2-repeat --workers 4

# 对现存结果只作一致性复查或重建报告。
python -B -X utf8 main.py stage2-benchmark --phase check --out results/stage2-geometry-v3
python -B -X utf8 main.py stage2-benchmark --phase report --out results/stage2-geometry-v3

# Python 回归测试。
python -B -X utf8 -m unittest discover -s tests
~~~

全量入口也支持 --phase plan 和 --phase replay。调度器会核对协议、输入、源文件和执行器哈希。运行可按已经归档的提交继续。没有独立开发见证的新目录会保留未知标签，此时不从主测试结果推定可行分母。复现实验口径时可先复制本轮的 preflight.json 和按其中 witness 指向的开发证据。

单独比较校准修订使用 [revision.py](../src/stage2/revision.py)。它按完全相同的场景、配置、方法和种子匹配。物理输入、控制器、执行器源文件、工作台引擎和请求字节都一致时才可沿用原证据。无论成败都执行相同规则。缺失、重新求解后发生变化的提交必须另行回放。同一个种子不能替其他种子作证。

## 判断差异

- 有几何候选但工作台逆解不收敛时，记录具体动作、目标和残差。数值失败只说明这次提交在该控制器下没有通过。
- S06 第四件固定轨迹的带载净空不足是负例。记录首次受阻处、前三件库存及未交付状态。其他箱高配置有自己的证据，不能抵消原任务的失败。
- S13 推板超行程会在编译时被拒绝。表中同时给出预测行程差和编译器反馈。
- 对于成组装载，执行桥按账本绑定工作台的装载侧、缓存和各组材料。默认发布工艺仍按原有交替方式供料。只有明确指定按组顺序的计划才使用按组供料。
- [模块消融](../src/stage2/ablations.py) 报告代表抓取、完整逐槽检查、层间支承、轴行程、带载扫掠以及空载半径消融。附加 [导航敏感性试验](../src/stage2/navigation_sensitivity.py) 将网格中心对齐窄口。该试验只有 E0，不改主表。
