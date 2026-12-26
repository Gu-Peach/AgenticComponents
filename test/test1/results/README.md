# 第二章图表与实测证据

[工作台结果](workbench/README.md) · [双端结果](openplc/README.md) · [复核说明](../algorithm/README.md)

[表 2-8 和表 2-11 的 Word 三线表](工步覆盖与跨平台验证三线表.docx)分别按场景和执行平台编排。[表 2-10](表2-10-代码编译与任务完成情况.docx)列出各场景的编译和任务验收结果。

| 论文位置 | 图表 | 证据 |
| --- | --- | --- |
| 2.3.1 | [图 2-14（a）三维资产](figures/图2-14a-三维资产集合.svg) · [（b）工艺场景](figures/图2-14b-工艺场景集合.svg) | [模型库](../../../apps/public/modles/) · [18 份场景输入](../dataset/scenes/) |
| 2.3.1 | [表 2-8 工步类型与请求数](step_coverage.csv) | [原始工艺](../dataset/scenes/) · [请求记录](workbench/scenes.csv) · [分类规则](../algorithm/step_coverage.py) |
| 2.3.2 | [图 2-14（c）方法与输入](figures/图2-14c-配对实验的输入类别与方法组合.svg) · 表 2-9 | [六场任务要求](../dataset/workbench/实验用例矩阵.json) · [方法与检查设置](../dataset/workbench/protocol.json) · [456 组结果](workbench/matrix.csv) |
| 2.3.3（1） | [图 2-15 工业场景行为仿真平台的组成与执行流程](figures/图2-15-工业场景行为仿真平台的组成与执行流程.svg) | [S08 工艺程序](../dataset/scenes/S08/process.py) · [工作台行为引擎](../../../apps/src/runtime/engine/SceneRuntimeProgram.ts) · [三维位姿更新](../../../apps/src/renderer/bindSceneVisuals.ts) |
| 2.3.3（1） | [表 2-10 代码编译与任务完成情况](表2-10-代码编译与任务完成情况.docx) · [交互报告](workbench/report.html#orders) | [编译记录](workbench/environment.json) · [任务交付](workbench/scenes.csv) |
| 2.3.3（2） | [表 2-11 双端动作和时间](platform_metrics.csv) · [逐例核验](openplc/table2-11.md) | [N 事件](openplc/trace_events_N.jsonl) · [P 事件](openplc/trace_events_P.jsonl) · [51 对轨迹](openplc/pair_verdicts.csv) |
| 2.3.3（2）补充 | [双端执行与独立核验](figures/补充-同一工艺控制树的双端执行与独立核验.svg) · [双臂并行与漏焊放行](figures/补充-双臂并行与漏焊放行的双端对照.svg) | [ST 实现说明](../algorithm/openplc/实现边界.md) · [生成的程序](openplc/programs/) |
| 2.3.3（3） | [表 2-12 六方法对比](workbench/defect-detection.csv) · [图 2-16 漏加工与发盘](figures/图2-16-漏加工时的发盘决策与交付结果.svg) | [设备请求、放行与实际离场](workbench/case-evidence.json) · [全部方法判定](workbench/summary.json) |
| 2.3.3（4） | [表 2-13 关键机制消融](workbench/ablations.csv) | [配对输入与结果](workbench/matrix.csv) · [封存原始回执](workbench/evidence.zip) |

表 2-8 的控制结构按程序节点统计，设备行为按用途归类。请求数仅计设备动作提交，S06 计至受控停止。表 2-11 选取 S01、S08 的原任务及合法变更，将数据文件中的 C1、C2、C3 分别记为 Δ1、Δ2、Δ3。以 N 为参照，P 的序列与参数按提交位置核对。仿真时长以总步数除以 60 计算。平均时差按对应请求提交的仿真时刻取绝对差的均值。整轮耗时取三次冷启动的实测均值，含仿真进程、平台、通信与日志开销。

工作台数据来自 2026-12-14 的三个有效批次。跨平台数据来自 2026-12-22 的 102 次正式运行。另行进行的 51 次 PLC 计时复验只用于解释调度间隔，详见[计时报告](openplc/计时复验.md)。静态拒绝、正常订单、程序缺陷、故障注入和负对照的分母各自独立。
