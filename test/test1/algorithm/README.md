# 第二章实验算法与复核

[实验说明](../README.md) · [数据集](../dataset/README.md) · [结果](../results/README.md)

## 离线复核

从仓库根目录运行。需要 Python 3.10 及以上版本和 NumPy 1.24 及以上版本。脚本读取归档和本地模型，不执行证据包中的代码，不会启动设备、控制服务或新一轮正式仿真。

```powershell
python -B -X utf8 test/test1/algorithm/verify.py
```

[verify.py](verify.py) 依次核对工作台文件摘要、原始回放、分母、逐件评分、跨平台输入和两份 OpenPLC 证据包，复核表 2-8 的源程序与请求数、表 2-10 的逐场结果和表 2-11 的双端记录与计时，复算表 2-12 与表 2-13，并核对两幅数据图。工作台侧保留 3 个有效批次。OpenPLC 侧的当前目录比最初的算法位置多一层，离线校验只对 `common.py` 的仓库根目录定位做逐字节路径还原，评分代码和判据要求与冻结版本一致。压缩包内的旧路径键记录当时的运行环境。

## 按问题查源码

| 问题 | 入口 |
| --- | --- |
| 如何取得 18 场的订单、工艺、设备与 GLB | [输入装配](workbench/inputs.py) · [双种子编译与签名统计](workbench/freeze.py) |
| 如何生成或核对 60 个配对输入 | [变体生成](workbench/candidates.py) · [领域绑定](workbench/binding.py) |
| B1、B2 如何独立组织工步 | [配方](workbench/recipes.py) · [框架执行](workbench/actors.py) · [外部端口](workbench/external.ts) |
| M 与 A1、A2、A3 的差异 | [方法选择](workbench/controllers.ts) · [放行及身份判断](workbench/guard.ts) · [手写放行对照](workbench/handguard.ts) |
| 如何观察设备反馈并判定交付 | [回放](workbench/replay.ts) · [注入](workbench/faults.ts) · [证据](workbench/trace.ts) · [裁判](workbench/oracle.py) · [评分](workbench/evaluate.py) |
| 如何核对表 2-10 中的编译与整单验收结果 | [编译记录](../results/workbench/environment.json) · [逐场结果](../results/workbench/scenes.csv) · [三线表生成与校验](chapter_table.py) |
| 如何复算表 2-12 和表 2-13 | [数据分组](workbench/collect.py) · [论文统计](workbench/paper.py) |
| 如何转换工艺树并在真实软 PLC 中执行 | [公共前端](openplc/stage.py) · [ST 生成器](openplc/generate.py) · [控制模板](openplc/plc/control.st.in) · [设备映射](openplc/实现边界.md) |
| 如何核对 51 对轨迹、调度异常及计时复验 | [双端审计](openplc/audit.py) · [计时复验](openplc/replication.py) · [OpenPLC 复现步骤](openplc/复现.md) |

## 图表与重新执行

[工步统计](step_coverage.py)核对工艺源码、编译清单与 54 轮原任务回放。[双端统计](platform_metrics.py)配对 51 组日志，提取动作、实参、载荷、仿真时刻和冷启动耗时。统计方法参考 [RTSF 第 6 节](https://doi.org/10.1016/j.array.2026.101190)。这里保留两端实际提交次序，用两端请求数的较大值作分母，参数匹配以同位置的动作匹配为前提。逐动作时差基于仿真步，整轮耗时取自运行记录中的 `duration_s`。

[表格生成](study_tables.py)读取两份统计表，生成可编辑的[表 2-8 与表 2-11](../results/工步覆盖与跨平台验证三线表.docx)。下列命令在仓库根目录运行。前两条刷新 CSV，第三条生成 Word 文档，需要 `python-docx`。三条命令均可附加 `--check` 只读校验。第四条只输出 Obsidian 内嵌表格。

```powershell
python -B -X utf8 test/test1/algorithm/step_coverage.py
python -B -X utf8 test/test1/algorithm/platform_metrics.py
python -B -X utf8 test/test1/algorithm/study_tables.py
python -B -X utf8 test/test1/algorithm/study_tables.py --html-dir "$env:TEMP/ac-tables"
```

[表 2-10](../results/表2-10-代码编译与任务完成情况.docx) 使用工作台的编译记录和方法 M 的原始订单结果。运行 `python -B -X utf8 test/test1/algorithm/chapter_table.py --check` 可只读核对数据与表线。加上 `--html 表2-10.html` 可导出便于嵌入 Obsidian 的表格片段。去掉所有参数会重新生成 Word 文件，仅此步骤需要安装 `python-docx`。

[绘图程序](chapter_figures.py)根据双端事件和 S05 实验记录生成双端时序补充材料和图 2-16。使用 `python -B -X utf8 test/test1/algorithm/chapter_figures.py --check` 可只读核对。图 2-14 的三幅子图和图 2-15 随论文原图保存。图 2-15 以 S08 为例，输入区展示场景与工艺程序的控制结构，输出区展示执行结果及三维动画的两个时刻。

如需重新启动仿真，使用[工作台步骤](workbench/README.md)或[OpenPLC 步骤](openplc/复现.md)。新的运行记录留在独立工作目录。原始程序版本、设备映射实现和时间测量发生变化时，分批报告新旧结果。

工作台的 18 场原始订单和配对矩阵 来自 2026-12-14 记录。双端控制与计时复验来自 2026-12-22 记录。重新整理后，`test1/experiments/` 对应 `test1/algorithm/workbench/`，`test1/v4-st/` 的代码对应 `test1/algorithm/openplc/`。旧的 `test1/results/2026-12-14/` 对应 `test1/results/workbench/`。研究点三冻结的数据说明中仍可见这些历史路径。
