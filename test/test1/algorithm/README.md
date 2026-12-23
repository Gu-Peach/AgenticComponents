# 第二章实验算法与复核

[实验说明](../README.md) · [数据集](../dataset/README.md) · [结果](../results/README.md)

## 离线复核

从仓库根目录运行。需要 Python 3.10 及以上版本和 NumPy 1.24 及以上版本。脚本读取归档和本地模型，不执行证据包中的代码，不会启动设备、控制服务或新一轮正式仿真。

```powershell
python -B -X utf8 test/test1/algorithm/verify.py
```

[verify.py](verify.py) 依次核对工作台文件摘要、原始回放、分母、逐件评分、86 项记录修改、跨平台输入和两份 OpenPLC 证据包。工作台侧保留 5 个有效批次。OpenPLC 侧的当前目录比最初的算法位置多一层，离线校验只对 `common.py` 的仓库根目录定位做逐字节路径还原，评分代码和判据要求与冻结版本一致。压缩包内的旧路径键记录当时的运行环境。

## 按问题查源码

| 问题 | 入口 |
| --- | --- |
| 如何取得 18 场的订单、工艺、设备与 GLB | [输入装配](workbench/inputs.py) · [双种子编译与签名统计](workbench/freeze.py) |
| 如何生成或核对 60 个配对输入 | [变体生成](workbench/candidates.py) · [领域绑定](workbench/binding.py) · [额外变更](workbench/transfer.py) |
| B1、B2 如何独立组织工步 | [配方](workbench/recipes.py) · [框架执行](workbench/actors.py) · [外部端口](workbench/external.ts) |
| M 与 A1、A2、A3 的差异 | [方法选择](workbench/controllers.ts) · [放行及身份判断](workbench/guard.ts) · [手写放行对照](workbench/handguard.ts) |
| 如何观察设备反馈并判定交付 | [回放](workbench/replay.ts) · [注入](workbench/faults.ts) · [证据](workbench/trace.ts) · [裁判](workbench/oracle.py) · [评分](workbench/evaluate.py) |
| 如何复算表 2-11 至表 2-13 | [数据分组](workbench/collect.py) · [论文统计](workbench/paper.py) · [验收反例](workbench/audit_challenges.py) |
| 哪些程序属于图 2-20 | [SkiROS2 与手写 ST](workbench/extensions/README.md) |
| 如何转换工艺树并在真实软 PLC 中执行 | [公共前端](openplc/stage.py) · [ST 生成器](openplc/generate.py) · [控制模板](openplc/plc/control.st.in) · [设备映射](openplc/实现边界.md) |
| 如何核对 51 对轨迹、调度异常及计时复验 | [双端审计](openplc/audit.py) · [计时复验](openplc/replication.py) · [OpenPLC 复现步骤](openplc/复现.md) |

## 重跑和重算的区别

如需重新启动仿真，使用[工作台步骤](workbench/README.md)或[OpenPLC 步骤](openplc/复现.md)。新的运行记录留在独立工作目录。原始程序版本、设备映射实现和时间测量发生变化时，分批报告新旧结果。

工作台的 18 场、主矩阵与 V4a 来自 2026-12-14 记录。双端控制与计时复验来自 2026-12-22 记录。重新整理后，`test1/experiments/` 对应 `test1/algorithm/workbench/`，`test1/v4-st/` 的代码对应 `test1/algorithm/openplc/`。旧的 `test1/results/2026-12-14/` 对应 `test1/results/workbench/`。研究点三冻结的数据说明中仍可见这些历史路径。
