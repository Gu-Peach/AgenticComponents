# 从提纲到整章与全文审稿

需要写审一个独立小节时使用 [thesis-writing](../thesis-writing/README.md)。要按目录调度多节或整章时使用 `thesis-book`。两者共享三份技能、版本检查与写回前核验。均在仓库根目录运行，Cospan 需显式传入 `restricted: true` 或 `--restricted`。

## 先检查拆分

主会话按作者指定的范围，在协议允许的文件中定位带编号的 Markdown 提纲。可用作者提供的文件或项目内的独立提纲。避免直接传入包含无关私人内容的笔记。提纲只提取标题参与拆分，原文件内容的 SHA-256 用于校验。建议使用稳定的提纲副本，避免起草中途的笔记修改使写回核验失效。

给 `cospan_flow` 传入仓库绝对路径 `cwd`、`flow: "thesis-book"`、`restricted: true`。将下方 JSON 序列化为 `prompt` 字符串。用 `cospan_wait` 获取返回的任务编号对应的结果。以下[示例提纲](example.md)只演示拆分。

```json
{"mode":"preview","outline":".cospan/flows/thesis-book/example.md","chapters":["3"]}
```

也可在 PowerShell 中用 UTF-8 标准输入传递参数。

```powershell
$OutputEncoding = [Text.UTF8Encoding]::new($false)
@{ mode = 'preview'; outline = '.cospan/flows/thesis-book/example.md'; chapters = @('3') } |
    ConvertTo-Json -Compress | cospan flow thesis-book --restricted --stdin --wait
```

默认 `preview` 仅在 `thesis-runs/<flowId>/` 写入请求和提纲索引，不调用模型。示例第三章拆成八个写作单元。3.2 连同下属小节整体写审，3.3 和 3.4 按直属编号子节拆分。方法模块或实验组须在提纲中列明。支持的编号与登记表格式见[规则](registry.md)。

## 正式运行

使用真实提纲和获准写审的材料。正式任务必须明确指定 `mode` 为 `write`，并给出 `task`。例如以下参数仅调度第三章。

```json
{"mode":"write","outline":"论文提纲.md","chapters":["3"],"task":"第三章按既定标题写审。依据 test/test2 v10 和 v3 归档，区分方法设计、求解结果与参考程序验收。"}
```

1. 只读 Codex 按目标和实验归档拟定单元计划，Antigravity 独立审查。只有通过计划才能起草。
2. 按提纲顺序逐节调用单元写审。每版需交付 `registry.json`，并继承已完成单元的术语和编号。单元内复审优先续用原审稿会话。
3. 每章完成后，按原始编号、文字、井号层级和顺序核对标题。章内图、表、公式引用必须在本章找到定义。独立新会话逐节阅读全文与证据。只要范围同时含第二、三、四章，就另开会话核查这三章的方法和证据交接。
4. 显式指定 `chapters` 时仅审所选范围。省略该字段才执行提纲内全部编号章节的终审，要求登记表的引用能找到定义。摘要、附录等未列入提纲的内容不计入通过范围。
5. 上层退修要求列出目标单元编号。只重写指定单元，旧版保留。所有涵盖它的审批都要重新取得。例如终审要求修改 3.2，依次重审该单元、第三章、涉及的跨章范围及终审。单元内最多自动修订三轮。计划、各章和上层审查各有四次检查机会，登记冲突和因其他阶段修订而重新核查也占用次数。超限或缺证时停止。

完整任务涉及多次真实模型调用，受 Cospan 单次任务时限和模型额度约束。优先小范围验证。单元内 `refine` 因有效审稿阻塞或用尽轮次可按[续跑说明](../thesis-writing/README.md)处理。计划、整章、终审已完成并返回阻塞时，Cospan 0.2.6 不支持用 `continue` 重开该普通步骤。先保存现有意见，补齐材料后新建任务。

## 退修问题如何交接

每轮整章、跨章和终审退修都会按原报告与顺序分配稳定编号，例如 `chapter-3-v0-R1`。若所有意见都针对同一单元，`targets` 只填这一单元。若涉及多个单元，按 `requiredChanges` 顺序逐一填写目标，允许重复。跨节问题拆成各单元可单独复验的动作。

作者在每个修订版本的 `responses.json` 中逐项回复。修改过的稿件必须有正文、依据、登记表或图源等内容变化。只改变更日志或答复不能证明已修改。对原意见有异议时可保留原稿，使用 `rebuttal` 并提供具体证据。

```json
{"responses":[{"id":"chapter-3-v0-R1","action":"changed","explanation":"补入每一槽位均与托盘支承域相交的前提","evidence":"式（3-12）后第一段，见 evidence.md 的 E3"}]}
```

复审索引中的 `history` 链接旧记录，`issues` 给出待处理编号、原始意见、作者答复与证据。新审稿会话必须逐条复核，并将判定写入 `resolutions`。每项填写原编号、状态与依据。修改解决用 `resolved`，有证据的反驳经独立核实后用 `rebuttalAccepted`。未解决用 `unresolved` 并在必要修改项中引用原编号。漏项、重复编号、未决事项和未经裁决的反驳均不得通过。写回前再次核对历史指纹与裁决。

## 交付与写回

`outline.json` 列出目标和标题。各阶段的 `*-vN.json` 为送审索引，内含有序分节路径及登记表。对应 `*-review-vN.json` 保存独立审稿记录，`*-issues-vN.json` 保存确定性检查失败项。每个 `unit-编号-尝试序号/` 保留单独的作者与审稿历史。

**只以顶层通过记录为准。** 获得作者写回授权后，在仓库根目录运行 `node .cospan/flows/thesis-writing/verify.mjs thesis-runs/<flowId>`。命令会重查提纲、计划、各级审批、受审内容和图表来源，成功后按顺序打印稿件路径。执行失败时停止。流程不会自动覆盖 Obsidian。
