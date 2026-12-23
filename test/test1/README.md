# 研究点一　工艺领域语言的编译、执行与约束验证

本目录对应论文第二章第 2.3 节。先检查已知工艺能否从源程序编译并完成车间任务，再把同一控制树交给 OpenPLC 执行。方法对比和消融分别检验不同方案的处理结果，以及各项机制对结果的影响。

[配对输入与场景](dataset/README.md) · [算法与复核](algorithm/README.md) · [论文图表索引](results/README.md) · [相关文献](papers/README.md)

| 论文小节 | 主要问题 | 实测结果和证据 |
| --- | --- | --- |
| 2.3.1 实验场景与实验设置 | 验证范围有多大 | 18 个原始订单，选 6 场构造 60 个输入，共 456 个方法与输入组合。[用例矩阵](dataset/workbench/实验用例矩阵.json) |
| 2.3.2 工艺领域语言的编译与仿真执行验证 | 能否编译并完成订单 | 代码编译通过率为 100%（18/18），任务完成率为 94.4%（17/18）。S06 第四件受阻后受控停止，出库交付量 0/4。[表 2-10](results/表2-10-代码编译与任务完成情况.docx) · [逐场结果](results/workbench/scenes.csv) |
| 2.3.3 基于结构化文本的跨平台执行验证 | 更换控制后端能否保持执行语义 | 12 个包自动生成并部署，16/16 个动态主输入双端一致，8/8 个合法输入完成交付。[表 2-11](results/openplc/table2-11.md) · [双端事件与 ST](results/openplc/index.html) |
| 2.3.4 不同工艺描述方法的对比实验 | 哪些缺陷能在错误交付前被定位 | 在相同 24 个缺陷上，M0 与 M 分别直接检出 13 和 16 个，错交分别为 13 和 0 件。两个增强对照也实现零错交。[表 2-12](results/workbench/defect-detection.csv) |
| 2.3.5 关键机制消融实验 | 三项机制各自影响什么 | 弱化领域绑定后检出由 12/12 降至 4/12。弱化身份核对后反馈误关联由 0/6 升至 5/6。移除放行检查后错交由 0 增至 13 件。[表 2-13](results/workbench/ablations.csv) |

## 怎样读结果

**编译与任务完成**均以 18 份原始订单为分母，每份订单对应一份参考程序。程序通过静态检查并生成包含工艺控制树的场景包，计为编译通过。工作台再绑定设备驱动并运行程序，独立验收程序按任务书核对每件工件的工序、交付和终态，全部满足才计为整单完成。三次回放只计一份订单。S06 受阻后，即使物料获得支承且驱动已停稳，仍然没有完成出库要求。

**跨平台执行**以工作台调度器 M 为 N 端，自动生成的 ST 在 OpenPLC v4.4.1 上作为 P 端运行。两端各自驱动一份 Jolt 仿真世界。16 个动态主输入与 1 个负对照分别执行三轮，形成 51 对轨迹。负对照在两端每轮都错交了 4 件未焊工件。主批次与另行执行的 51 次计时复验分别跳过了 40 和 5 个计划调度周期，结果仅支持所测工艺的锁步执行一致性。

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
