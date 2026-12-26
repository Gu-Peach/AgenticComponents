# 研究点一　工艺领域语言的编译、执行与约束验证

本目录保存论文第二章第 2.3 节的实验及第 2.2.3 节的[行为引擎架构与求解规则](docs/行为引擎.md)。第 2.3.1 节说明数据集构建，第 2.3.2 节给出四项实验的设计，第 2.3.3 节按相同顺序报告结果。

[配对输入与场景](dataset/README.md) · [算法与复核](algorithm/README.md) · [论文图表索引](results/README.md) · [相关文献](papers/README.md)

| 论文小节 | 主要问题 | 实测结果和证据 |
| --- | --- | --- |
| 2.3.1 实验数据集构建 | 原始样本与变体如何构成 | 18 个原始场景，六场的 6 项原任务与 54 项派生输入构成 60 项配对输入。[表 2-8](results/step_coverage.csv) · [用例矩阵](dataset/workbench/实验用例矩阵.json) |
| 2.3.2 实验方案设计 | 四项实验如何比较和判定 | 全场景编译与执行、S01 和 S08 双端验证、六方法对比（360 组）、三项消融（96 组）。[分组图](results/figures/图2-14c-配对实验的输入类别与方法组合.svg) · [方法与条件](dataset/workbench/protocol.json) |
| 2.3.3（1）编译与仿真执行 | 能否编译并完成整单 | 18/18 通过编译，17/18 完成任务。S06 因带载净空不足受控停止，出库 0/4 件。[表 2-10](results/表2-10-代码编译与任务完成情况.docx) · [逐场结果](results/workbench/scenes.csv) |
| 2.3.3（2）跨平台执行 | 同一控制树能否保持执行行为 | 12 份程序生成并加载 ST，16/16 项动态主输入两端一致，8/8 项合法输入均完成交付。[表 2-11](results/工步覆盖与跨平台验证三线表.docx) · [逐轮记录](results/platform_metrics.csv) · [双端事件与 ST](results/openplc/index.html) |
| 2.3.3（3）方法对比 | 哪些缺陷能在错交前被定位 | M0 和 M 分别直接检出 13/24 和 16/24 项缺陷，错交分别为 13 件和 0 件。B1+、B2+ 同样没有错交。[表 2-12](results/workbench/defect-detection.csv) |
| 2.3.3（4）关键机制消融 | 每项检查起什么作用 | 弱化领域绑定后直接检出由 12/12 降至 4/12。弱化身份核对后反馈误关联由 0/6 升至 5/6。移除放行检查后错交由 0 件增至 13 件。[表 2-13](results/workbench/ablations.csv) |

## 怎样读结果

**编译与任务完成**均以 18 份原始订单为分母，每份订单对应一份参考程序。程序通过静态检查并生成包含工艺控制树的场景包，计为编译通过。工作台再绑定设备驱动并运行程序，独立验收程序按任务书核对每件工件的工序、交付和终态，全部满足才计为整单完成。三次回放只计一份订单。S06 受阻后，即使物料获得支承且驱动已停稳，仍然没有完成出库要求。

**跨平台执行**中，N 端使用完整方法 M 的自研行为引擎，负责工艺调度、资源仲裁、请求关联和在线放行。P 端由 OpenPLC v4.4.1 执行自动生成的 ST，承担相同的控制决策。独立验收程序分别核验两端的原始记录。两端各自驱动一份 Jolt 仿真世界。16 个动态主输入与 1 个负对照分别执行三轮，形成 51 对轨迹。负对照在两端每轮都错交了 4 件未焊工件。主批次与另行执行的 51 次计时复验分别跳过了 40 和 5 个计划调度周期，结果仅支持所测工艺的锁步执行一致性。

**缺陷与故障**分别考察错误能否被直接指出，错误交付是否已经发生，以及反馈是否被正确归属。S05 漏加工时，M0、M 的整单验收均失败，但 M 在发盘前拒绝提交请求，九件工件都留在原槽。消融只在对应的共同输入上逐一比较。

## 阅读与复核

| 入口 | 工作台 | OpenPLC |
| --- | --- | --- |
| 结果册 | [工作台结果册](results/workbench/实验结果册.pdf) | [跨平台结果册](results/openplc/OpenPLC实验结果册.pdf) |
| 逐例复查 | [交互报告](results/workbench/report.html) | [工艺树、ST 与事件](results/openplc/index.html) |
| 原始证据 | [运行索引](results/workbench/runs.csv) · [归档](results/workbench/evidence.zip) | [配对明细](results/openplc/pair_verdicts.csv) · [归档](results/openplc/evidence.zip) · [计时复验](results/openplc/计时复验.md) |

在仓库根目录执行下列命令，可离线复算。需要 Python 3.10 及以上、NumPy 1.24 及以上，以及仓库中的工作台模型，无需启动 PLC。

```powershell
python -B -X utf8 test/test1/algorithm/verify.py
```

设备建模资料包括[图 2-3](docs/fig2-3_behavior_contract_comparison.svg)与[PLC 接口展示](docs/plc-modules.html)。原 [modles](modles/) 中的传送带契约仍由工作台单元测试读取。实验使用的正式模型以[场景清单](dataset/scenes/manifest.json)为准。
