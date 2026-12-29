# 硕士论文章节写作与独立审稿

从仓库根目录启动。Codex 依据指定提纲和本地归档撰写、制图与修订，Antigravity 只读审稿。Cospan 负责把每轮意见送回原作者会话。作者沿用本机 Codex 模型。单元、计划、整章和全文审稿均按[项目配置](../../config.json)使用 `gemini-4-neon-xhigh`。项目没有绑定个人笔记库、账号或可执行文件路径。

## 选用入口

| 需要完成的工作 | 入口 |
| --- | --- |
| 仅撰写、改稿、整理证据或按已获授权的范围写回 Obsidian | [`$thesis-collab`](../../../.agents/skills/thesis-collab/SKILL.md) |
| 画方法图、标注真实场景或复算实验图表 | [`$thesis-figures`](../../../.agents/skills/thesis-figures/SKILL.md) |
| 只读审查已有稿件 | [`$thesis-review`](../../../.agents/skills/thesis-review/SKILL.md) |
| 作者起草、真实独立审稿、修订和复审 | [`thesis-writing`](flow.mjs) |
| 自动拆分提纲、审核计划、分节写审、整章及全文终审 | [`thesis-book`](../thesis-book/README.md) |

单独加载技能不会启动其他模型。完整流程会调用两个本地 CLI 对应的模型服务。只在用户要求跨智能体写审时启动，任务中仅包含获准送审的范围与材料。先提供目标小节、写作要求和材料版本。需要衔接已有论文时，再指定学位论文笔记与父子标题，或提供目标节和相邻段的摘录。使用本机存档前检查文件是否存在，部分实验记录未纳入 Git。

## 在 Codex 中启动

可直接在项目会话中提出如下请求。

```text
$thesis-collab 用 thesis-writing 完整写审第三章 3.4 的原始布局对比段。
依据 test/test2 的 v10 工步与 v3 求解记录，解释 S06 的求解和诊断证据。
附一张对比图，说明样本和权重。保留每轮记录，暂不写回笔记。
```

主会话调用 Cospan 插件时，给 `cospan_flow` 传入仓库绝对路径 `cwd`、`flow: "thesis-writing"`、`restricted: true` 和实际写作要求 `prompt`。用返回的 `job_id` 作为 `cospan_wait` 的 `id`，传入同一个 `cwd`。等待超时且状态仍为 running 时继续等待同一任务。请勿重复派发。若技能尚未显示，可直接读取上表链接的 SKILL.md。

## 在 PowerShell 中启动

有 Cospan 命令的终端可先做无模型自检。若终端未加载 npm 全局路径，优先用上面的插件入口。也可用 `node "<Cospan 包目录>/bin/cospan.mjs"` 替换命令中的 `cospan`。

```powershell
cospan doctor --check
cospan flow thesis-writing --restricted --prompt "自检" --wait
```

`自检` 只检查工作区、三份技能入口、角色和流程权限。正式任务将写作要求作为提示词传入。

```powershell
cospan flow thesis-writing --restricted --prompt "试写第三章 3.4 的方法对比段，基于 test/test2 的 stage2-geometry-v3。复算求解代价三线表与首次联合通过率配对点图，并明确两项指标的分母。" --wait
```

本流程按 Cospan 0.2.6 适配。该版本通过整次运行传递受限权限，审稿人另设 `readonly: true`。入口通过包内的 `runtime.mjs` 检查当前运行权限。若缺少显式受限参数或升级后接口不兼容，启动会停止。升级后先运行自检。流程未改动其他 Cospan 任务的权限设置。

## 阅读结果与继续修订

每次正式任务生成独立的 `thesis-runs/<flowId>/`，该目录自带 Git 忽略规则。初稿用 `v0/`，最多自动修订三次。各版包含正文 `draft.md`、逐项依据 `evidence.md`、范围或修改说明 `changes.md`，有图时附 `figures/`。正文用 `![图题](figures/stage2/first-pass.svg)` 形式和同名 PNG 或 JPEG 预览，路径使用正斜杠。绘图程序的 `--out` 应为本版未创建的子目录。实验图保留 SVG、PDF、PNG 和 `thesis-figures/1` 生成清单。旧图请用[新版脚本](../../../.agents/skills/thesis-figures/SKILL.md)重新导出。

- 每次送审前的 `author-vN.json` 记录作者任务、版次、图像类型和版本目录全部文件的 SHA-256。预览由 Python Pillow 实际解码。实验图另外核对生成时的输入、脚本、样式和成图哈希。结合材料决定图像分类、统计与标注是否正确仍属审稿职责。
- 每轮审稿完成后立即保存 `review-vN.json`，再修订。它记录首次原文及哈希、任务身份和续接关系、逐图观察、缺证、必改项与校验失败原因。审稿人的输出契约直接写进提示，控制器在本地解析原文。首次与续接调用均关闭 Cospan 的自动格式修复，额外字段、矛盾裁决和非预期续接会阻断审批。旧版缺少原始响应的记录必须重新送审。详见[结构化结果](../../../.agents/skills/thesis-review/references/decision.md)。
- 非交互受限环境下，审稿人使用 `read_file` 查看正文、图片、源码和明细，文件摘要与预览解码交由控制器核对。若 Antigravity 退出码为零但未返回正文，查看该审稿任务日志中的权限拒绝信息。保留失败记录，排除原因后重新独立审查。不得放宽权限、补写原始响应或把空回复算作通过。
- 写回前重新核实原文、身份、裁决和对应文件。核验可发现记录冲突，但不能代替审稿人读图或证明其确实看到了图片。实验图的内嵌标记与已知旧版输出特征用于发现误分类，外部图和去除元数据后的截图仍须独立核实。
- 缺少关键材料或无权查阅时暂停。作者在任一轮报告缺证或未提交完整材料时，该版不会送审，需补齐材料后重新启动。审稿人要求修订时，作者按编号处理意见并提交下一版。达到上限仍有必要修改时保留 `revise` 和未决项。
- 执行失败先查任务日志。单元内 `refine` 审稿受阻或修订用尽时，可在确认新证据或作者决策后续跑。若作者未能交付、审稿报告与文件校验冲突、记录与检查点不一致或已修改流程源码，请另开任务。不得把调用失败、未阅图或超时当作通过。
- 主会话取得作者授权后，在仓库根目录运行 `node .cospan/flows/thesis-writing/verify.mjs thesis-runs/<flowId>`，传入实际顶层任务目录。只使用退出码为 0 时列出的已核验版本。该命令重查 `approved.json`、审稿意见、内容和图表来源。再按[局部写回步骤](../../../.agents/skills/thesis-collab/references/obsidian.md)复查原文差异、复制新图并更新链接。审稿完成不自动覆盖笔记。

```powershell
$flowId = Read-Host "输入要查看的 flow ID"
cospan flow trace $flowId --markdown
# 仅在已补证且决定增加修订轮次后执行
cospan flow continue $flowId --prompt "以已补充的本版回执复核争议项" --extra-rounds 1 --wait
```

## 本地验证

绘图依赖 Matplotlib 和可用中文字体。预览校验使用带 Pillow 的 Python，可通过环境变量 `THESIS_PYTHON` 指定解释器。流程测试使用安装包的真实 `refine` 和临时测试稿，作者与审稿人均为本地测试函数。下列包路径应含 `src/runtime/flow/index.mjs`，按所用 Node 安装位置调整。

```powershell
$package = "$(npm root -g)/cospan"
python -B -X utf8 -m unittest discover -s .agents/skills/thesis-figures/scripts
node --test .cospan/flows/thesis-writing/review.test.mjs .cospan/flows/thesis-writing/artifacts.test.mjs .cospan/flows/thesis-book/outline.test.mjs .cospan/flows/thesis-book/registry.test.mjs
node .cospan/flows/thesis-writing/flow.test.mjs $package
node .cospan/flows/thesis-book/flow.test.mjs $package
```

## 设计参考

三份技能及脚本为本仓库编写，使用本地证据和工作流约定。以下项目提供了设计参考，运行时无需额外安装这些技能。

- [Academic Paper Skills](https://github.com/DELONG-L/Academic-Paper-Skills) 的写作、图表和审稿分工，以及[中文工科论文写作](https://github.com/LiuZeyu1119/chinese-thesis-writing-skills/blob/main/skills/engineering-thesis-writing-zh/SKILL.md)的贡献论证与实验边界。
- [Scientific Figure Design](https://github.com/qhy991/Scientific-Figure-Design/blob/main/SKILL.md) 的可编辑图源、矢量稿和预览分工，以及 [Scientific Visualization](https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/scientific-visualization/SKILL.md) 的数据来源、缺测与视觉编码检查。
- [Peer Review](https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/peer-review/SKILL.md) 的主张核查和可复验意见，[Obsidian Markdown](https://github.com/obsidianmd/obsidian-skills/blob/main/plugins/obsidian/skills/obsidian-markdown/SKILL.md) 的笔记语法，以及 [Cospan](https://github.com/keli-wen/cospan) 的会话调度。
