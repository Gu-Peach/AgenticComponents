# 第二章实验数据集

[阶段说明](../README.md) · [程序与运行](../algorithm/README.md) · [结果索引](../results/README.md)

原任务的文字输入集中在 `scenes`。配对变体只保存变化的文件。两端复用相同的订单、设备实例与模型，不重复保存三维几何或已展开的候选整包。

| 目录或文件 | 内容与读取方式 |
| --- | --- |
| [scenes/manifest.json](scenes/manifest.json) | S01 至 S18 的源文件、模型和发布包摘要。`model_path` 相对于仓库根目录，指向 [apps/public/scene](../../../apps/public/scene/) 下的 GLB |
| [scenes/S01](scenes/S01/) … [scenes/S18](scenes/S18/) | 场景、设备、发布契约、`process.py` 和 `task-spec.json`。可单独阅读，由[数据加载器](../algorithm/workbench/inputs.py)在独立工作目录补齐引用的 GLB |
| [workbench/实验用例矩阵.json](workbench/实验用例矩阵.json) | 六个配对场景的 60 项输入与生产要求。保留冻结时的标识和设计状态，执行结论查[结果表](../results/workbench/matrix.csv) |
| [workbench/cards.json](workbench/cards.json) 与 [edits](workbench/edits/) | 每项输入的说明、目标摘要及文本差异。三项变更和四项缺陷各自从 O 派生，共 42 组文件差异 |
| [workbench/external](workbench/external/) | B1、B2 与加强对照的独立动作配方和输入校验记录。单个输入对应一份 JSON |
| [workbench/transfer](workbench/transfer/) | 控制器冻结后追加的 S03、S05、S06、S14 四项输入及外部配方 |
| [workbench/single/S08](workbench/single/S08/) | 图 2-20 手写 ST 的单件焊接任务。单盘 S01 复用 S01-V2 的子订单 |
| [workbench/protocol.json](workbench/protocol.json) · [dependencies.json](workbench/dependencies.json) | 方法、误差容限、故障输入、判据和依赖版本 |
| [openplc/cases.csv](openplc/cases.csv) | 工作台键和论文键之间的对应关系，含 4 项静态拒绝、16 个动态主输入与 1 个负对照。`prior_*` 只用于工作台回归 |
| [openplc/criteria.json](openplc/criteria.json) · [inventory.json](openplc/inventory.json) | 双端输入范围、周期、控制树、条件根和行为绑定清单 |
| [openplc/examples](openplc/examples/) | 原订单与子订单的放行规约。S08-D4 与 S08-O 的义务相同，删除焊接工步不会移除验收要求 |
| [openplc/changes-ppr.csv](openplc/changes-ppr.csv) | 18 项合法变更和 4 项追加变更的归类。S01 和 S08 在双端复验的 6 项已包含在 22 项内 |

## 示例

以 [S08 原工艺](scenes/S08/process.py) 为基准，[D4 变体](workbench/edits/S08-D4/process.py)只删除焊接，仍按[原任务书](scenes/S08/task-spec.json)验收。F1、F2 复用原程序，由[反馈注入器](../algorithm/workbench/faults.ts)改变控制器收到的反馈或触发停止。涉及数量变化时采用对应的子订单和任务书，例如 [S08-V2](workbench/edits/S08-V2/)。

`V1/V2/V3` 是工作台归档中的变更键，在第 2.3.1 至 2.3.4 节写为 Δ1/Δ2/Δ3，在第 2.3.5 节的双端结果写为 C1/C2/C3。数据目录保留原文件字节，避免破坏编译、原始回执与任务书之间的摘要关联。

**场景编号**　这里按研究点一冻结时的设备标识解读 S01。R1 将灰件送至 C4，R2 将棕件送至 C3，C2 发出空盘。研究点二的规划数据集使用另一套实例编号，跨目录比对时请按设备职责和任务书映射。
