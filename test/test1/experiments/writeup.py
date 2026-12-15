"""Human-readable tables are rendered from the same checked ledger as the offline report."""

from collections import Counter
from analysis_tables import DISPLAY, LABELS, TITLES, PRIMARY, GROUPS, UNITS, DIAG, VERDICTS
from common import FOCUS, IDS


def table(columns, rows):
    def row(fields):
        return "| " + " | ".join(str(value).replace("|", "\\|") for value in fields) + " |"

    return "\n".join((row(columns), row(["---"] * len(columns)), *(row(q) for q in rows)))


def ratio(a, b):
    return f"{a}/{b}" if b else "—"


def report(study, folder):
    inv = study["inventory"]
    summary = study["totals"]
    full = {(d["scene"], d["method"]): d for d in study["scenes"]}
    matrix = {(x["scene"], x["case"], x["method"]): x for x in study["primary"]}
    variants = study["forms"]
    paired = study["relations"]
    difference = [s for s in study["comparisons"] if not s["identical_decisions_and_world"]]
    trials = [r for r in study["primary"] if r["replays"] == 3]
    totals = Counter(v["verdict"] for v in study["primary"])
    m = summary["M"]
    m0 = summary["M0"]
    main = [x for x in study["primary"] if x["method"] in PRIMARY]
    count = lambda k: sum(x[k] for x in variants)
    additional = study["transfer"]
    assert len(matrix) == len(study["primary"])
    assert len(main) == 336 and len(study["primary"]) == 456
    assert len(study["comparisons"]) == 456
    assert all(q["checked"] == 4 for q in variants)
    assert sum(s["guard_calls"] for s in full.values()) == 97
    assert all(q["complete"] or q["stop"] for q in full.values())
    assert all(x["identical"] for x in trials)
    assert all(x["identical"] for x in study["renames"])
    assert len(study["renames"]) == 54
    assert all(len(set(full[s, meth]["ticks"] for meth in ("M", "M0"))) == 1 for s in IDS)
    assert all(mn["false_match"] == 0 for method, mn in summary.items() if method not in ("M-A2", "M0"))
    assert sum(x["bad_units"] for x in study["primary"] if x["method"] == "M") == 0
    focus_table = []
    for s in IDS:
        x = full[s, "M0"]
        y = full[s, "M"]
        focus_table.append(
            [
                s,
                LABELS[s],
                x["calls"],
                x["requests"],
                f'{x["ticks"]:,}',
                f'{y["ticks"]:,}',
                y["guard_calls"],
                f'{x["delivered"]}/{x["required"]} {UNITS[s]}',
                "交付合格" if y["complete"] else "预期停止",
            ]
        )
    primary_table = []
    for method in GROUPS:
        a = summary[method]
        primary_table.append(
            [
                DISPLAY.get(method, method),
                a["cases"],
                ratio(a["delivered"], a["positive"]),
                a["expected_stops"],
                ratio(a["static"], a["input_errors"]),
                ratio(a["early"], a["input_errors"]),
                ratio(a["direct"], a["input_errors"]),
                a["guarded"] if a["input_errors"] else "—",
                a["bad_units"] if a["input_errors"] else "—",
                ratio(a["repeatable"], a["triples"]),
            ]
        )
    mismatch_table = []
    for method in GROUPS:
        a = summary[method]
        if a["f1"]:
            mismatch_table.append(
                [
                    DISPLAY.get(method, method),
                    ratio(a["f1Triggered"], a["f1"]),
                    a["false_match"],
                    a["early_advance"],
                    a["filtered"],
                    ratio(a["f2Triggered"], a["f2"]),
                    a["stopped"] if a["f2"] else "—",
                    a["supervised"] if a["f2"] else "—",
                ]
            )
    stage_table = []
    for sid in FOCUS:
        n = matrix[sid, "O", "M0"]
        b = matrix[sid, "O", "B1"]
        c = matrix[sid, "O", "B2"]
        stage_table.append(
            [
                sid,
                fmt(n["ticks"]),
                fmt(b["ticks"]),
                fmt(c["ticks"]),
                fmt(matrix[sid, "O", "M"]["ticks"]),
                VERDICTS[n["verdict"]],
            ]
        )
    flow = []
    for s in FOCUS:
        flow.append([s, *[message(matrix[s, v, "M"]) for v in ("D1", "D2", "D3", "D4", "F1", "F2")]])
    matched = []
    for method in ("M0", "B1", "B2", "B1+", "B2+", "M-A1", "M-A3"):
        selection = [q for q in paired if q["reference"] == method and q["variant"].startswith("D")]
        tally = Counter(q["comparison"] for q in selection)
        matched.append(
            [
                DISPLAY.get(method, method),
                len(selection),
                *[tally[k] for k in ("均符合", "仅 M 符合", "仅对照符合", "均未符合", "不可比")],
            ]
        )
    sources = Counter(x["kind"] for x in variants)
    nrep = sum(x["attempts"] for x in main)
    live = sum(x["replays"] for x in main)
    body = f"""# 研究点一实验结果 · 设备行为契约与工艺 DSL

[交互式结果页](report.html) · [六页结果册](实验结果册.pdf) · [逐例结果](matrix.csv) · [逐次运行索引](runs.csv) · [原始证据](evidence.zip) · [实验代码与复跑](../../experiments/README.md)

**在 18 个冻结订单上，原工作台 M0 和增强方法 M 都完成了 17 个订单。S06 第四件受带载净空限制，保留承载后停止。** 每个方法各做 54 次原任务回放。三次重复的逐帧请求、反馈、资源和终态在各场景内一致。

**主要增益来自逐件放行检查。** 在 S05 删去机加工、S08 删去焊接时，M0、SMACH 和行为树各放出了 9 件未加工毛坯与 4 件未焊工件。M 在两处都拒绝了放行。移除这项检查后两类错交复现。为状态机和行为树补写等强检查也能做到零错交。现有证据支持“将任务义务落实到放行前检查能阻止这两类错误”，无法据此主张 DSL 的控制结构普遍优于状态机或行为树。

**还有 8 个程序缺陷没有被 M 直接指出。** 其中 7 个表现为前置条件等待超时，1 个表现为设备支承未能按期稳定。对这批场景，下一步最值得完善的是把等待点追溯到缺失或次序错误的前序动作。

## 1. 方法、版本和样本

[设计文档](../../研究点一实验设计.md) · [60 个候选输入](../../实验用例矩阵.json) · [复核协议](../../experiments/protocol.json) · [执行环境与源码摘要](environment.json)

- 固定 Git 基线为 `26c7ac4`，含开始实验时工作区已有的 AGV 路径回调。冻结源码、设备模板、GLB、任务书和依赖，使用 0.4 工艺与工作台的 validation 模式、Jolt 仿真和 1/60 秒步长。发布包的阻断项保留在清单中。结果仅涉及仿真证据。
- B1 使用 SMACH 3.0.3 的 StateMachine 与 Concurrence。B2 使用 py_trees 2.3.0 的记忆顺序和全成功汇合。双方共享独立于 DSL 控制树手写的任务配方与类型检查。B1+、B2+ 加入手写放行规则。M0 是原有工作台，M 是实验目录中的增强实现。所有方法共用仿真驱动与设备条件，独立评分器只读冻结要求、请求、物理回执和末态。
- 深度实验含 6 个父场景，每场 1 原任务、3 个合法变更、4 个程序缺陷、2 个反馈或停止注入。主设计 336 个方法与用例组合，等强手写检查另有 120 个。主设计中 {sum(x["attempts"]==0 for x in main)} 个直接静态拒绝，剩余 {nrep//3} 个组合共尝试 {nrep:,} 次，{nrep-live} 次在运行准备时被拒，{live:,} 次实际进入物理回放。扩展后共 {len(trials)} 个组合各完成三次物理回放，三次字节一致的有 {sum(r["identical"] for r in trials)} 个。重复不增加独立样本数。
- 18 场均参与过开发。60 例公开了变更内容，S01、S08 用于先导，其他四场也有运行探针，故将本次主表列作内部配对复验。另做 4 项冻结后追加的变更，单独报告。没有独立参与者盲测或编程用时研究。
- S01、S14 的初稿 D3 与 D4 重复。生成缺陷程序前已在 1.1 版矩阵分别恢复提前放行和提前卸料。首批发现两处适配问题，修订后对全部 456 个组合重跑。统计使用修订批次，原始失败保留。

## 2. E1 表达、复用与全量回放

{table(["场景","任务","调用点","M0 请求","M0 tick","M tick","M 放行检查","交付量","原任务核验"],focus_table)}

交付目标按任务书的件、瓶、盘或套计。S02 六盘共 150 件，S05 一盘九件，S16 八盘含 384 箱和 16 张隔板，S17 的十五个成品之外另验五件骨架移除。S06 前三件已入库，第四件由低位 L1 支承，未将入库记成出库完成。

- 两轮独立构建的随机种子为 41 和 73，{study["compiled"]}/18 与发布包逐字节相同。{inv["calls"]} 个静态调用点涉及 {inv["concepts"]} 个动作名、{inv["typed"]} 对设备类型与动作名、{inv["signatures"]} 个不同调用签名。{inv["reused"]}/{inv["signatures"]} 个签名至少出现在两场，比例为 {inv["reused"]/inv["signatures"]:.1%}。S16 占 322 个调用点，故汇总优先按场景等权。
- 以场景、实例和行为去重得到 {inv["units"]} 组。{inv["conditions"]["structured"]} 组使用结构化表达式，{inv["conditions"]["opaque"]} 组由原生提供者判定。只有 {len(inv["active"])} 类设备直接接收工艺调用。供料、储位、工件和载具还有被动参与方式。类型数、主动行为数、物理覆盖度分别计量。
- M 的跨步检查在 {sum(full[s,"M"]["guard_calls"]>0 for s in IDS)} 场共执行 {sum(full[s,"M"]["guard_calls"] for s in IDS)} 次。S04 沿用了空盘放行规则。其余没有触发新规则的场景，只能说明原订单未受破坏。需新增原生驱动或场景装配器的代价不能从已建场景倒推。

[逐场数据](scenes.csv) · [签名、条件与来源哈希](e1-inventory.json) · [基线观测](原任务基线.md)

## 3. E2 确定性与独立正确性

{table(["场景","M0 tick","B1 tick","B2 tick","M tick","共同验收结论"],stage_table)}

相同方法在相同输入上比较精确顺序、请求号、回执和资源轨迹。不同方法按业务偏序与物料义务评分。B1 与 B2 使用相同的技能映射和端口，控制器的拓扑由各自框架推进。两者计时相同不能证明其他任务上普遍等价。M0 和 M 在原任务上没有改变物理轨迹。表中的 tick 是仿真时间，未计作编程耗时或实体生产节拍。

| 复核项 | 结果 | 证据边界 |
| --- | --- | --- |
| 独立手写验收小例 | 13/13 | 包括同一 tick 先后、错件、错工具、重复、免加工与角度边界 |
| 短语义与协议例 | {sum(x["pass"] for x in study["micro"])}/{len(study["micro"])} | 19 个源程序级例及 20 个协议、关联和放行例。覆盖空筛选、零次与上界、未知分支、取消、停机和延时 |
| 外部框架开环 | {sum(x["ok"] for x in study["open_loop"])}/{len(study["open_loop"])} 组 | 两个框架各 5 条手写反馈序列，共 {sum(len(x["checks"]) for x in study["open_loop"])} 帧 |
| 验收负对照 | {sum(x["passed"] for x in study["challenges"])}/{len(study["challenges"])} | 逐项篡改测量账本的副本。S06 用可完成的三件订单做正例。该值衡量评分器对选定反例的识别 |
| 仅改工步 ID | {sum(x["identical"] for x in study["renames"])}/{len(study["renames"])} | 对齐工步别名后比对事件、资源、物理状态和时刻 |
| 原程序回归 | {sum(x["identical"] for x in study["regression"])}/{len(study["regression"])} | 变更后恢复原订单，四种主方法逐场复查 |

[移除重复帧问题前后的比较](revisions.csv) · [短例](micro.csv) · [逐项篡改与识别](ledger-controls.csv) · [恢复原任务](recovery.csv)

## 4. E3 发现、预防与消融

![同一批程序缺陷在六组方法中的直接识别构成与实际错误交付量](diagnostics.png)

[矢量图 SVG](diagnostics.svg) · [可筛选的逐例矩阵](report.html#matrix)

{table(["方法","组合","应交付通过","预期停止符合","静态拒绝","执行前拒绝","直接识别","主动拦截","错交件数","三轮一致"],primary_table)}

每种方法有 22 个应完成输入和 S06 的两个预期停止输入。所有静态比例和直接识别比例均使用该方法被分配的程序缺陷数作分母。M−A1 只测 D1、D2，M−A2 只测 F1，M−A3 只测 D4，三者都另跑相同的 24 个原任务与合法变更。表中的横线表示未安排。错误件数按错误输入计一次，不乘重放次数。

**怎样计分**　静态包括字段形状和领域绑定。执行前再计场景准备时可定位的事实缺失。直接识别指上述明确拒绝或具名放行约束指出缺失义务。设备在调用时拒绝、等待超时或终验超时单列。B1、B2 的静态诊断归于手写的参数检查，S03 的运行准备检查归于工作台的工艺事实分析。不能把整个工具链的分数归于某个框架的语法。

### 4.1 六场故障清单

{table(["场景","D1 参数","D2 接口","D3 次序","D4 工序","F1 身份","F2 停止"],flow)}

这是 M 的逐场结果。[完整逐例表](matrix.csv)包括所有主组、消融和等强组。程序缺陷的 24 个输入中，M 静态指出 {m["static"]} 个，S03 提前放置瓶体又在运行准备时被识别，另有 {m["guarded"]} 个得到具名的放行拒绝。其余 {24-m["direct"]} 个未得到直接诊断，不能把运行失败一律记为正确检出。每个父场景均有 4 个程序缺陷，所以该列按场景等权与按候选计数一致。

### 4.2 对照到底差在哪里

{table(["与 M 配对","同一缺陷输入","均直接识别","仅 M","仅对照","均未直接识别","未决"],matched)}

在双方均可直接识别的配对中，首次诊断均落在同一个阶段，没有观察到 M 再提前一层的证据。M 的增益来自额外覆盖了若干输入。细节见 [配对明细](pairwise.csv)。仅一方识别的项目保留在表中，未把它们计作“双方都能检出但 M 更早”。四组在 D1、D2 上均实现了可用的初步检查，额外差异主要来自 S03 的事实依赖和运行期放行。

- **A1 领域绑定**。D1、D2 的 12 个缺陷中，M 在构建阶段拒绝 12 个。去掉选定的领域约束后，4 个缺必填字段的输入仍被拒。其余 8 个中 6 个在调用时由公共设备 API 拒绝，S14 的无效夹具使装机等待超时，S01 的错误载荷签名则完成了原任务。最后一例由 R1 正常执行，但载荷写成了 R2 的签名。账本显示 18 次 R1 抓放携带 R2 的签名，物料结果与原任务相同。它违反绑定规格，未观察到物理错交。若去掉这个物理等效候选，M 的直接识别为 15/23，M0 为 12/23，B1、B2 各 11/23。这是敏感性分析，不替代原始总账。
- **A2 身份关联**。将成功反馈降为仅按活动设备槽位匹配后，{summary["M-A2"]["false_match"]}/6 发生错误关联。S14 的旧消息来自另一台机床，仍由设备键隔离。这批错配中实测提前下发为 {summary["M-A2"]["early_advance"]}，说明保留的公共执行检查也能限制影响。不能把错误关联等同为已发生的物理事故。
- **A3 跨工步放行**。移除具名放行规则后，S05 和 S08 都出现未加工件出线。S06 错格位原本也会被底层交接检查挡住。新规则在下发前指出目标不符并保留 M01，不能将这一例计为额外挽回的一次错误入库。

### 4.3 实际错误交付和拦截时刻

| 用例 | M0 的实际后果 | M 的实测放行证据 | 独立核对 |
| --- | --- | --- | --- |
| S05-D4 | 第 {fmt(matrix["S05","D4","M0"]["first_bad"])} tick 整盘离开，9 件未加工。第 {fmt(matrix["S05","D4","M0"]["ticks"])} tick 终验失败 | 第 {fmt(matrix["S05","D4","M"]["first_tick"])} tick 拒绝发盘 | 原槽九件仍在，未向 C3 下发出站命令 |
| S08-D4 | 四件分别在 1,529、3,059、4,589、6,119 tick 交付，均无焊接回执。第 {fmt(matrix["S08","D4","M0"]["ticks"])} tick 失败 | 第 {fmt(matrix["S08","D4","M"]["first_tick"])} tick 拒绝 H1 卸料，第 {fmt(matrix["S08","D4","M"]["ticks"])} tick 结束 | M01 在 T1 上，持件和停止可核对，无卸料请求和交付 |
| S06-D4 | 向错误格位发出请求，设备拒绝交接，仍保留资源待处置 | 第 {fmt(matrix["S06","D4","M"]["first_tick"])} tick 拒绝 L1 放料 | M01 仍由 L1 支承，库存没有错记 |

[关键用例证据](case-evidence.json)保留放行请求、实际交付 tick、错交物料、末态持件和未释资源。三个具名拦截中，有两例在去掉规则时确实发生错交，每种无放行检查的方法各有 13 件。对这两个有实测反事实的输入，M 阻止了 2/2，B1+、B2+ 也均阻止了 2/2。S08 首件错误交付与原系统最终失败间隔 6,392 tick，约 106.5 秒仿真时间。这是事后诊断窗口，不能换算为产线节拍节省。

### 4.4 运行故障

{table(["方法","F1 触发","错误关联","实测提前下发","正常或预期结果","F2 触发","确认停止","保留待人工"],mismatch_table)}

- S01 的 F1 直接替换唯一正确完成帧。严格处理后没有进入下一工步，最终等候超时。S03 的 F1 保留请求号却改了工件身份。M0 接受了该错误完成信息，M 拒绝并保留交接状态。其余四例注入旧回执后仍能得到原预期结果，其中含 S06 的原净空停止。
- F2 在 S01、S14 的并行活动中注入一次支路失败，在 S03、S05、S06、S08 的实测持件、交接或分度阶段发出取消。S01、S08、S14 有停止确认。S03、S05、S06 在 1,800 tick 等待窗口内未满足全部停止确认，保留支承并请求人工处置。这 3 例没有自动恢复，也没有取得全部资源可释放的证据。

## 5. E4 变更与工程成本

6 个改名、6 个订单子集、4 个设备参数调整、1 个新增等待和 1 个改分度工艺，共 18 项。四种主方法对同一变更的原始结果合计 {sum(x["ok"] for x in variants)}/{sum(x["checked"] for x in variants)} 符合预期。全部变更都沿用了既有驱动和装配器。

- 六个订单子集合计改变 {count("order_rows")} 个订单记录或数量字段，对应任务书减少 {count("removed_goal_items")} 个目标物料。对照组和 M 均获得同一份更新后的任务数据。
- 四个纯设备参数变化各改一个参数，双方均可保留编排。S05 增加 200 ms 等待，四组从末次回位反馈到发盘请求均实测 14 tick，满足至少 12 tick 的要求。S08 增加 30° 中间位并修改加工角，还要同步调整 T1 的工位配置。全部变更按预定计数单位合计 {count("control")} 个控制项、{count("parameters")} 个动作参数项和 {count("configuration")} 个设备配置项。
- [变更明细](changes.csv)区分源码调用点与手写配方展开数。两组外部框架复用同一组配方构造器，不能将每个生成状态当成一次人工修改。这里没有显示出可归因于 DSL 的维护量优势。没有真实参与者计时、真实跨型号标定或长期维护实验。

## 6. 补充实验与解释边界

{extensions(study)}

## 7. 复核、修正与局限

首批与修订批次各覆盖 456 个组合。逐对检查请求、反馈、资源摘要、物理末态和推进步数，{len(study["comparisons"])-len(difference)} 个组合的投影保持一致。有差异的 {len(difference)} 个组合见[批次比较](revisions.csv)。

1. 首批 S06-D4 的 B1、B2 在设备拒绝后收到相同 tick，端口错误地要求立即出现下一帧，仿真停在第 1,303 tick。修订端口对重复帧保持幂等，最终实测物理停止，未虚报资源释放。
2. 首批 S14-F2 在两台车床刚进入运行态时就触发，主轴实际重叠为 0。修订后要求两台带件主轴存在实测的非零转速重叠，再注入支路失败。六种有 F2 的实施方式都按此复测。
3. 运行期间工作区另有两处 S16 源码变动，主批次始终用冻结版本。单独替换这两个模块复跑三次，均为 43,893 tick。原任务的请求摘要、物理账本和八盘到达时的观测保持一致。没有验证后加的其他供料模式。

评分器和控制器没有共享通过判定，但仍共同依赖同一个仿真世界。托盘成员、焊接与交接等证据部分来自同一套设备实现。不能排除驱动共因错误，单次输入也不能覆盖其余允许的执行路径。所有统计都按具体场景或用例计数，没有把帧、工件和重放轮次当作独立样本。

复核时先用 [checksums.sha256](checksums.sha256) 校验文件。按 [runs.csv](runs.csv) 的批次、用例、方法和轮次找到 [evidence.zip](evidence.zip) 内的 gzip 记录。JSON 中的 `events` 同时保留物理回执与注入器送给控制器的替代帧。`world`、`points` 和 `control` 分别记录末态、边界观测与检查信息。[机器可读汇总](summary.json)保留逐件核对、原因、原始记录摘要和补充试验。
"""
    (folder / "README.md").write_text(body, encoding="utf8", newline="\n")


def fmt(v):
    return f"{v:,}" if isinstance(v, (int, float)) else "—"


def message(row):
    if row["case"].startswith("F"):
        return VERDICTS[row["verdict"]]
    return DIAG[row["diagnosis"]]


def extensions(data):
    extra = data["extra"]
    b3 = [x for x in extra if x["method"] == "B3-core"]
    paired = [x for x in extra if x["scope"] == "single" and x["case"] == "O"]
    st = [x for x in extra if x["method"] == "ST"]
    rows = data["transfer"]
    items = []
    for s in ("S03", "S05", "S06", "S14"):
        trial = {q["method"]: q for q in rows if q["scene"] == s}
        if not trial:
            continue
        items.append(
            [
                s,
                trial["M"]["edit"],
                *[fmt(trial[k]["ticks"]) for k in ("M0", "M", "B1", "B2")],
                ratio(sum(q["complete"] for q in trial.values()), len(trial)),
            ]
        )
    group = table(
        ["子任务", "方法", "扫描或回放 tick", "独立结果"],
        [
            [
                x["label"].replace("single", "S08 单件"),
                x["method"],
                fmt(x["ticks"]),
                VERDICTS[x["verdict"]],
            ]
            for x in paired
        ],
    )
    return f"""### 相近框架与软件 ST

- SkiROS2 的离线技能核心覆盖 S03、S08 共 {len(b3)} 个组合。原任务与合法变化 {sum(x["verdict"]=="delivered" for x in b3)}/8 交付合格。4 个参数或接口错误由适配器拒绝。未给技能组合补写全局放行条件时，S08 漏焊仍出现 4 件错误交付。没有启动 ROS 通信、自动规划和远程世界模型。
- ST 用 Open-Industry 的原始解释器和两份独立手写程序。S01 单盘完成 12 件交付，正常回放 14,750 tick。S08 单件任务的跳焊版本发生一次错误交付。合计 {len(st)} 个 ST 输入，含替换反馈、支路失败和取消试验。单盘和单件数据不得直接同整场用时比较。

{group}

[30 个补充组合](extensions.csv) · [源码版本、映射和边界](../../experiments/extensions/README.md)

### 冻结后追加的四个输入

控制器冻结后先登记输入和哈希，再以相同的运行器执行。{sum(q["complete"] for q in rows)}/{len(rows)} 个方法与输入组合完成任务，三次记录完全相同的有 {sum(q["consistent"] for q in rows)} 个。这里只检验同一布局上的少量新参数，不属于独立人员封存的盲测。

{table(["场景","输入","M0 tick","M tick","B1 tick","B2 tick","完成"],items)}

[补充参数试验明细](transfer.csv)"""
