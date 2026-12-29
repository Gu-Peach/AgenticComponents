# 工作台工艺规划与工艺代码生成

本包在 `apps` 内开发和部署。工作台提供模型、契约、DSL 编译器、调度器和 Jolt 仿真。服务端使用 Python 3.10 及以上版本进行静态装配、观测、规划、生成和证据核验。安装及启动见[工作台说明](../README.md)。所有命令均在 `apps` 运行。

## 运行链路

1. 浏览器把当前设计态发送到 `POST /api/scene-snapshots`。项目中的本地 GLB 按 SHA-256 逐个补齐，发布包按版本摘要重读。快照保存在 `.agentic/snapshots`。外部模型只由 Python 进程调用。GLB、脚本、仿真物理状态与密钥不发给模型。
2. `POST /api/jobs` 返回任务 ID。服务端从 `apps` 启动 `python -B -X utf8 -m algorithms.harness <任务目录>`，通过 `GET /api/jobs/{id}/events` 接收带序号的 SSE。重连支持 Last-Event-ID。相同请求标识与内容复用任务，内容冲突拒绝提交。取消、澄清、重新尝试和从计划生成均经受控接口处理。
3. [静态装配](scene/assembly.py) 读取契约、标定和 GLB。多模型现场合成派生 GLB，实例按型号和节点映射到世界坐标。[观测](scene/observe.py) 生成固定俯视图、斜视图、设备能力和可逆编号表。浏览器相机与主题不影响观测。未登记执行签名的几何模型可以测量，无法直接编程。
4. [工步编排](planning/routes/) 和 [求点](planning/points/) 先检查目标、接缝、工件身份及依赖，再绑定世界系位置。约束求解包括转台、货架净空、机械臂工作空间、共同停位和托盘槽位。图例中的示意边用于表达交接关系。实际运动和碰撞仍由引擎判断。
5. [Harness](harness/runner.py) 固定独立任务书后进入生成阶段。[提案角色](harness/agents.py) 只提交结构化数量、分组和设备分配。编号、依赖、数量和可行性校验通过后，[代码生成器](generation/) 根据发布的技能、参数、固定装配互锁和循环域生成 `ac-declarative/0.4` 源码。保留被拒提案和替代调度，编译器只解析受限语法，不执行任意 Python。
6. 返回 `ready` 仅表示编译与准入成功。浏览器或[批量回放工具](../scripts/replay-platform.ts) 重验源码、点表、任务书和包摘要，启动新的物理会话。[终端](../src/services/runtimeJournal.ts) 只统计该会话的物理观测，先在本地显示故障，再异步传回日志。停止未确认时需要处理现场。验证结果见 `acceptance.json` 及 [audit](verification/assess.py)。
7. [ST 结构](verification/st.py) 从同版控制树展开。S01、S08 已发布原工艺匹配全部来源摘要时使用平台随附的 OpenPLC 参考映射。其他版本生成结构查看稿，供核对迭代、节点和行为。工作台不向实体 PLC 下载或执行 ST。

配置及诊断入口见 [Next 任务服务](../src/server/jobs.ts)。程序版本可由 `GET /api/jobs/{id}/artifacts/{key}` 按受控键读取。保存设计时，生成工艺的引用连同程序集摘要、装配摘要及任务 ID 进入场景版本。应同时保留本机 `.agentic/jobs` 下的配套文件。

## 模型配置与成本

默认 `local` 运行本地调度工具，不访问外部服务。外部服务可使用服务端环境变量或 `apps/.env`。请勿提交密钥、写入 `NEXT_PUBLIC_*` 变量或附在截图、错误日志中。

| 选项 | 凭据 | 兼容接口 | 模型 |
| --- | --- | --- | --- |
| `dashscope` | `DASHSCOPE_API_KEY` | `DASHSCOPE_BASE_URL`，默认使用北京地域的兼容接口 | `DASHSCOPE_MODEL`，默认 `qwen3.8-flash` |
| `llm` | `LLM_API_KEY` | `LLM_BASE_URL` | `LLM_MODEL` |

`DASHSCOPE_MODEL` 可省略，默认使用 `qwen3.8-flash`，独立于 `LLM_MODEL`。使用[千问北京兼容接口](https://platform.qianwenai.com/docs/developer-guides/getting-started/regions)时，可以在服务端的 `apps/.env` 中配置以下变量，保留本机已有的 `DASHSCOPE_API_KEY`。

```dotenv
DASHSCOPE_BASE_URL=https://cn-beijing.maas.qianwenaiapi.com/compatible-mode/v1
# DASHSCOPE_MODEL=qwen3.8-flash
```

DashScope 的密钥与接口需属于同一地域，参考[阿里云百炼的兼容接口说明](https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope/)。模型需要能接收双图和文本。只填写完整的 HTTPS 服务根路径或兼容接口前缀。网页订单会将订单文本、候选工步、连接、标注双视图或求出的部分几何信息发送给所选服务，请先确认数据可外发。

017 基线每个外部服务最多 40 次请求。网页与命令行共享 `.agentic/usage/<provider>` 的计数，请求前原子占用一个名额，失败、中断也计入。计数按服务保留，改变运行标签不会重置预算。鉴权、网络和额度故障会中断该组，禁止用本地结果冒充模型输出。模型提案不合法时按规则显式拒绝、记录原稿和重排理由，报告中仍记作首稿未通过。

## 复核与批量运行

以下命令无需模型凭据。构建会生成 `public/workcells`。本地完整基准包含 18 个内置场景、一个自搭单元和五个改编工位。

```powershell
python -B -X utf8 -m pip install -r algorithms/requirements.txt
npm run build
python -B -X utf8 -m unittest discover -s algorithms/tests -v
python -B -X utf8 -m algorithms.benchmark --provider local --label local-check
$env:AC_CASE_DIR=".agentic/evaluation/local-check/local"
node node_modules/vite-node/vite-node.mjs --config vitest.config.ts scripts/replay-platform.ts
```

- `--cases casting-demo S01 S06` 缩小编排范围。已完成的目录被跳过，完整重算请使用新标签。`AC_CASES` 只限制回放，多个 ID 用英文逗号隔开。`AC_OUTPUT_DIR` 将回执与事件写入独立目录，保留原始运行结果。
- 独立部署时，在只有 `apps` 的新工作区安装依赖、构建后运行 `python -B -X utf8 -m algorithms.verification.standalone`。它启用一个临时回环端口，从网页接口提交 8 份订单，再按任务 ID 回读程序、执行并复核，退出时关闭自己启动的服务。
- 确认服务配置、样本外发范围和额度后，才可选择外部模型。基准的每个场景先请求一次工步提案，自搭缸体、S01、S08 和 W01–W05 在求点成功后另发一次控制分组请求。完整一组通常需要 32 次，网页手动提交另计。协议和结果可在每个案例的 `input.json`、`model-calls.json`、`proposal.json`、`schedule.json` 中核查。
- 每个模型组单独回放，输出 `acceptance.json` 和 `runtime.jsonl`。原始 S06 第四件因净空在进入生成前阻断，其他缺程序或执行失败的场景会令回放命令报错。生成工艺的执行结果与已有脚本的回放记录分列。
- 本轮离线报告及具体分组命令见[017 交付记录](../docs/development-plans/017-2026-12-28-web-scene-planning-and-agent-simulation.md)。报告使用选定批次的实测数据进行二次核查，生成报告本身不会发起模型调用。

### 保持程序不变的反馈试验

`scripts/verify-generated-feedback.ts` 使用已经生成的 S08 和 W02 程序。先将 `AC_CASE_DIR` 设为待核验的组目录，再运行下列命令。每种工况新建独立 Jolt 会话，不写生产服务或设备驱动。

```powershell
node node_modules/vite-node/vite-node.mjs --config vitest.config.ts scripts/verify-generated-feedback.ts
```

[十二项实测](../docs/development-plans/evidence/017/generated-feedback.json)分别覆盖正常、接单延迟六步、接单缺失、旧运行号、错误请求号以及停稳回执缺失。检查同一源码、点表和任务书的摘要，核对焊接是否被错误放行、是否交付以及能否重启。无停稳确认时保留该隔离会话等待处理，直至验证进程退出。

## 离线复核

在 `apps` 运行 `python -B -X utf8 -m algorithms.verification.evidence`，直接校验报告、模型组归档和场景包，不读取凭据或任务缓存。脚本检查 ZIP 完整性、请求与双图摘要、DSL 与编译树、点表、物理交付和终端序号。原始 S06 需要满足净空不足且无生成程序。

## 能力范围

平台支持已登记工艺族和有物理装配器的设备组合。订单文字用于表达工艺族中的数量、出口、类别、指定库位、分度角或派工等约束。更复杂的工艺要补全装配与技能规则，不能通过填写一个型号名称取得仿真能力。每种规则的适用范围、物理回执和失败样例均应单独验证。


## 全场景双模型复测

[2026-12-29 对比报告](../docs/model-evaluations/2026-12-29/index.html)与[逐场复核说明](../docs/model-evaluations/2026-12-29/README.md)独立于 017 的控制分组基线。规划题隐藏前置边。直接编程题使用同一份已验证的点表、订单和行为契约。平台生成程序是独立对照组。

本次追加授权限于这一批 24 个场景，每个服务最多新增 80 次。登记目录为 `.agentic/usage/paired-direct-20261229`。实际使用 79 和 80 次，原网页预算不变。入口只在显式指定 `--live` 时调用外部模型。已完成记录不会重发。

使用下列命令核对分发的证据包，无需密钥或原始工作目录。

```powershell
python -B -X utf8 -m algorithms.comparison.verify
```

[评测实现](comparison/)中，`planning.py` 生成无序工步并评分，`inputs.py` 固定任务数据，`author.py` 解析并编译原生 DSL，`replay.py` 调用 Jolt 和独立验收，`assisted.py` 单独测量平台工具，`probes.py` 仅做不计分的诊断。保有完整本机记录时，可用 `python -B -X utf8 -m algorithms.comparison.publish` 离线重建报告。
