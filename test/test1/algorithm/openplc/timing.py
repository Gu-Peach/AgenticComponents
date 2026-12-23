
"""Summarize the measurement replication without replacing the originally registered estimates."""
from pathlib import Path
import json,csv,collections,sys
ROOT=Path(__file__).resolve().parent
D=ROOT.parents[1]/'results/openplc'
def read(p):return json.loads((D/p).read_text('utf8'))
def rows(p):
    with (D/p).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def build():
    a=read('summary.json')
    b=read('checks/replication.json')
    orig=rows('overruns.csv')
    assert sum(int(x['missing_periods']) for x in orig)==a['overruns']
    assert b['runs']==51 and b['confirmed_count']==51
    assert b['ticks']==a['ticks'] and b['frames']==a['frames']
    assert all(b[k]==51 for k in ('identical_decisions','identical_trace','identical_inputs','identical_outputs'))
    assert a['overruns']==40 and a['dispatch_gaps']==34 and all(r['crosses_4KiB']=='True' for r in orig)
    assert b['overruns']==b['native_skip_counter']
    changed=rows('checks/replication-gaps.csv') if b['dispatch_gaps'] else []
    affected='、'.join(f"{r['case_id']} 第 {r['rep']} 轮（{r['missing_periods']} 个周期）" for r in changed)
    text=f"""# 计时复验 · 记录写盘与软 PLC 调度间隔

[主批次结果](README.md) · [主批次逐轮表](plc_runtime_metrics.csv) · [主批次异常间隔](overruns.csv) · [复验明细](checks/replication.csv) · [复验原始记录](timing-replication.zip)

## 发现与假设

检查 OpenPLC 的 \`core.log\` 时发现，主批次有 26 次运行出现 \`scan overrun\` 告警。此前只用完成扫描的结束时间减开始时间，漏掉了调度器发现上轮尚未结束而跳过的唤醒机会。当前表格保留两个独立计数。运行时只在首个跳过周期和之后每 50 个周期打印一次告警，不能用日志行数直接代替跳过次数。

设周期 $T=5$ ms，第 $i$ 次实际扫描的计划、开始和结束时刻分别为 $d_i,s_i,e_i$。对已执行的扫描测量 $e_i-s_i$。若计划时刻连续且任务周期固定，两个相邻时间戳之间跳过的周期为 $(d_{{i+1}}-d_i)/T-1$。本轮仅配置一个周期任务。每个间隔都核对了严格递增与周期整倍数。

主批次的 34 处异常间隔全部紧随计时记录跨过 4 KiB 文件缓冲边界的扫描，其中 28 处间隔 10 ms、6 处间隔 15 ms，合计跳过 40 个周期。单行记录 40 字节，按第 $i$ 条记录末字节的页号与前一记录比较。计时探针在获取结束时间戳之后、更新任务完成计数之前调用标准 I/O，写盘可能延迟调度器收到完成信号。这个相关性提供了复验动机。

## 控制变量与复验结果

保留全部原始记录，追加 51 次 P 端独立冷启动。复验维持同一份工作台程序、相同的 ST 源码与二进制、I/O 插件、5 ms 周期、三轮并发方式和场景次序。改动限定于[计时采集](../../algorithm/openplc/plc/passive.py)，运行中写入定长内存数组，停止并等待任务线程退出后统一输出。调度停止时另读原生 \`overrun_count\`。两批在不同墙钟时间运行，未控制系统背景负载，不能把差额全部归因于文件写盘。

| 指标 | 主批次 P | 停机后写盘复验 P |
| --- | ---: | ---: |
| 运行轮数 | 51 | {b['runs']} |
| 物理推进 tick | {a['ticks']:,} | {b['ticks']:,} |
| Modbus 确认帧 | {a['frames']:,} | {b['frames']:,} |
| 实际任务扫描 | {a['scans']:,} | {b['scans']:,} |
| 单次扫描自身超过 5 ms | {a['scan_exceeds_period']} | {b['scan_exceeds_period']} |
| 从计划时刻到执行结束超过 5 ms | {a['response_overruns']} | {b['response_overruns']} |
| 有调度跳过的轮数 | {a['runs_with_skips']} | {b['runs_with_skips']} |
| 异常计划间隔数 | {a['dispatch_gaps']} | {b['dispatch_gaps']} |
| 间隔复算的跳过周期数 | {a['overruns']} | {b['overruns']} |
| 运行时直接读取的跳过计数 | 未采集，保留告警 | {b['native_skip_counter']} |
| 实际扫描均值 / P95 / 最大值（μs） | {a['scan_us']['mean']:.3f} / {a['scan_us']['p95']:.3f} / {a['scan_us']['max']:.3f} | {b['scan_us']['mean']:.3f} / {b['scan_us']['p95']:.3f} / {b['scan_us']['max']:.3f} |
| 帧往返均值 / P95 / 最大值（ms） | {a['frame_rtt_ms']['mean']:.3f} / {a['frame_rtt_ms']['p95']:.3f} / {a['frame_rtt_ms']['max']:.3f} | {b['rtt_ms']['mean']:.3f} / {b['rtt_ms']['p95']:.3f} / {b['rtt_ms']['max']:.3f} |
| 整步均值 / P95 / 最大值（ms） | {a['step_ms']['mean']:.3f} / {a['step_ms']['p95']:.3f} / {a['step_ms']['max']:.3f} | {b['step_ms']['mean']:.3f} / {b['step_ms']['p95']:.3f} / {b['step_ms']['max']:.3f} |

复验中出现异常间隔的记录为{affected}。详见[复验异常间隔](checks/replication-gaps.csv)。复验的 51 个原生计数均与时间戳复算结果一致。跳过的调度周期与响应超限不是互斥统计项目，不可相加。

**控制结果**　以输入、轮次为键，逐帧比较 120 个输入字和 48 个输出字，只对齐随机会话号。两批全部 51 组寄存器映像与封存的决策、物理反馈和最终账本一致。未发生锁步协议漏帧，控制器按逻辑 tick 推进。主表仍按 102 次运行和 51 个双端配对统计，追加的 51 次只验证计时采集的影响。

**结论边界**　把计时样本留在内存中后，跳过周期数由 {a['overruns']} 变为 {b['overruns']}。普通 WSL 仍可发生调度迟滞，实验不支持“软 PLC 零超期”的结论。已完成的周期任务执行时间、任务调度保证、通信往返和仿真整步时间应分别解释。

[运行时原生调度逻辑](https://github.com/Autonomy-Logic/openplc-runtime/blob/v4.4.1/core/src/plc_app/plc_state_manager.cpp) · [主批次计时钩子](../../algorithm/openplc/plc/runtime.py) · [复验核对实现](../../algorithm/openplc/replication.py) · [汇总数据](checks/replication.json)
"""
    (D/'计时复验.md').write_bytes(text.encode())
if __name__=='__main__':build()
