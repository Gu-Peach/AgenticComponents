# 研究点三第二轮实验复现指南

[实验报告](../results/2026-12-16/README.md) · [交互结果](../results/2026-12-16/index.html) · [数据表](../results/2026-12-16/tables/) · [上一轮及 3.3](../results/2026-12-15/README.md)

本轮仅调整 3.1 与 3.2。沿用已发布的设备契约、研究点二的规划点、独立任务书和工作台。所有新测试均为名义工况。未更换 3.3 的任何冻结程序，不能把原有工况通过率用于新程序。

## 1. 本地运行

从仓库根目录进入 `test/test3/algorithm`。使用 Python 3.10 或更高版本，实测版本为 3.10.8。重新运行物理仿真需要本仓库 `apps/node_modules` 和 Node.js，实验使用 22.14.0。保存的模型记录可离线重用，以下命令均不请求模型服务。路径可使用引号。

```powershell
Set-Location test/test3/algorithm
python -B -X utf8 optimize.py verify
python -B -X utf8 -m unittest discover -s tests
```

`verify` 逐项核对新旧文件、模型请求、两组共用的模型回答、规划与任务书、生成源码、修复前后程序、仿真请求、工况标识和时序证据。它只读归档，使用实际反馈重新计分。`verify --quick` 跳过原始物理回执的全量重新评分。上一轮仍可用 `python -B -X utf8 main.py verify` 独立核验。

### 生成单份程序

```powershell
python -B -X utf8 optimize.py example S01 --trial 1
python -B -X utf8 optimize.py emit S01
python -B -X utf8 optimize.py emit S01 --proposal ../results/2026-12-16/programs/S01/answer.json
python -B -X utf8 optimize.py example S06
```

- `example` 使用归档中的第 1、2 或 3 份模型记录。校验设备和上游输入后，将源码、控制树和调度说明写到 `.work/opt2-example`。
- `emit` 无文件参数时输出公开提示。传入 `--proposal` 时读取直接分组对象或含 `parsed` 的回答记录，生成结果写入 `.work/opt2-single`。例如下面是 S01 一份合法决策。每个内层数组同时启动并在阶段末汇合。`clearance` 决定机械臂在逐件还是每盘结束时退出，`stop` 决定显式停带还是依据已确认的停稳状态。
- S06 原始规划被净空条件阻断。S06-low 另外使用高度 0.30 m 的低箱工况。阻断不计入可交付的分母。

```json
{"waves":[["s1"],["s2","s3"],["s4"]],"clearance":"carrier","stop":"observed"}
```

### 验收或修复单个程序

```powershell
python -B -X utf8 optimize.py repair-one S08 ../results/2026-12-16/repairs/S08/initial.py
python -B -X utf8 optimize.py repair-one S08 ../results/2026-12-16/repairs/S08/initial.py --policy extended
python -B -X utf8 optimize.py repair-one S01 ../results/2026-12-16/programs/S01/process.py
```

输入为对应配置的 `ac-declarative/0.4` 声明式工艺文件。先编译、装配和名义回放。若已交付，原文通过，修改次数为 0。若失败，默认 `main` 运行对原 18 份自然失败稿保留更多原调用的主方法。`extended` 运行用于扩展集的参数匹配和第二轮选择，允许更大规模的修改。每次仅运行所选策略，最多提交两次修改，成功即停。策略不会改写用户文件、订单或工作台场景。

命令输出 `folder` 指向本次诊断与补丁目录。`initial` 保留输入验收记录，`edit-1` 和 `edit-2` 保留实际发生的编辑与回放，`summary.json` 记录是否通过、实际提交数和改动类别。仅通过时产生 `final.py`。若检测到不可行输入或仍无法交付，命令退出码为 2。无改动的诊断阶段不占物理提交数，所以“第一阶段通过”和“仅发生一次物理重试”可能不同。

### 全量离线重建

```powershell
python -B -X utf8 optimize.py all --workers 4
```

也可依次运行 `generate`、`repair` 和 `publish`。工作文件位于 `.work/opt2-offline`。本地重建结果写入 `.work/opt2-reproduction`，不会覆盖任一正式结果目录。重建只恢复基线清单、先导请求和正式请求记录。所有初稿决策均重新展开，修复输入从旧档案中按编号和摘要取出。计分结果重新计算，并与正式摘要对照。

一次仿真请求由输入、点位、几何覆盖、源码、独立任务书、运行器、步数预算、工况和复验编号共同确定。只有完整指纹相同才共享证据。本轮编号 31 用于名义测试，32 为每个不同的受约束成功程序另建一次物理世界。缓存丢失时会调用编译器和 Node/Jolt 重新运行，完整重算需要较长时间。重复运行可继续使用已核验的相同请求。

为保证相同证据可重复打包，归档按文件路径排序，将 ZIP 条目时间统一为实验日期。模型应答和仿真记录中的实测时间保持原样。使用同一批回执时可以逐文件比较两个结果目录。重新执行物理仿真时实际运行耗时可能不同，应核对编译树、任务结果、仿真步数和逐帧摘要。

## 2. 3.1 的分工和消融

| 环节 | 实现 | 约束及可核对产物 |
|---|---|---|
| 接收上游规划 | [planning.py](ac3/optimize/planning.py) · [experiments.py](ac3/optimize/experiments.py) | 核对可行性和技能发布。分组提示只包含规范化订单、工步说明和允许的策略，按试次打乱展示顺序。 |
| 绑定与工步构造 | [cells.py](ac3/optimize/cells.py) · [assembly.py](ac3/optimize/assembly.py) · [transport.py](ac3/optimize/transport.py) | 从设备角色、物料、点表和绑定域生成带参数调用，将交接、清空、退盘和循环边界表达为依赖。未支持的工艺族显式失败。 |
| 生成控制树 | [graph.py](ac3/optimize/graph.py) | 要求每个工步恰好出现一次。缺项、多项、重复项或非法策略拒绝提交。可纠正先后、互斥及同步约束，输出实际阶段与调整原因。 |
| 核验 | [common.py](ac3/optimize/common.py) · [repeat.py](ac3/optimize/repeat.py) | 编译、装配、执行、核对全订单和跨工步时序。[每次结果](../results/2026-12-16/tables/generation.csv)和[复验摘要](../results/2026-12-16/tables/repeat.csv)分别报告。 |

同一个公开输入上对比三条路径。`raw` 与 `constrained` 共享完全相同的应答，前者按原分组展开，后者先校正分组。`rules` 无模型，采用工步登记顺序和默认策略。三者均使用相同的技能绑定与内部工艺协议。因此 `raw` 不等同于上一轮直接写 DSL 的 B1。程序不读取 B0 的成品树或参考工艺。适配器编码了已有工艺族知识，默认规则已可全部交付，不能把整体增益都归为大模型推理。

报告中“首稿通过”要求首次完整交付，并通过独立任务书和时序核对。首稿在编译前允许做静态约束校正，不接收任何编译或仿真反馈。54 次模型采样来自 18 个配置，统计区间按配置分组重采样。常规规则每配置仅运行一次。

## 3. 3.2 的版本和分母

| 版本 | 实现 | 比较口径 |
|---|---|---|
| 插入位置修正 | [patching.py](ac3/optimize/patching.py) · [cohort.py](ac3/optimize/cohort.py) | 同一原稿的单次局部编辑。 |
| 联合修改 | [joint.py](ac3/optimize/joint.py) · [reconcile.py](ac3/optimize/reconcile.py) | 一次处理关联参数、状态和控制作用域。失败后尝试区域编辑或按调用身份重排。 |
| 主方法 | [cardinality.py](ac3/optimize/cardinality.py) | 增加重复次数、撤离窗口和载具转移检查。主结果用这个固定版本报告。 |
| 补充 1 | [binding_repair.py](ac3/optimize/binding_repair.py) | 规范调用格式，在同设备且兼容的技能槽间一对一分配。要求至少 60% 目标槽有原稿依据。 |
| 补充 2 | [alignment.py](ac3/optimize/alignment.py) | 复用补充 1 的第一阶段。根据剩余动作与并行汇合，选择一次局部或重排候选。未比较两条路径的物理分数来选择高者。 |
| 单程序接口 | [single.py](ac3/optimize/single.py) | 先运行初稿，未通过时选定主方法或补充 2 单独执行。 |

- 原始 24 份受控单缺陷和 18 份自然失败稿使用上轮同哈希初稿。原版 R3 含模型补丁，两套新策略均为确定性工具。配对集已用于开发。
- [双缺陷试验](ac3/optimize/validation.py)对六个配置各构造四种组合。每份先运行缺陷稿，确认不能交付。旧对照仅使用一次处理一个问题的本地编辑，未重新运行完整 R3。
- [扩展集](ac3/optimize/extension.py)取上轮 241 条去重失败记录中的 145 份其他有源码程序。排除 78 条未生成源码的记录及 18 份用于开发的程序。旧对照为旧本地编辑。主方法在查看该批结果前冻结。两个补充版本均已接触这批数据。扩展集与开发集共享工艺族，不能声称跨设备族泛化。
- [新错误复验](ac3/optimize/challenge.py)只用 3.1 原分组的全部失败程序，保留原始调用。独立于前述分母。未向修复器传入受约束生成的正确程序。
- [批量迁移](ac3/optimize/validation.py)复用父配置的分组并对变化后的订单重新绑定，裁去不存在的工作段。与上轮重新询问模型的协议有别。六个缺技能负例只计阻断。

### 如何判定修改幅度

先核对原稿和终稿的任务头。对同节点标识的 `invoke` 调用比较整个 AST，包括设备、技能及实参。分母取前后静态调用数中的较大者，未变化的调用数除以该分母。低于 70% 归为较大改动。其余程序按是否执行控制区域重建分为重排和局部修复。语法损坏到无法解析时，补充版本按记录的语法规范化结果比较，另存规范化前的原稿。

补充 2 另设一个第二轮准入条件。对已修过一次的程序，若整体仍至少匹配一半调用，且除撤臂、停带、定位、轨道和升降动作以外的非空调用多重集完全相同，允许恢复缺失的运动及同步。此处的匹配条件不改变最终的 70% 分档，也不改变任务书与回执评分。

## 4. 证据、成本及结论边界

[证据包](../results/2026-12-16/evidence.zip) 包含 `study/` 逐次记录、`physical/` 的仿真输入与回执、`source/` 源码快照和 `manifest.json`。外部结果目录还保留每个配置第一次提交和每份自然错误的改前改后程序。上轮基线的 471 个文件及 10 个数据集文件按摘要核验，原始实验内容仍留在原目录。

[模型请求明细](../results/2026-12-16/tables/model-calls.csv) 中 4 次先导和 54 次正式请求均记入授权额度。累计从 1,135 增至 1,193，未增加修复请求。补充 1 开发期间出现过一次保存调用保留比例时的导入错误。修复记录逻辑后重算整批，完全相同的物理请求按完整指纹重用回执，日志缺失的中间批次未计入任何指标。

判断论文贡献时应同时展示无模型组、未经约束校正的分组、首稿整单和修复规模。强约束的代价是适配范围有限。补充版本在扩展集修好更多程序，但大量程序需要大改。跨工况鲁棒性仍只对上一轮的原始冻结版本成立。
