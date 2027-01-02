# 工作台助手与真实场景验收

[020 联网检索与答复复核](development-plans/020-2027-01-02-assistant-web-search.md) · [真实检索回执](development-plans/evidence/020/search-receipts.json)

[019 普通发送与自主决策](development-plans/019-2026-12-30-autonomous-order-dialogue-and-recovery.md) · [五组对话输入](development-plans/fixtures/019/cases.json) · [交互验收报告](development-plans/evidence/019/index.html) · [修正版逐场明细](development-plans/evidence/019/autonomy-019-final-20270102/index.html)

[018 设计与验收表](development-plans/018-2026-12-30-conversational-agent-and-tool-orchestration.md) · [验收输入](development-plans/fixtures/018/cases.json) · [本批报告](development-plans/evidence/018/agent018-llm-20261230/index.html)

## 020 联网搜索

打开「订单与 Agent」，单击输入框下方的地球图标，再用普通「发送」提问。可以试试“你认不认识钱学 森”。不必先加载三维场景，也不需要开启深度思考。地球按钮右侧的小箭头可切换模式。

| 模式 | 行为 |
| --- | --- |
| 关闭联网 | 默认选项。提问中写“请联网”也不会越过开关。 |
| 本轮按需检索 | 单击地球按钮即可开启。优先核实公开人物、机构、专业术语、设备型号和近期信息。普通问候可直接回答。 |
| 本轮必须检索 | 对可公开检索的问题先查再答。关键词不明确、包含受限内容或没有可用来源时，工作台会说明原因。 |
| 本会话按需检索 | 连续追问时保持开启。再次点击地球、切换会话、新建会话或刷新页面后关闭。 |

单轮选项在发送后复位。看**该条回复**上方的状态确认是否搜过。展开「工具与依据 → 检索公开资料」可查关键词和耗时，出现「检索复核」说明模型首轮漏搜，工作台在答复前补查了资料。正文中的编号对应下方来源链接。切换模式不会改变已发送消息的权限。

检索只取本条提问中的公开词。查询人物时如有重名，请同时写出公开的单位或研究方向。避免在提问中附带工程数据、订单、联系人隐私或密钥。若模型仅支持文本，或未配置搜索服务，联网控件会禁用。每轮至多一次基础搜索，免费额度不足或状态无法核实时会停止。

## 019 普通发送

修正版在 24 个现场分别验证五种对话方式，120 条交付链路和 1 条不可达阻断用例最终通过，首试通过 118 条。修正版正式验收调用模型 935 次。[两轮对比与累计调用量](development-plans/evidence/019/index.html)和[原始请求表](development-plans/evidence/019/all-requests.csv)分别记录正式验收、试跑与诊断。

载入现场后打开「订单与 Agent」，保持输入框上方的现场引用开启。直接输入生产需求并点击「发送」。模型决定意图和操作，工作台按当前实例、设备能力和几何约束核对。助手可以申请运行，每次实际启动都需要点击「确认运行」。同一订单的追问和修改应留在同一会话、同一现场版本中。

| 操作 | 普通输入示例 | 核对方式 |
| --- | --- | --- |
| 直接下单 | S03 输入“输送4瓶，双臂在交接区完成头尾换抓，再把倒置的瓶子交给出口线并逐一送出。” | 在回复中查看选定设备、工步表、生成程序与运行确认 |
| 只给生产目标 | W05 输入“1盘混料需按 A、B 分类交付，每类各六件。两类目的地由现场分配到不同出料口，空盘退出。” | 展开现场、计划工具，核对关键设备与两个实际出口 |
| 缺项追问 | S08 先发“需要焊接工件，完成后交还给供料工位。”，等助手追问后只发“4件。” | 补量前没有工艺作业，补量后沿用原交付条件 |
| 按影响改单 | S03 在原单末尾加“先给我工艺方案，暂不制作程序。”。拿到方案后发“订单备注改为‘白班质检’，工艺要求都不变。”，再发“总量改成2瓶，原先其他要求不变，按变更后的订单交付。” | 备注引用同一份计划，改量产生新作业并按 2 瓶交付 |
| 复核可撤回的仿真时限 | 在 S03 订单末尾附加“试运行首个动作临时时限为1毫秒，允许撤回临时时限。”，仅用于本地故障演示 | 首次确认后观察真实超时、故障定位和修订内容。确认修订版后从初始现场重跑 |

故障演示会主动引入过短的试运行时限。正常委托无需附加这句话。只有在故障与当前会话、现场、程序版本相符，已经停稳、资源已释放且零交付时，才允许对失败节点提出一次撤回临时时限的修订。硬性时限、设备互锁和验收条件保留。若现场部分交付或无法安全修订，应保留故障证据再处理。切换会话、关闭现场引用或换场后，旧运行不会触发当前会话的自动修订。

![普通工作台载入 S08 后输入生产目标](development-plans/evidence/019/autonomy-019-final-20270102/production/entry.png)

核对运行时请以任务书和交付回执为准。E-S01 的一次模型摘要将 A、B 各 18 件写成总共 18 件，任务书和实际交付均为 36 件。详见[修正版交互验收](development-plans/evidence/019/autonomy-019-final-20270102/index.html)中的 E-S01 记录。

## 018 工作台工具与快捷入口

018 的 24 个正向场景和 1 个原始净空阻断用例在同一验收构建中全部通过。正式批次调用模型 97 次。加上旧构建试跑、能力测试、交互检查和协作组，累计发出 429 次，包含 5 次主动取消。详见[逐笔明细](development-plans/evidence/018/agent018-llm-20261230/attempts.csv)。另做[真实联网联调](development-plans/evidence/018/tavily-20261230/result.json)，额外发出 2 次模型请求和 1 次基础搜索，未计入原场景批次。

在工作台打开「订单与 Agent」。输入框支持 Enter 发送、Shift+Enter 换行。普通问答可以不载入现场。「填入订单」填入当前场景的样例。发送自由文本时由模型选择工具，按钮用于明确限定作业范围。

| 想做的事 | 操作 |
| --- | --- |
| 问候、了解功能 | 直接输入问题。关闭场景标签后，本轮不提供现场查询或作业工具 |
| 读取现场 | 开启现场引用，问“读取本场景设备列表”，点结果行查看设备。工步、点位与中央图层联动 |
| 只看方案 | 填入原始订单后选「仅规划」。缺项在同一会话补充 |
| 只看代码 | 从已完成计划选「仅生成代码」。可打开源码、控制树、ST 或任务书 |
| 规划并仿真 | 选「规划并运行」，查看助手自行选择的工具。核对现场、订单和程序版本后点击「确认运行」 |
| 查看进度 | 播放区下方仅按本次运行的实际物理交付计数。运行时可以继续提问、读终端或查看故障 |
| 停止 | 「停止回复」中止模型输出，「取消工艺作业」针对当前作业。仿真由现场的停止按钮控制 |
| 本地使用 | 右上「工单」可回到原有工单面板，默认选择本地约束规划。将 `AC_ASSISTANT_V2=0` 设于服务端并重启，整个工作台回退到原入口 |

## 服务与费用

使用 `apps/.env` 中的 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`。本轮验证只使用 `qwen4-35b-a3b`。API 请求由 Node 服务端发出。密钥不进入浏览器或测试报告。将订单和必要的设备与工序摘要发给外部模型可能计费。授权前可关闭现场标签或使用本地工单。旧工单提供方和新助手分别计量。

已验证能力按服务地址和模型版本保存在 `.agentic/assistant/capabilities`。更换服务后要重新检查联合能力。能力检测脚本当前限定本轮用户选定的服务及模型，执行时会消耗真实请求。未验证的工具与思考选项保持关闭。不能使用工具时仍可在「工单」使用本地功能。支持思考的端点可以点“眼睛”切换供应商公开输出，关闭时清除，原文不写入历史、证据或重放流。

可选联网需要配置服务端 `TAVILY_API_KEY` 和独立的 Researcher 免费账户，关闭按量付费。更新 `apps/.env` 后刷新页面。若仍未识别密钥，重启 Next.js。可查 [Tavily 计费说明](https://help.tavily.com/articles/8298987937-billing-credits-usage-limits)。工具只读取搜索结果摘要，来源链接由用户主动打开。模型回答的费用独立计算。

`AC_ASSISTANT_TURN_LIMIT`、`AC_ASSISTANT_TOOL_LIMIT`、`AC_ASSISTANT_CASE_LIMIT`、`AC_ASSISTANT_SUITE_LIMIT` 的默认值分别为 24、64、64、2048。额度由服务端检查。失败、超时和已发出后取消的请求依然计数。`AC_ASSISTANT_SPECIALISTS=1` 才显示可选的「专业协作」，新助手的默认模式保持单助手。每个角色沿用同一模型与批次额度。

本版面向本机工作台。会话、日志和额度存放在 `.agentic/assistant/`，程序证据存放在 `.agentic/jobs/`。会话标识保存在当前浏览器的本地站点存储。不要把本地服务直接暴露到公网。

## 复验

以下均从 `apps/` 执行，使用 Node.js 22、Python、项目依赖、已发布场景和本地 GLB。先按 [启动说明](../README.md) 准备目录。重新验收应使用新的批次名。以下命令中能力检查、浏览器助手用例和协作实验会发送测试消息并产生模型费用，离线核查和汇总不请求模型。

**第一步**　首个 PowerShell 窗口启动独立验收服务。`NEXT_PUBLIC_AC_VALIDATION` 只在验收构建、自动化浏览器和专用查询参数同时匹配时启用固定步长批处理。它保留每次物理步、控制器和互锁，只改变步进与渲染调度。

```powershell
$env:AC_ASSISTANT_SUITE = "my-new-acceptance"
$env:AC_VALIDATION_BUILD = "1"
$env:NEXT_PUBLIC_AC_VALIDATION = "1"
$env:AC_ASSISTANT_SPECIALISTS = "1"
node --env-file=.env node_modules/vite-node/vite-node.mjs --config vitest.config.ts scripts/probe-assistant.ts
node node_modules/next/dist/bin/next build
node node_modules/next/dist/bin/next start -H 127.0.0.1 -p 3028
```

**第二步**　在第二个窗口使用相同批次和独立构建。默认运行清单全部用例。测试驱动只输入需求和点击用户确认，真实工具调用由助手发起。

```powershell
$env:AC_ASSISTANT_SUITE = "my-new-acceptance"
$env:AC_VALIDATION_BUILD = "1"
$env:AC_MANAGED_TEST_SERVER = "1"
$env:AC_BATCH_CLOCK = "1"
node node_modules/@playwright/test/cli.js test e2e/assistant-chat.spec.ts e2e/assistant-runtime.spec.ts e2e/assistant-full-chain.spec.ts --workers=1 --reporter=list
python -B -m algorithms.verification.assistant
```

**第三步**　可选协作组使用相同模型和输入。限定 `AC_CASES` 也可用于修复后的指定场景复验。脚本保留历史试次，核验取同一构建下最后一次结果。

```powershell
$env:AC_COMPARE_SPECIALISTS = "1"
$env:AC_CASES = "S08,W01,S06-N"
node node_modules/@playwright/test/cli.js test e2e/assistant-full-chain.spec.ts --workers=1 --reporter=list
python -B -m algorithms.verification.assistant
Remove-Item Env:AC_COMPARE_SPECIALISTS
Remove-Item Env:AC_CASES
```

**第四步**　核对浏览器导出的工作记录，使用新运行编号独立回放同版程序，然后输出报告。汇总脚本遇到缺项返回失败。只有在排查进度时才临时使用 `AC_ALLOW_PARTIAL=1`，归档仍要求全部通过。

```powershell
node node_modules/vite-node/vite-node.mjs --config vitest.config.ts scripts/report-assistant-suite.ts
python -B -m algorithms.verification.assistant_archive
python -B scripts/check-assistant-evidence.py "docs/development-plans/evidence/018/$env:AC_ASSISTANT_SUITE/evidence.zip"
```

最后一条命令仅使用 Python 标准库，可在未配置模型凭据、没有本地作业缓存的机器上检查压缩包。它核对文件摘要、请求归属、程序与点表版本、浏览器和独立回放的运行身份、终端交付及原始阻断条件。检查归档不会执行其中的程序，也不产生模型请求。

报告位于 `docs/development-plans/evidence/018/<批次>/`。按 `caseId` 定位订单，按 `trialId` 区分复测，按 `attemptId` 统计实际发送次数，按 `runId` 区分 browser 和 independent 的物理回执。`S06-N` 必须先于编译被阻断，`S06-P` 按原场景、不同货位的独立任务书完成四件交付。
