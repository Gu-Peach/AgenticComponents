# 设备 Agent 终端实验

**[最终验收报告](results/batch-218b1e7e3e/验收报告.md) · [逐场用量](results/batch-218b1e7e3e/逐场验收.csv) · [逐设备逐阶段](results/batch-218b1e7e3e/各设备各阶段.csv) · [迭代记录](results/迭代与复核.md)**

固定版本 `0a04638738a7` 的 18 个原始场景均符合离散验收预期，17 场整单交付，S06 正确停止。另有两个独立变体通过。正式 18 场共 5,585 次请求，首次答复按结构与业务约束通过 5,573/5,577。

本目录是独立的 Python 仿真入口。读取仓库中 `apps/public/scene/S01` 至 `S18` 的本地数据，不启动网页、工作台服务器或三维引擎。测试对象包括 Skill 正文与章节、模型作出的结构化选择、实例间消息、互斥资源、物料归属和独立任务书。模拟时间不代表真实产能。

[方案及验收口径](方案.md) · [A0 用例](tests/Skill加载与执行效果验收.md) · [输入与输出接口](protocols/接口约定.md) · [主 Agent](supervisor/SKILL.md) · [机械臂示例](skills/robot-arm/SKILL.md)

本次运行的 [S16 先导报告](results/gate-f3744583fb/先导验收.md) 和 [S14 双候选试验](results/S14-choice/双候选盲测.md) 分开保留。前者检验装配、通信、异常与交付，后者检验两个可选对象的优先级判断。

## 本机准备

在本目录启动 Python 3.10 或更新版本。首次安装和后续运行应使用同一个解释器。以下为 PowerShell 命令。

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
```

实际请求统一从本目录的本地环境配置读取 `LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY`。服务需提供 HTTPS 的聊天补全接口并返回请求身份、指定模型标识和 JSON。根地址自动补充 `/v1/chat/completions`。密钥仅用于客户端鉴权，切勿把包含凭据的文件纳入提交。原始模型业务输入和本地计数数据库保存在忽略的 `runs/`，请限制其访问范围。

## 运行入口

真实验收会发出大量模型请求。只想检查已有结果时使用下节的离线命令。

| 目标 | 在本目录下的命令 |
| --- | --- |
| 用新运行号做 A0、S16 名义、扰动、持载取消，然后验收原始 18 场和两个变体 | `.venv/Scripts/python.exe -B -X utf8 -m twin.suite all --parallel 4` |
| 只运行 A0 的局部模型对照和四盒执行 | `.venv/Scripts/python.exe -B -X utf8 -m twin.a0` |
| 只做完整先导，获得 gate 目录名 | `.venv/Scripts/python.exe -B -X utf8 -m twin.suite qualify` |
| 复核已有先导后启动新批次 | `.venv/Scripts/python.exe -B -X utf8 -m twin.suite batch <gate目录名> --parallel 4` |
| 重做单场，显示设备消息和状态 | `.venv/Scripts/python.exe -B -X utf8 -m twin.run S16 --mode events --device ArmN` |
| 只做本地规则排错，无真实模型成绩 | `.venv/Scripts/python.exe -B -X utf8 -m twin.run S16 --offline --mode summary` |

`--parallel` 限制连接并发和并行场景数。一次仿真仍只有一个 SimPy 时钟，同一时刻的不同设备可以并行等待推理，业务状态在主线程顺序提交。独立重做某场不会自动覆盖原批次。完整批次还包含 S06-low 和 S14-unequal，分别检验 0.30 m 低箱出库和后装先完工的卸料顺序。

## 离线检查与报告

以下入口不发送模型请求。运行目录名和批次目录名应来自终端已输出的本地名称。查询实时运行时，未结束的 HTTP 请求及尚未回收的动作可能尚无结果。

| 目标 | 命令 |
| --- | --- |
| 最近运行的计数 | `.venv/Scripts/python.exe -B -X utf8 -m twin.observe` |
| 查询某场及各阶段统计 | `.venv/Scripts/python.exe -B -X utf8 -m twin.observe <运行目录名>` |
| 追踪某台设备 | `.venv/Scripts/python.exe -B -X utf8 -m twin.observe <运行目录名> --device ArmN --events` |
| 追踪一个物料 | `.venv/Scripts/python.exe -B -X utf8 -m twin.observe <运行目录名> --item M01_01` |
| 从原始记录重验交付、消息与请求 | `.venv/Scripts/python.exe -B -X utf8 -m twin.suite check <运行目录名>` |
| 导出已通过的全量批次 | `.venv/Scripts/python.exe -B -X utf8 -m twin.export <批次目录名>` |
| 校对归档中的请求、回执、场景计数及版本，无需服务或原始数据库 | `.venv/Scripts/python.exe -B -X utf8 verify_export.py batch-218b1e7e3e` |
| 比较两轮中相同动作的首答和最终结果 | `.venv/Scripts/python.exe -B -X utf8 compare.py <首轮批次目录名> <通过的批次目录名>` |
| 导出先导试验 | `.venv/Scripts/python.exe -B -X utf8 -m twin.pilot_report <gate目录名>` |
| 离线回归测试，含负例 | `.venv/Scripts/python.exe -B -X utf8 -m unittest discover -s tests -v` |

## 调用与准确率

- `runs/calls.sqlite` 在每次 HTTP 尝试之前入账。原始请求按内容摘要去重压缩存储，区分服务返回、语义拒绝与传输重试。真实模型响应来自服务端，不把过往决策当作新调用。
- `events.jsonl` 按模拟时刻和事件序号记录绑定、受理、提案、执行、通知、确认和停止。`final.json` 记录最终物料归属。`memory.json` 保存各实例的任务与未结事项。
- `metrics.json` 分开统计网络尝试、模型决策点、首答通过、最终通过及各阶段的证据核验。首答取该决策第一次 HTTP 200 响应，格式错误也计失败。首次请求连通率单列。网络重试或纠错不增加逻辑决策的分母。
- `report.json` 给出逐项断言与订单结果。原 S06 的正确预期是三件留库、第四件由 L1 承载、无出库交付。只有停止原因和原物料归属都符合要求才算边界用例通过。禁止把 S06-low 的交付挪给原单。
- 主 Agent 按获准能力从受控角色表分配职责，程序核对身份及角色。模型逐项受理、基于本机观测和已核实前序选择、决定交接通知并做最终复核。程序负责实际计时、互锁与消息记账。单候选确认、多个合法候选的选择、等待与异常升级应分别看待。

## 双候选盲测

该试验独立于批次验收，每条输入调用一次真实模型，不改动正式技能库。以下四条命令各运行 12 对样例，每对含两种候选排列。将四个结果目录名按相同顺序交给最后一条命令，可离线提取对照表。

```powershell
.venv/Scripts/python.exe -B -X utf8 challenge.py
.venv/Scripts/python.exe -B -X utf8 challenge.py --exact
.venv/Scripts/python.exe -B -X utf8 challenge.py --holdout
.venv/Scripts/python.exe -B -X utf8 challenge.py --holdout --exact
.venv/Scripts/python.exe -B -X utf8 challenge_report.py <初始原文> <初始修订> <变化原文> <变化修订>
```

`--exact` 在试验副本附加 [S14 整数时间比较条款](tests/variants/S14-priority.md)。`--holdout` 改变时刻、部分工件组合和候选编号。模型看不到判定目标，评分由独立比较逻辑复算。正式 S14 工作流会另读[同版机床派工资料](skills/robot-arm/references/s14-priority.md)。

## 实现边界

S16 从生产声明、场景、设备参数和托盘原型推导任务依赖，参考工艺正文仅用于事后核对。其余场景用受限 AST 读取既有 DSL 的显式动作和顺序、并行及循环依赖，设备在给定职责与合法候选中决策。没有执行输入 Python 源码，也没有用参考回放记录替代当前模型调用。S03 的姿态采用标签、S06 采用离散净空包络，S17 核对切件身份及骨架事件。真实物理接触、运动规划、夹持力、连续异常及实体 PLC 不在这套验收范围。

类型 Skill 随实例绑定，工具层由 [skills.py](twin/skills.py) 与 [crew.py](twin/crew.py) 统一实现。模型通过 [LangGraph 图](twin/reasoning.py)接收正文和有限资料，A0 使用受控的章节请求。Skill 文件没有任意脚本执行权限。拒绝的选择只有在同一模型明确修正后才可继续，通过次数不能替代原始首答统计。
