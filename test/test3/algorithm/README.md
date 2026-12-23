# 研究点三 · 算法与实验运行

[第二轮优化与单程序入口](OPTIMIZATION.md) · [研究概览](../README.md) · [数据清单](../dataset/README.md) · [第一轮完整实验](../results/2026-12-15/README.md)

第二轮使用 [optimize.py](optimize.py)。以下说明保留第一轮运行协议及 3.3 复核方法。

## 1. 环境与离线核验

从仓库根目录进入 `test/test3/algorithm`。本轮使用 Windows、Python 3.10.8、Node.js 22.14.0。Python 侧只依赖标准库及同仓库源码。工作台编译与回放复用 `apps/node_modules` 中的 esbuild、three、zod 和项目的 Jolt 包。离线查看 `../results/2026-12-15/index.html` 无需服务端。所有模型调用默认关闭。

```powershell
Set-Location test/test3/algorithm
python -B -X utf8 main.py verify --quick
python -B -X utf8 main.py verify
python -B -X utf8 -m unittest discover -s tests -v
```

`verify` 从交付包只读核验文件摘要、提交身份、模型请求与响应、修订链、冻结版本、分母并重新计算评分。它不执行归档中的工艺文件和脚本。`--quick` 跳过物理回执重新评分。若新检出缺少研究点二被忽略的归档文件，可先运行 `python -B -X utf8 main.py sources`，仅恢复 [upstream.zip](../dataset/upstream.zip) 内缺失的文件，遇到已有但字节不同的文件立即报错。参考回放与 3.2 的归档校准还需要研究点一原材料。

## 2. 单个场景与全量离线流程

```powershell
python -B -X utf8 main.py build
python -B -X utf8 main.py offline --batch smoke --cases S01 S03 S08 S06 S06-low
python -B -X utf8 main.py replay --cases S01 --file ../results/2026-12-15/programs/S01/M/process.py
python -B -X utf8 main.py calibrate --batch check
python -B -X utf8 main.py controlled --batch check --workers 4
```

- `offline` 运行 B0，默认覆盖 18 场及 S06-low。`--dry` 只构建程序和编译包。全量物理回放时间明显长于静态检查，S02 的 6 盘 150 件可能运行数十分钟。
- `replay` 根据同一场景和上游落点重建提交，示例源码是工作台声明文件，不能用 Python 解释器直接运行。仓储正例必须指定 `S06-low`。退出状态取决于独立验收。CLI 对批量实验保留合法的实验失败，运行器或校验异常才视作批处理失败。
- `calibrate` 只对既有程序做离线诊断。`controlled` 在 B0 生成结果上构造 24 个单点缺陷，默认仅采用本地修复器。必须为本地和真实模型实验使用不同的批次名。
- 从 `.work/<批次>/generation/<场景>/<方法>/<采样号>/` 查首稿、转换结果、反馈和验收。`.work/physical` 的执行键包含程序、点位、目标、条件、预算、执行器和复验编号。完全相同的请求复用其对应证据。冻结复验使用独立的复验编号。重新执行相同批次会校验指纹，避免把不同程序当成同一版本。
- 所有模拟均在临时副本中进行。`S06-low` 用底面固定的低箱几何。S11 的库存组、S16 的上料侧与缓存、S17 的料箱来自固定规划，在装配前作为公开绑定配置。S16 需要将选定缓存写入编译后的运行配置，单独冻结并回读。生成的工艺树、参数和独立任务书在执行准备期间不得重写。

## 3. 在线实验与预算

真实模型使用 `test/test2/algorithm/.env` 已配置的百炼北京接口和 qwen3.8-flash，未配置密钥时可读 `DASHSCOPE_API_KEY`。禁止在代码或发布物中写入密钥。`main.py usage` 汇总本地请求。传输前由 `.work/dashscope.sqlite3` 原子预留名额，失败和重试也扣减。本轮上限 1,200 次，不能重置账本。原实验已使用大部分额度，建议使用归档离线复算。以下命令仅说明在另行具备足够调用预算的环境如何运行。

```powershell
python -B -X utf8 main.py usage
python -B -X utf8 main.py full --online --batch new-study --release new-study --workers 4
```

分阶段入口如下。各命令均需相同 `--batch` 参数，模型阶段需明确 `--online`。独立实验采用固定目录以保证同一初稿配对，在线全量命令会按顺序串联。

| 命令 | 功能 |
|---|---|
| `prepare` | 构造 37 个原始、可行补充及迁移输入，生成独立可见数据与判据。 |
| `generate` → `simulate` | 生成、从候选源码编译并独立模拟。可指定 `--methods B0 B1 B3 M A1 A2`、`--cases S01 S08` 与 `--repeats 3`。B2 共享 B1 初稿。 |
| `repair` | B1 接 R1 得到 B2，B3 接 R2，M 接 R3。最多两轮，首个符合要求的版本被保留。 |
| `controlled`、`natural` | 受控缺陷和自然失败独立对照，`--repair-methods R0 R1 R2 R3 A3 A4 A5`。`natural` 需要先完成全部主试验初稿。 |
| `transfer`、`supplement` | 分别进行迁移任务与补充 H、B1e 方法，各组独立报告。 |
| `recover` | 仅在全批其他模型进程已停止后使用。只接受已经登记过、摘要相同且上次网络超时的请求，切换至流式接收。保持模型和采样参数不变，随后重新执行原阶段继续。 |
| `stress` | 对最终程序及可选 `--include-reference` 参考对照执行固定程序测试。 |
| `release` | 仅对已齐备的全量批次使用，重算、生成网页、CSV、程序包和压缩证据。新的结果应指定新的 `--release` 名称。 |

## 4. 源码与判断边界

| 模块 | 关键职责 |
|---|---|
| [datasets](ac3/datasets/) | 校验上游工步和点表，读取实例契约，构造受控负例、迁移批次及输入投影。 |
| [generation](ac3/generation/) | 按已有 runtime profile 对托盘、机床、交接、仓储、装配、物流与分组码垛建模。规则先产生可用技能实例、类型和循环域。M 只接收打散的调用集合及上游约束，模型自行建立控制边。 |
| [verification](ac3/verification/) | 解析声明式调用和作用域，追踪状态生产者、消费顺序与接口。局部修复优先使用可核验的确定性编辑，无法定位的区域交给受限模型补丁。无可解析源码时的重新生成单独标记。 |
| [simulation](ac3/simulation/) | 编译器从临时目录读取候选程序。Node 工作进程复用工作台引擎、研究点一的轨迹采样与注入机制，不加载参考控制器或增强守卫。 |
| [robustness](ac3/robustness/) | 以研究点一账本核验为基础，增加停位、身份、位姿、轴与分组绑定核查。S01 并发单独记录，S17 按预先规定的料箱映射核对。 |
| [experiments](ac3/experiments/) | 批次版本锁、同稿对照、确定性复查及独立补充实验。 |
| [reporting](ac3/reporting/) | 按首稿、修复、定稿和工况分母汇总，构建可复核归档。 |

[时序检查器](ac3/verification/temporal.py)在定稿后对名义通过的程序做有限展开。它按物料行解析真实调用参数，记录每个并行分支的完成事件，按请求、激活实例和事件次序核对发令、接单、完成、后继推进和同设备互斥。分支条件使用运行期专属数据时仍需设备提供者给出证据。该项额外复核没有将隐藏评分反馈给生成器。

证据包内 `source/` 收录本轮算法和测试，`dataset/` 保存输入快照，`study/` 为每份候选与修订，`physical/` 为按执行请求摘要索引的工作台编译数据与压缩回执。复核程序只使用归档中的数据，绝不直接执行归档里的脚本。复核时还需要当前仓库的工作台模型、通用源码与研究点一的评分模块。

控制树的确定性由固定输入与固定模型响应的重复转换来检查。不同抽样不要求生成相同程序。抽象转移与实际设备调用允许多对多，`trace-map.json` 的候选节点服务于排查，实际成立的条件以完成记录和物理回执为准。跨步静态检查只覆盖当前实现的规则，不能代替物理回放。
