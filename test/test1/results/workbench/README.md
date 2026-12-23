# 工作台实验结果　2026-12-14

[六页结果册](实验结果册.pdf) · [逐例浏览](report.html) · [第二章图表](../README.md) · [设计和判据](../../README.md) · [复核步骤](../../algorithm/workbench/README.md)

## 实验范围

| 批次 | 实际记录 | 用途 |
| --- | ---: | --- |
| confirmed | 1,216 | 六场配对。456 个组合中 76 个在静态阶段各拒绝一次，2 个在准备阶段各拒绝三次，其余 378 个各有三轮物理回放 |
| all18 | 36 | 其余 12 个原任务使用 M0，各回放三次 |
| completeM | 36 | 同 12 个原任务使用 M，各回放三次 |
| extra | 70 | 图 2-20 中 SkiROS2 的 20 个输入和手写 ST 的 6 个输入。含 4 次静态拒绝和 22 个组合各三轮运行 |
| transfer | 48 | 四个冻结后追加变更，每项由四种方法各回放三次 |
| 合计 | 1,406 | 按批次、用例、方法和轮次逐条登记，等内容的压缩轨迹按原始摘要去重为 522 份 |

原始工作台发布中还有开发探针、旧修订、单独的 S16 版本对照及恢复原订单的回归记录。本目录只保留上表五个批次。筛选改变了 ZIP 文件摘要，保留记录的 gzip 内容与各自的原始 SHA-256 不变。原包和当前包的摘要均记录在[环境清单](environment.json)中。

## 从论文结果反查证据

1. 在[配对表](matrix.csv)按场景、变体、方法筛选。例如设为 S08、D4、M。记录中的 `trace_id` 可定位到 [summary.json](summary.json) 的 `evidence` 项。
2. 在[运行索引](runs.csv)按 `confirmed / S08-D4 / M / 1` 找到 `path`。从 [evidence.zip](evidence.zip) 读取该路径并按 gzip 解压，即可核对 `events`、`control.guards`、`world.tableMaterial`、`world.delivered` 与租约变化。
3. 在相同输入下对照 M0 和 M−A3。首次卸料时刻相同，M 阻止了请求，M0 与 M−A3 放行后均已出现错误交付。可与[图 2-19 的关键证据](case-evidence.json)交叉核对。

[场景原始数据](../../dataset/scenes/) · [表达与签名汇总](e1-inventory.json) · [缺陷直接检出统计](defect-detection.csv) · [变更](changes.csv) · [额外四项输入](transfer.csv) · [文件校验](checksums.sha256)

## 计数说明

- 六场的 O 在主矩阵和 18 场原始任务中共用同一份证据。表中的 1,406 是运行或拒绝记录数，含重复轮次，不是独立订单数。
- [extensions.csv](extensions.csv) 的 B3-core 只覆盖 S03、S08。手写 ST 仅测试 S01 单盘和 S08 单件。第 2.3.5 节自动翻译的整单实验单独见 [OpenPLC 结果](../openplc/README.md)。
- `first_tick` 是归档采集器可见的首个诊断或状态变化时刻。补充对照 S03-F2 在第 817 步取消，观察 1,800 步后仍无法确认停稳。该例标为待处置，不计确认停止。
