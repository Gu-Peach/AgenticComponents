"""Render the study from observed artifacts. Contains no device programs or goal changes."""

from __future__ import annotations
from pathlib import Path
from collections import Counter
import json
import statistics
import time

from ac3.core import ALG, LAB, WORK, write, read, require, sha
from ac3.datasets.export import publish_cases
from ac3.datasets.inputs import POSITIVES
from ac3.experiments.generate import lock
from ac3.robustness.score import collect
from .metrics import aggregates, table, jsonl, GROUPS
from .archive import pack, model_log, runtime_info, checksum, verify
from .programs import publish_programs


def ratio(a, b):
    return f"{a}/{b}（{100*a/b:.1f}%）" if b else "—"


def md_table(head, rows):
    return "\n".join(
        [
            "| " + " | ".join(head) + " |",
            "|" + "---|" * len(head),
            *["| " + " | ".join(str(c) for c in row) + " |" for row in rows],
        ]
    )


def narrative(summary, rows, conditions, programs):
    primary = {r["method"]: r for r in summary["methods"] if r["series"] == "primary"}
    transfer = {r["method"]: r for r in summary["methods"] if r["series"] == "transfer"}
    extra = {r["method"]: r for r in summary["methods"] if r["series"] == "supplement"}
    repairs = {(r["method"], r["kind"]): r for r in summary["repairs"]}
    m = primary["M"]
    h = extra["H"]
    actual = summary["models"]
    det = summary["determinism"]
    c = summary["controls"]
    data = [r for r in rows if r["series"] == "primary" and r["method"] == "M" and r["case"] != "S06"]
    hard = [s for s in POSITIVES if not any(d["final_pass"] for d in data if d["case"] == s)]
    diff = next(
        r
        for r in summary["paired"]
        if r["group"] == "generation" and r["second"] == "B0" and r["metric"] == "final_pass"
    )
    high = next(
        r
        for r in summary["paired"]
        if r["group"] == "generation" and r["second"] == "B1" and r["metric"] == "passed"
    )
    grouped = Counter((r["method"], r["final_pass"]) for r in rows if r["series"] == "primary")
    probes = [r for r in conditions if r["condition"].startswith("offset")]
    focus = [r for r in data if r["case"] == "S01"]
    select = {r["final"] for r in focus if r["final_pass"]}
    ids = {r["program"]: r["origin"] for r in conditions if r["case"] == "S01"}
    s01 = sorted(
        [r for r in conditions if r["case"] == "S01" and r["condition"] == "nominal"],
        key=lambda r: r["origin"],
    )
    counts = Counter((r["case"], r["condition"]) for r in conditions if not r["triggered"])
    misses = Counter(r["case"] for r in data if r["final_pass"] and not r["robust"])
    r3 = repairs["R3", "natural"]
    rc = repairs["R3", "controlled"]
    first = sum(d["compiled"] for d in data)
    first_compiled = Counter(r["stage"] for r in data)
    compared = sorted(r["case"] for r in summary["scenes"] if r["final"] > r["first"])
    gate_count = sum(
        1
        for r in rows
        if r["series"] == "transfer" and r["method"] == "M" and r["initial_status"] == "blocked"
    )
    lines = [
        "# 研究点三 · 工艺程序生成、修复与固定程序回放",
        "[交互式结果](index.html) · [验收程序目录](programs/index.csv) · [全部证据](evidence.zip) · [复算说明](../../algorithm/README.md) · [研究设计](../../docs/研究点三方案评估与实验设计.md)",
        "**结论。** 在工步、主要技能和工艺点已经给定的条件下，确定性规则组完成全部 "
        + str(primary["B0"]["final"])
        + " 个正例。千问控制树组 M 的整单通过率由首稿 **"
        + ratio(m["first"], m["n"])
        + "** 提高到修复后 **"
        + ratio(m["final"], m["n"])
        + "**，覆盖 "
        + str(m["coverage"])
        + " 个可行配置。已知技能协议和编排约束的贡献很大。当前结果支持优先由工具落实固定约束，保留模型处理尚有选择空间的环节。",
        "**证据边界。** 本批次是工作台 validation 模式下的 Jolt 仿真。模型可见订单投影、工步、设备签名和规划点。参考程序仅用于对照与离线校准。开发时已阅读这些场景，不能将已见场景、改批量和故障注入表述为未见产线泛化、全轨迹碰撞证明或实机验证。",
        "## 1. 样本与程序版本",
        "首批为 18 个原始场景，S06 原始四件任务在 s4/t42 已知带载与门架干涉，登记为[上游阻断](programs/S06/blocker.json)。正例分母由其余 17 项与 S06-low 的 0.30 m 箱体配置组成。S06-low 单独改变几何，不能替代 S06 原任务的交付成绩。[数据清单](../../dataset/README.md)",
        f"实际模型为 qwen3.8-flash，温度 0.3，关闭 thinking。每单 3 次独立采样，最多 2 轮修复。B0 每单一次。累计预留模型请求 {actual['calls']}/{actual['limit']} 次，含先导和重试，其中本批归档 {actual['archived']} 次，超时 {actual['timeouts']} 次。服务端返回用量合计输入 {actual['input_tokens']:,}、输出 {actual['output_tokens']:,} token，未返回用量的超时请求无法计入 token。详见[调用账本](tables/requests.csv)。",
        f"对主实验和迁移实验中形成源码的 {det['records']} 份首稿，根据保存的模型响应或规则输入再次输出源码、独立复编译，{det['same']} 份源码与编译结论一致，其中 {det['compiled']} 份通过编译。复现拒绝不计成功。[确定性复核](tables/determinism.csv)",
        "## 2. 3.1 分步生成与完整链路",
        md_table(
            [
                "方法",
                "首稿形成源码",
                "编译通过",
                "装配通过",
                "首稿整单通过",
                "修复后整单通过",
                "全部登记必测通过",
            ],
            [
                [
                    k,
                    v["n"] - v["failed_output"],
                    v["compiled"],
                    v["assembled"],
                    ratio(v["first"], v["n"]),
                    ratio(v["final"], v["n"]),
                    ratio(v["robust"], v["n"]),
                ]
                for k, v in primary.items()
            ],
        ),
        "B0 使用本地工艺协议与规则。B1 直接生成 DSL 控制体。B2 复用 B1 首稿后接编译反馈。B3 按契约直接生成整棵带参数的控制树并接整树反馈。M 接收按场景能力细化的无序动作及绑定表，模型决定循环、顺序与合流，工具输出源码。A1 移除实参绑定表，A2 移除显式控制树，两项消融仅测首稿。方法均由本地适配器提供生产任务头。完整链路的累计结果不等于单项机制的贡献。[生成明细](tables/generation.csv) · [成本](tables/methods.csv)",
        f"M 有 {m['failed_output']} 份未形成合法控制树，{m['n']-m['failed_output']-first} 份在编译层拒绝，{first-m['first']} 份通过编译但未满足整单要求。修复增加了 {m['final']-m['first']} 个通过尝试，涉及 {'、'.join(compared)}。未取得 M 组完整交付的配置为 {'、'.join(hard)}。",
        "直接生成组存在循环体结构错误、错误载荷重定向和位置参数问题。B3 还包括无法解析的输出与不受支持的调用。A1 中缺失合法槽位、参数表达式格式错误也记作失败。零通过仅适用于本次接口、模型、提示和预算。各组得分不能直接与论文原始任务对比。",
        f"按父场景等权，M 相对 B1 首稿差值为 {high['delta_pp']:+.2f} 个百分点。相对 B0，最终通过率差值为 {diff['delta_pp']:+.2f} 个百分点，按场景重采样 95% 区间为 [{diff['lo_pp']}, {diff['hi_pp']}]。以同一场景内的采样平均值配对，固定种子 1215，重采样 3,000 次。小样本以计数和配对差为主。[配对差异](tables/paired.csv)",
        md_table(
            ["配置", "编译", "首稿", "最终", "全部必测", "修复轮数合计"],
            [
                [v["case"], v["compiled"], v["first"], v["final"], v["robust"], v["rounds"]]
                for v in summary["scenes"]
            ],
        ),
        "每行分母为 3。全部必测列在仅登记名义工况的配置上只说明复验通过。单独有非名义必测工况的 M 提交中，"
        + ratio(m["stressed_ok"], m["stressed"])
        + " 完成全部必测。[逐场结果](tables/scenes.csv)",
        "## 3. 3.2 同稿诊断与修复",
        f"用研究点一的 24 份缺陷程序、24 份原任务或合法变体和 S01 六份先导程序做开发校准，{summary['calibration']['correct']}/{summary['calibration']['n']} 符合预期。正式受控样本由 B0 的实际生成程序去除节点别名后构造。6 个父场景各 4 种缺陷，包含 12 个编译拒绝、1 个准备拒绝、11 个运行失败。已知类型与开发样本有交集，不据此主张新缺陷泛化。[校准记录](tables/calibration.csv)",
        f"自然失败按输入与提交内容去重，含无法形成代码的输出，共 {summary['natural_inputs']} 份。每个可行配置从有源码的失败中选 1 份，优先 M，再按内容摘要固定顺序。每组修复器面对相同的 18 份失败稿。真实错误的根因可能不唯一，不用模型自评代替定位标签。",
        md_table(
            ["策略", "受控缺陷修复", "自然失败修复", "受控首轮修复数", "自然首轮修复数"],
            [
                [
                    k,
                    ratio(repairs[k, "controlled"]["passed"], 24),
                    ratio(repairs[k, "natural"]["passed"], 18),
                    repairs[k, "controlled"]["one_round"],
                    repairs[k, "natural"]["one_round"],
                ]
                for k in ("R0", "R1", "R2", "R3", "A3", "A4", "A5")
            ],
        ),
        "R0 无诊断重采样，R1 编译反馈重写，R2 整树模拟反馈，R3 状态追溯加局部修复。A3 只保留末端诊断，A4 保留追溯后整树重写，A5 移除跨步检查。R3 由确定性工具优先修正能定位的绑定或时序，未解决部分再请求模型。A3 同时失去依赖诊断的规则修改机会，因此不能将组间差值全部归因于提示文字。模型调用和回放开销另报。",
        f"R3 在受控样本通过 {rc['passed']}/24，在真实失败样本通过 {r3['passed']}/18。单一缺陷的收益不能直接外推到多处错误。回归只比较两次均可观测的属性；无法进入仿真的尝试保留失败且不计为无回归。[逐例修复](tables/repairs.csv) · [修复方法及成本](tables/repair-methods.csv)",
        "### 四份修复记录",
        "以下案例从完整结果中选取，便于核对修改位置与复验依据。样本不再重复计分。",
        "| 程序 | 初稿与诊断 | 修改与复验 |\n|---|---|---|\n"
        "| S02 模型初稿 | [取料等待超时](repair-examples/S02/initial/diagnosis.json) | [退臂移入逐件循环](repair-examples/S02/r1/change.diff) · [复验](repair-examples/S02/r1/assessment.json) |\n"
        "| S09 模型初稿 | [工具未归位](repair-examples/S09/initial/diagnosis.json) | [调整归还工具的顺序](repair-examples/S09/r1/change.diff) · [复验](repair-examples/S09/r1/assessment.json) |\n"
        "| S05 受控缺陷 | [漏掉机加工](repair-examples/S05/initial/process.py) | [补入加工](repair-examples/S05/r1/change.diff) · [复验](repair-examples/S05/r1/assessment.json) |\n"
        "| S08 自然失败 | [含多处参数错误的程序](repair-examples/S08/initial/process.py) | [两次修订记录](repair-examples/S08/repair.json) · [预算耗尽后仍有错误](repair-examples/S08/r2/diagnosis.json) |",
        "## 4. 3.3 固定提交跨工况",
        f"按任务和程序哈希去重，共 {summary['programs']} 个任务与程序组合、{summary['conditions']} 条工况记录。包括参考对照、主实验、迁移和补充组。每个工况重新启动仿真，仅允许预登记的外部变化。相同提交可由多次采样共享一条物理证据，不能当成独立重复。[工况明细](tables/conditions.csv)",
        md_table(
            ["预期", "登记", "实际触发", "按预期合规", "整单完成"],
            [
                [
                    v["expected"],
                    v["n"],
                    v["triggered"],
                    v["passed"] if v["passed"] is not None else "仅探测",
                    v["delivered"],
                ]
                for v in summary["probes"]
            ],
        ),
        "deliver 包含名义与正常参数变化。retain 要求保持持件并等待人工，stop 要求确认停稳和资源处置。reject_bad_feedback 还检查调度器是否误消费错误身份回执，并要求交付或已确认停止。probe 为工位目标敏感性，单列交付情况。未触发保留在分母，不能计通过。单件订单缺少触发第二次回执所需的动作。",
        "错误反馈是主要薄弱点。S03 错身份完成帧可能被接受，即便订单最终交付，仍判关联失败。S01 用旧完成帧替换当前反馈后，可能进入待人工状态，无法确认完全停稳。这些现象也出现在参考方法中，需结合公共调度器及设备驱动解释。",
        "原脚本和本轮规划使用不同的库存顺序、装载分配或料箱绑定。S11、S16、S17 的原始参考程序未满足当前名义验收，不改写它们来适配新任务。该差异只反映版本与输入兼容情况。",
        "### S01 的正负停位探测",
        "![S01 固定程序的三档停位目标与实测交付数](S01-offsets.svg)",
        md_table(
            ["首次登记来源", "程序摘要", "名义 tick", "−25 mm 交付", "+25 mm 交付"],
            [
                [
                    v["origin"],
                    v["program"][:10],
                    v["ticks"],
                    *[
                        next(
                            t["observed"]
                            for t in probes
                            if t["program"] == v["program"]
                            and t["case"] == "S01"
                            and t["condition"] == cond
                        )
                        for cond in ("offset-25mm", "offset+25mm")
                    ],
                ]
                for v in s01
            ],
        ),
        "三份 M 首稿在这三个离散目标均通过。参考程序和 B0 在 +25 mm 时未完成。这里改变场景中的目标位置，实际到位误差另以完成帧回读核验。结论不能推广为连续容差区间，也不能单凭这组记录将结果归因于某一个动作。",
        f"在 18 份有效回放上，保持终态和交付总数不变，分别改动一次主体、激活身份或移除一次完成回执，共 {c['invalid']} 个负对照。只看终态检出 {c['rejected']['terminal']}，再检查总数检出 {c['rejected']['count']}，逐请求物理核验检出 {c['rejected']['ledger']}。完整记录误拒 {c['false_reject']}/{c['valid']}。这些是档案副本测试，未计入真实运行失败。[验收器对照](tables/controls.csv)",
        "## 5. 迁移与补充实验",
        f"六场各两种批量变化，规则组交付 {transfer['B0']['final']}/12，M 首稿通过 {transfer['M']['first']}/36。六项移除必需技能的冲突由输入检查器在发出请求前阻断。按方法展开会重复记录同一冲突，不能算作模型自行发现。只重用原工位的局部几何，更新批次、身份、库存、配套任务书以及必要的分组配置。",
        f"补充组 B1e 加入两份独立虚构的语法示例，完整验收 {extra['B1e']['final']}/{extra['B1e']['n']}。H 由规则确定强制顺序和循环域，只让模型决定合法的并发优先级及可选撤臂或停带策略。{h['n']} 次尝试中，{summary['h_with_model']} 次使用模型，另 10 个配置无自由度直接使用规则。首次 {h['first']}/{h['n']}，格式错误后最多再问一次，最终 {h['final']}/{h['n']}。其中 {summary['h_same_as_rule']} 个程序与 B0 源码相同。H 是观察初轮结果后的补充试验，不能将其成绩计入 M。",
        "## 6. 有限展开与实际时序复核",
        f"对名义复验通过的 {summary['temporal']['tested']} 份不同任务与程序组合，独立展开有限循环和可静态求值的分支。在顺序节点记录前驱，平行分支之间不强加顺序，汇合后要求每条分支均已完成。按静态节点和本次激活次序核对主体、参数、接单及完成时刻，另查同一设备实际请求是否重叠。{summary['temporal']['passed']} 份通过，共核对 {summary['temporal']['requests']:,} 次请求与 {summary['temporal']['edges']:,} 条依赖边。此项在定稿后执行，未用于筛选首稿或修复。它验证了已执行路径与控制树的一致性，不替代订单判据。[逐程序复核](tables/temporal.csv) · [S01 逐动作时序](programs/S01/M/temporal.json)",
        "在错误身份负对照开发中增加了设备行为和物料身份的逐回执比对。保留早期原始评分，所有提交再按同一组增强判据重算，未改变任何整单通过与失败结论。证据包中 `study/rescored.jsonl` 保留原始判定哈希及补充检查。",
        "## 7. 如何查看与复核",
        f"目录中提供 {len(programs)} 份可直接重放的示例。按方法和场景取最早通过名义验收的采样，未按扰动成绩挑选。B0 覆盖全部可行配置，M 单列其成功配置，H 只列模型参与的成功配置。每份包含源码、编译树、参数、工步、逐请求关联、工况和验收记录。一个高层转移可以由服务或联动动作实现，候选节点列表不等价于每条转移的独立物理证明。",
        "[S01 生成程序](programs/S01/M/process.py) · [S01 参数与请求](programs/S01/M/bindings.json) · [S08 编译控制树](programs/S08/M/tree.json) · [S06 阻断依据](programs/S06/blocker.json) · [文件指纹](checksums.sha256)",
        "在仓库根目录运行 `python -B -X utf8 test/test3/algorithm/main.py verify` 可本地检查哈希、修订链并从物理回执重新评分，不调用模型。`evidence.zip` 中的 `study/` 保存各次模型输入输出、首稿、修复版本和回执索引，`physical/` 按执行指纹保存编译结果及压缩回放。运行源码版本和数据摘要见 [protocol.json](protocol.json)。",
    ]
    return "\n\n".join(lines) + "\n"


def render(out, summary, rows, conditions, repair, programs):
    from .offsets import plot

    plot(out, conditions)
    data = {
        "summary": summary,
        "rows": rows,
        "conditions": conditions,
        "repairs": repair,
        "programs": programs,
    }
    safe = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace(
        "<", "\\u003c"
    )
    template = Path(__file__).with_name("report.html").read_text(encoding="utf8")
    write(out / "index.html", template.replace("__DATA__", safe))
    write(out / "README.md", narrative(summary, rows, conditions, programs))


def release(root, out):
    from .walkthrough import examples
    from .archive import rescore
    from .programs import temporal_checks

    lock(root)
    out.mkdir(exist_ok=True, parents=True)
    tables = out / "tables"
    if (out / "protocol.json").exists():
        require(read(out / "protocol.json")["batch"] == root.name, "Select a new result directory")
    print("Re-scoring registered conditions", flush=True)
    count = rescore(root)
    print("Re-scored submissions", count, flush=True)
    collect(root)
    publish_cases(root, LAB / "dataset")
    summary, rows, conditions, repair = aggregates(root, tables)
    require(len(repair) == 294 and len(rows) == 521, "Incomplete full study")
    summary["models"] = model_log(root, tables)
    summary["temporal"] = temporal_checks(root, out)
    programs = publish_programs(root, out, rows, conditions)
    examples(root, out)
    write(out / "summary.json", summary)
    render(out, summary, rows, conditions, repair, programs)
    print("Archiving measured evidence", flush=True)
    meta = pack(root, out)
    write(
        out / "protocol.json",
        dict(
            batch=root.name,
            model="qwen3.8-flash",
            temperature=0.3,
            budget=dict(
                samples=3,
                rule_samples=1,
                repairs=2,
                control_tokens=32768,
                local_patch_tokens=4096,
                policy_tokens=768,
                runtime_ticks=500000,
            ),
            evidence=meta,
            runtime=runtime_info(),
            selection="first accepted nominal submission within budget; no hidden-condition optimization",
            inputs={
                p.name: sha(p) for p in (LAB / "dataset").iterdir() if p.suffix in (".jsonl", ".zip")
            },
            sources={
                p.relative_to(ALG).as_posix(): sha(p)
                for p in (ALG / "ac3").rglob("*")
                if p.suffix in (".ts", ".mjs", ".py", ".html")
            },
        ),
    )
    checksum(out)
    print("Verifying archive", flush=True)
    print(verify(out))
