# 项目证据核对表

先读 `test/README.md` 和对应研究点的 README。用[章节与证据表](../../thesis-collab/references/evidence.md)定位源码与原始记录。独立核实本轮 `evidence.md` 的每项关键论断，也要从正文反查台账遗漏的主张。以下例子针对特定归档，换批次时重查协议和结果。

对每个关键数字记下数据路径、行筛选条件或 JSON 字段、方法与版本、统计单位、分子分母、聚合顺序和舍入位数。对齐正文、图、表后再判断结论。同一输入的多次尝试、随机种子、回放和独立场景分别计数。检查负例、超时、缺失值的处理，禁止把缺测填零。改进幅度区分相对百分比与百分点。

## 第二章 · 设备契约和工艺语言

- 从 `validate_contract` 和 `SceneParser.compile` 查静态能力。声明了端口不能单独证明设备已经读写该信号。找请求身份、受控设备和物料匹配的完成帧，再查 `test/test1/algorithm/workbench/oracle.py` 的 `assess` 如何独立验收。
- 核查消融时先对齐共同输入。以 `test/test1/results/workbench/ablations.csv` 的 M-A3 为例，`cases` 计输入，`bad_units` 计错交件。不能把 6 项输入上的 13 件错交折成 13/6 的失败率。
- 对比双端执行时单列负对照和计时复验。若声称实时性，核查时钟、跳过的调度周期及与物理设备的差异。仿真锁步一致不能单独证明实际产线实时性。

## 第三章 · 路线与工艺点

以下归档相对 `test/test2/algorithm/results/`。

1. 工步主张查 `stage1-process-steps-v10/Sxx/deterministic/stage1/` 下的 `steps.json`、`validation.json`、`execution.json`。符号校验的分母是相应订单组。双视角的贡献要有输入和预算可比的去图对照。
2. 几何与执行查 `stage2-geometry-v3/tables/runs.csv`。筛选场景、配置、方法、种子和验证范围，用“相对目录”追到 `points.json`、`request.json`、`replay.json`、`audit.json`。对照 `test/test2/algorithm/src/stage2/assessment.py` 的 `grade`，首次联合通过要求几何可行、目标达成、参数绑定核验及动作审计无问题。单独的 E2、诊断回放成功、导航通过均不足以推断整单联合通过。参考程序回放验证规划参数，生成程序另查第四章。
3. 验证 S06 的预判和诊断时按 `candidate_sha256` 关联求解与回放。核对 `validation_only`、`goal_succeeded` 和最终持件者。仅有回放失败不能倒推出求解时已识别。
4. 统计按 `statistics_report.py` 的 `cell_stats` 和 `summary` 复算。以全部配置 B2 为例，检查 480 次运行是否覆盖 48 个配置、每个配置是否恰有 10 个不同种子。用配置均值再按父场景分组，复核 `tables/method-summary.csv` 的两种权重。检查“更快”的依据时查 `efficiency.py` 的分母，首次可行时间中位数只统计找到解的运行，总求解时间包括失败。缺少可行解的运行不能按 0 秒填充。

## 第四章 · 生成、修复和鲁棒性

按 `test/test3/docs/研究.md` 明确待评对象。以下归档相对 `test/test3/results/`。

- 在 `2026-12-16/tables/generation.csv` 对比同一应答的 `raw_pass`、`passed` 两列，依赖检查带来的增益不能全部归因于模型。重复出现的规则对照 `rule_pass` 按配置核对。审查“局部修复”时在 `tables/repairs.csv` 核对 `repair_type` 和源码差异，区分重排、大改和局部修改。
- `2026-12-15/tables/conditions.csv` 的 240 行属于该批次冻结版本。用 `case`、`program` 及 `condition` 查 `expected`、`eligible`、`triggered`、`delivered`、`passed` 和失败检查。结合 `programs/index.csv` 的 `sha256` 及 `test/test3/algorithm/ac3/robustness/freeze.py` 查程序、输入、引擎和任务书的一致性。未触发的扰动无法证明耐受。合规停止不等于交付。
- 后一批次的名义工况成绩不得继承前一批次的鲁棒性分数。若稿件声称新版本也已验证，要求提供该版本冻结记录和对应工况回执。仅需纠正描述时建议分别报告两批实验。
