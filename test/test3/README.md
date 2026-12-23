# 研究点三 · 工艺程序生成、校验修复与跨工况验证

[第二轮交互结果](results/2026-12-16/index.html) · [第二轮报告](results/2026-12-16/README.md) · [源码与复现指南](algorithm/OPTIMIZATION.md) · [阶段验收与设计](docs/研究点三方案评估与实验设计.md)

## 第二轮 · 优化 3.1 和 3.2

| 指标 | 原结果 | 优化后 | 说明 |
|---|---|---|---|
| 首稿整单通过 | 19/54 | 54/54 | 18 个可行配置各试 3 次。模型原分组直接展开 48/54。相同工具的无模型对照 18/18。 |
| 单缺陷首轮修好 | 22/24 | 24/24 | 原方法与新方法两轮内均为 24/24。 |
| 原自然失败稿修复 | 4/18 | 18/18 | 主方法中 10 份局部修改、2 份重排、6 份较大改动。该组已经用于开发。 |
| 扩展集 | 冻结的主方法 55/145 | 两次追加实验依次 95/145 和 125/145 | 补充版本已查看扩展集，下游通过的 125 份中 107 份属于较大改动。 |
| 3.3 跨工况 | 240 条记录 | 原样保留 | 新程序只做名义工况仿真，没有沿用旧程序的鲁棒性分数。 |

[工步控制图](algorithm/ac3/optimize/graph.py) · [主方法修复](algorithm/ac3/optimize/cardinality.py) · [补充修复](algorithm/ac3/optimize/alignment.py) · [生成明细](results/2026-12-16/tables/generation.csv) · [修复明细](results/2026-12-16/tables/repairs.csv) · [原始证据](results/2026-12-16/evidence.zip)

## 第一轮 · 完整对照和 3.3

[第一轮交互结果](results/2026-12-15/index.html) · [第一轮实验报告](results/2026-12-15/README.md) · [运行和复核](algorithm/README.md)

**如何阅读本轮结果。** 对每个候选先做首稿验收，再给失败稿最多两次修复机会，最后冻结首个通过版本并按登记工况复验。生成器继承研究点二的主要技能分工，工作台对真实生成的 `process.py` 从头编译、按固定步长运行，评分器读取独立任务书和物理回执。发布场景及工作台运行代码保持原样。

| 阶段 | 代码入口 | 结果和验收 |
|---|---|---|
| 数据准备 | [版本和字段核对](algorithm/ac3/datasets/inputs.py) · [迁移输入](algorithm/ac3/datasets/transfer.py) | [数据说明](dataset/README.md) · [生成任务](dataset/generation.jsonl) |
| 3.1 生成 | [技能实例化](algorithm/ac3/generation/planner.py) · [参数表](algorithm/ac3/generation/catalog.py) · [控制树与输出器](algorithm/ac3/generation/tree.py) · [模型生成](algorithm/ac3/generation/submit.py) | [首稿与最终结果](results/2026-12-15/tables/generation.csv) · [复编译检查](results/2026-12-15/tables/determinism.csv) |
| 3.2 校验与修复 | [跨步诊断](algorithm/ac3/verification/inspect_dsl.py) · [局部修复](algorithm/ac3/verification/repair.py) · [同稿对照](algorithm/ac3/experiments/paired.py) | [七组对照](results/2026-12-15/tables/repair-methods.csv) · [逐稿诊断与回归](results/2026-12-15/tables/repairs.csv) |
| 3.3 鲁棒性 | [冻结与回放](algorithm/ac3/robustness/freeze.py) · [轨迹核验](algorithm/ac3/robustness/evidence.py) · [工况评分](algorithm/ac3/robustness/score.py) | [工况结果](results/2026-12-15/tables/conditions.csv) · [验收器反例](results/2026-12-15/tables/controls.csv) |
| 完整证据 | [复算器](algorithm/ac3/reporting/archive.py) | [程序索引](results/2026-12-15/programs/index.csv) · [原始证据包](results/2026-12-15/evidence.zip) · [运行版本](results/2026-12-15/protocol.json) |

## 四个可追溯的修复案例

| 场景 | 问题 | 查看证据 |
|---|---|---|
| S02 分层装盘 | 后续供料超时。将机械臂撤离移回逐件循环后恢复交付。 | [初稿](results/2026-12-15/repair-examples/S02/initial/process.py) · [修改](results/2026-12-15/repair-examples/S02/r1/change.diff) · [复验](results/2026-12-15/repair-examples/S02/r1/assessment.json) |
| S09 轮毂装配 | 工具未归位。模型在本地限定的行范围内调整回位与释放顺序。 | [诊断](results/2026-12-15/repair-examples/S09/initial/diagnosis.json) · [修改](results/2026-12-15/repair-examples/S09/r1/change.diff) · [复验](results/2026-12-15/repair-examples/S09/r1/assessment.json) |
| S05 机加工 | 人为删掉加工动作。工件虽然回到原槽，仍缺少加工回执。 | [原始评分](results/2026-12-15/repair-examples/S05/initial/assessment.json) · [补入加工](results/2026-12-15/repair-examples/S05/r1/change.diff) |
| S08 转台焊接 | 真实初稿同时出现单位、工具和抓取帧错误，允许的两轮修改未解决全部问题。 | [初稿](results/2026-12-15/repair-examples/S08/initial/process.py) · [修订记录](results/2026-12-15/repair-examples/S08/repair.json) · [剩余错误](results/2026-12-15/repair-examples/S08/r2/diagnosis.json) |

## 主要发现

- **生成。** 17 个原始可行订单另加 S06-low 仓储正例。B0 采用规则和协议适配器，18/18 通过。模型分步组 M 共 54 次尝试，首稿 19 次、修复后 27 次通过。原 S06 四件仍独立记录为几何阻断。
- **修复。** 受控单点缺陷与自然生成错误分开计分。R3 在 24 份受控缺陷上全部修复，在 18 份真实失败稿上修复 4 份。同一批真实失败稿中，无诊断重采样修好 6 份。真实错误经常同时涉及多个动作与作用域。
- **验证。** 77 个唯一任务与程序组合共 240 条工况记录，包含参考对照、主实验及迁移试验。S03 错身份完成反馈可能被消费，S01 重放旧反馈会出现无法确认停稳的情况。原始控制器与不同生成程序均可能遇到此类问题。
- **时序复核。** 对所有名义复验通过的 74 种组合，逐一核对了 6,588 次请求与 7,051 条依赖。见[时序检查结果](results/2026-12-15/tables/temporal.csv)、[S01 逐请求时序](results/2026-12-15/programs/S01/M/temporal.json)及[停位敏感性图](results/2026-12-15/S01-offsets.svg)。
- **补充实验。** H 保留规则确定的强制时序，只允许模型安排独立分支优先级与合法策略。34 次尝试中 10 次由规则独立完成。格式反馈后 33 次通过，25 份源码与 B0 相同。H 属于查看主实验结果后的补充方案。

## 从一份可回放程序开始

以 [S01 的 M 首稿](results/2026-12-15/programs/S01/M/process.py)为例，打开同目录的[编译树](results/2026-12-15/programs/S01/M/tree.json)、[绑定与请求](results/2026-12-15/programs/S01/M/bindings.json)、[名义验收](results/2026-12-15/programs/S01/M/acceptance.json)和[跨工况结果](results/2026-12-15/programs/S01/M/conditions.json)。其他入口包括 [S02 修复后程序](results/2026-12-15/programs/S02/M/process.py)、[S08 加工接口](results/2026-12-15/programs/S08/M/bindings.json)与 [S06 阻断依据](results/2026-12-15/programs/S06/blocker.json)。

在仓库根目录，无需模型调用即可复核归档。

```powershell
python -B -X utf8 test/test3/algorithm/main.py verify
```

本轮只覆盖已有工作台的候选仿真和离散测试条件。真实设备、全轨迹可达性、未见工厂迁移与连续扰动容差均不在已验证范围内。
