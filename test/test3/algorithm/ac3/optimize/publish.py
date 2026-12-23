"""Package an isolated study without modifying the earlier results or stress tests."""

from __future__ import annotations
from pathlib import Path
from collections import Counter
import json
from ac3.core import read, write, require
from ac3.datasets.inputs import POSITIVES
from ac3.reporting.archive import checksum
from ac3.reporting.metrics import table
from .common import check_sources, case_file
from .analysis import summarize
from .evidence import snapshot, verify


def remaining_cases(root, out, rep):
    """Keep every failed attempt and the last available error, including no-op second steps."""
    examples = []
    for r in sorted(rep, key=lambda v: (v["case"], v["uid"])):
        if r["kind"] != "extension" or r["aligned_pass"]:
            continue
        uid = r["uid"]
        original = root / "repair" / uid
        first = root / "typed" / uid / "1"
        last = root / "alignment" / uid / "2"
        a, b = read(first / "result.json"), read(last / "result.json")
        final = b if b.get("changed") else a
        target = out / "unresolved" / uid
        for name in ("initial.py", "diagnosis.json"):
            write(target / name, (original / name).read_bytes())
        for i, d in enumerate([first, last], 1):
            for name in ("process.py", "result.json", "patch.diff", "assessment.json"):
                if (d / name).exists():
                    write(target / f"edit-{i}" / name, (d / name).read_bytes())
        examples.append(
            dict(
                case=r["case"],
                uid=uid,
                initial=r["initial"],
                last_status=final["status"],
                first_status=a["status"],
                second_status=b["status"],
                last_error=final.get("error"),
                second_error=b.get("error"),
                last_key=final.get("key"),
                initial_path=f"unresolved/{uid}/initial.py",
                diagnosis_path=f"unresolved/{uid}/diagnosis.json",
            )
        )
    table(out / "tables/unresolved.csv", examples)
    paragraphs = [
        "# 补充 2 仍未交付的原稿",
        "每一行对应一份扩展集初稿。若第二阶段没有可提交的补丁，保留上一个阶段的错误。点击编号可查看原稿。标为编辑失败的输入未能生成合法修订。",
    ]
    labels = {"rejected": "编译未通过", "invalid_edit": "编辑失败", "failed": "回放失败"}
    output = []
    for r in examples:
        u = r["uid"]
        reason = str(r["last_error"]).replace("|", "｜").replace("\n", " ")
        label = labels.get(r["last_status"], r["last_status"])
        output.append(
            [
                r["case"],
                f"[{u}](unresolved/{u}/initial.py)",
                label,
                reason,
                f"[初始诊断](unresolved/{u}/diagnosis.json) · [首轮](unresolved/{u}/edit-1/result.json) · [第二轮](unresolved/{u}/edit-2/result.json)",
            ]
        )
    paragraphs.append(md(["配置", "程序编号", "阶段", "错误信息", "记录"], output))
    write(out / "unresolved.md", "\n\n".join(paragraphs) + "\n")
    return dict(Counter(v["last_status"] for v in examples))


def samples(root, out, gen, rep):
    exported = []
    for s in POSITIVES:
        p = case_file(root, s, "constrained", 1)
        target = out / "programs" / s
        for name in ("tree.json", "process.py", "temporal.json", "assessment.json", "scheduling.json"):
            if (p / name).exists():
                write(target / name, (p / name).read_bytes())
        for name in ("prompt.json", "answer.json"):
            write(target / name, (case_file(root, s, "agent", 1) / name).read_bytes())
        meta = read(p / "result.json")
        exported.append(
            dict(
                case=s,
                trial=1,
                source=meta.get("source"),
                key=meta.get("key"),
                passed=meta["passed"],
                path=f"programs/{s}/process.py",
            )
        )
    write(out / "programs/S06/block.json", read(root / "generation/S06/block.json"))
    table(out / "programs/index.csv", exported)
    for r in rep:
        if r["kind"] != "natural":
            continue
        p = root / "refinement" / r["uid"]
        target = out / "repairs" / r["case"]
        write(target / "initial.py", (root / "repair" / r["uid"] / "initial.py").read_bytes())
        write(target / "verdict.json", read(p / "verdict.json"))
        for n in ("joint", "second"):
            for f in ("result.json", "patch.diff", "assessment.json"):
                if (p / n / f).is_file():
                    write(target / n / f, (p / n / f).read_bytes())
        if r["passed"]:
            write(target / "final.py", (p / "final.py").read_bytes())
    summary = []
    for path in sorted(root.glob("repeat/*/*/result.json")):
        item = read(path)
        summary.append(
            dict(
                case=item["case"],
                source=item["source"],
                run=item["repeat_of"],
                replica=item["key"],
                **item["equal"],
            )
        )
    expected = len({r["source"] for r in gen if r["source"]})
    require(len(summary) == expected, "Missing reproducibility test")
    table(out / "tables/repeat.csv", summary)
    return dict(
        n=len(summary),
        same=sum(all(r[k] for k in ("tree", "bundle", "frames", "status", "ticks")) for r in summary),
    )


def md(cols, rows):
    return "\n".join(
        [
            "| " + " | ".join(cols) + " |",
            "|" + "---|" * len(cols),
            *["| " + " | ".join(map(str, row)) + " |" for row in rows],
        ]
    )


def ratio(a, b):
    return f"{a}/{b}（{a/b:.1%}）" if b else "—"


def narrative(data):
    m = data["generation"]
    a, b, d, e = data["repair"]
    r = data["repeat"]
    t = data["transfer"]
    q = data["calls"]
    recovery = data["recovery"]
    failures = data["remaining"]
    ci = m["per_scene_delta"]
    pct = 100 * (1 - m["new_tokens"] / m["old_tokens"])
    blocks = []
    for k in data["scenes"]:
        blocks.append(
            [
                k["case"],
                k["old_first"],
                k["raw"],
                k["first"],
                k["adjusted"],
                k["same"],
                k["rule_ticks"],
                k["mean_ticks"],
            ]
        )
    lines = [
        "# 研究点三 · 工步编排与程序修复的第二轮实验",
        "[交互式结果](index.html) · [运行说明](../../algorithm/OPTIMIZATION.md) · [输入与证据](evidence.zip) · [原实验](../2026-12-15/README.md)",
        "**结论。** 在 18 个已有可行配置上，把模型输出从逐动作代码改为工步分组并校验依赖，首稿整单通过数从 "
        f"{m['old_first']} 增至 {m['passed']}，达到原来的 {m['passed']/m['old_first']:.2f} 倍。无模型组也通过 {m['rules']}/18。新增收益主要来自将批次、设备交接与必要顺序落实到确定性工具中，不能归因于模型本身变强。",
        f"上一轮配对的 18 份自然失败稿，采取联合修改和必要的结构调整后通过 {b['passed']} 份。其中 {b['local']} 份属于较小的局部修改，{b['reflow']} 份重排了控制结构，另 {b['large']} 份改动较大。只计第一类，仍达原完整修复成绩 {b['old_final']}/18 的 {b['local']/b['old_final']:.2f} 倍。已查看过这些错误，相关结果用于工程回归。",
        f"第三轮版本在另外 145 份带源码的失败稿上修好 {e['passed']} 份。查看该批错误后，两次追加改进依次修好 {e['extra_pass']} 和 {e['aligned_pass']} 份，末版中有 {e['aligned_large']} 份大改。后两次按既有样本调试，不能用作独立测试成绩。",
        "## 1. 比较口径",
        "从上一轮原始输入恢复 17 个原始可行任务和 S06-low 低箱正例。原 S06 的不可行规划仍在生成前[保留阻断](programs/S06/block.json)。本轮不重算研究点二的路线和几何，不改验收任务书、工作台与上一轮 3.3 的冻结程序或工况结果。全部新回放使用相同引擎指纹、1/60 秒步长和 500,000 步上限，仅测名义工况。",
        "本轮预先固定首稿和两轮修复的分母。首稿必须在首次外部编译、装配及实测整单验收时通过。模型输出在发令前经过依赖与资源检查。模型原分组直接展开的成绩单列，避免将程序完成的纠正归为模型判断。对一次应答不做多次重采样择优。",
        f"所有新模型请求使用 qwen3.8-flash，温度 0.3。先导 {q['pilot']} 次，正式 {q['formal']} 次，累计账本从 {q['before']} 增至 {q['last']}/{q['limit']}。本轮修复实验不再请求模型。正式生成的输入输出合计 {m['new_tokens']:,} token，上轮 M 组首稿为 {m['old_tokens']:,}，下降 {pct:.1f}%。模型本轮只接收工步级输入，提示与输出任务均有变化。",
        "## 2. 3.1 工步编排",
        "研究点二给出设备路线、主要技能和点位。工具把绑定参数、有限循环及不可拆分的同步动作整理为工步块。模型接收打乱展示次序的工步说明和可选策略，提出分组、次序和并行关系。确定性调度器校验覆盖、依赖、同步与资源冲突，展开控制树再生成 DSL。缺项、重复项和未知工步会拒绝提交。",
        md(
            ["实验条件", "名义整单通过", "计分对象"],
            [
                ["旧 M 首稿", ratio(m["old_first"], 54), "逐动作控制树"],
                ["旧 M 修复后", ratio(m["old_final"], 54), "最多两轮修复"],
                [
                    "新模型分组直接展开",
                    ratio(m["raw_pass"], 54),
                    "保留技能绑定与块内协议，按模型原分组运行",
                ],
                [
                    "新模型分组加依赖检查",
                    ratio(m["passed"], 54),
                    "同一份模型回答，编译前满足先后、互斥与同步条件",
                ],
                ["新规则组", ratio(m["rules"], 18), "相同约束，输入工步顺序为默认优先级"],
            ],
        ),
        f"程序调整了 {m['projected']} 份分组，其中 {m['projected_gain']} 份由失败转为通过，{m['projected_loss']} 份出现回归。{m['same_tree']}/54 与新规则组的规范化树相同，比较忽略节点名和多余的顺序嵌套，保留并行提交顺序。{m['same_bytes_v1']}/54 与旧 B0 源码逐字节相同。新管线不读取 B0 程序，独立实现的角色协议可以得到相同的解。",
        f"54 份提交中有 {m['unique']} 份不同源码。每份不同程序另启独立仿真世界，{r['same']}/{r['n']} 份的编译树、发布包、状态、仿真步数和逐帧摘要一致。相同输入、源码、运行器、复验编号的请求共享执行证据。按父场景等权重采样 3,000 次，首稿交付率差值为 {ci['delta_pp']:+.2f} 个百分点，95% 区间 [{ci['lo_pp']}, {ci['hi_pp']}]。样本没有覆盖未见设备族。",
        f"以原 M 修复后的 {m['old_final']}/54 作对照时，新方法首稿为原来的 {m['passed']/m['old_final']:.2f} 倍，已达这批任务的上限。耗时节省来自仿真步数，未计模型延迟。规则组的默认策略没有对节拍进行搜索。",
        md(
            [
                "配置",
                "旧首稿",
                "原分组",
                "检查后",
                "分组调整",
                "同规则树",
                "规则 tick",
                "新方法平均 tick",
            ],
            blocks,
        ),
        "每行生成 3 次。规则列每配置测一次。比较节拍时只计同一订单、同一布局且完整交付的程序。[生成明细](tables/generation.csv) · [复验](tables/repeat.csv) · [首份程序索引](programs/index.csv)",
        "**S01。** 模型把逐件退臂改为每盘汇合后退臂，两臂清空后才退盘。三个提交均完成 36 件和 3 个空盘的核验，平均仿真步数较默认规则减少 "
        f"{data['scenes'][0]['saving']:.2f}%。[模型分组](programs/S01/answer.json) · [控制树](programs/S01/tree.json) · [工艺源码](programs/S01/process.py) · [逐请求证据](programs/S01/temporal.json)",
        f"**S03。** 交接完成后，交出方撤离与接收方放置可并发，平均仿真步数减少 {data['scenes'][2]['saving']:.2f}%。S14 同时发令的支路次序变化多用了 1 步。其余配置没有观察到同量级的节拍收益。[S03 调度](programs/S03/scheduling.json) · [S16 被纠正的依赖](programs/S16/scheduling.json)",
        f"**复用试验。** 在原六个工艺族的 12 项批量变更上，沿用父任务的三份调度方案，重新解析物料身份、循环和工位，删除缩短批量后不存在的整段任务，整单通过 {t['passed']}/{t['n']}。上轮重新生成的成绩为 {t['old']}/36，协议不同，不能直接解释成未见任务上的模型收益。另有 {t['blocked']} 项缺少必要技能的输入均阻断。[迁移明细](tables/transfer.csv)",
        "## 3. 3.2 逐轮优化",
        md(
            ["方法", "单缺陷首次", "单缺陷最终", "自然错误首次", "自然错误最终"],
            [
                ["原 R3", a["old_first"], a["old_final"], b["old_first"], b["old_final"]],
                ["第一轮 · 调整动作插入位置", a["local_prototype"], "—", b["local_prototype"], "—"],
                [
                    "第二轮 · 联合修正绑定与作用域",
                    a["joint_first"],
                    a["joint_final"],
                    b["joint_first"],
                    b["joint_final"],
                ],
                ["第三轮 · 约束重复次数和撤离窗口", a["first"], a["passed"], b["first"], b["passed"]],
            ],
        ),
        "受控单缺陷固定 24 份，原始最终通过率已达 100%。改进目标是首轮解决。第一轮误把双机床的批末归位移进单件循环，引入一次互锁回归。第二轮将该规则限定在需要逐件撤离的载具任务，并将设备角色、循环作用域和动作顺序放在同一次修改中核对。",
        "自然失败稿使用原先配对的 18 份同哈希源码。原版为完整 R3，包含本地规则和模型补丁。新版主要由确定性工具修正，最多两轮物理复验，成功即停止。所有成功程序均核对任务声明不变。以修改前后较大的静态调用数为分母，保留相同节点标识、设备、行为和参数 AST 的调用比例低于 70% 时单列大改。其余再按是否重建控制结构区分。该分档用于保守解释结果，未替代实物验收。",
        f"在 {b['n']} 份中，第三轮小范围局部修复 {b['local']} 份，重排 {b['reflow']} 份，大改 {b['large']} 份。部分大改最初存在未注册的供料命令或错误的工件引用。S12、S16 重复展开，修复保留原任务头，按每种带参数动作应出现的次数去重并重组控制区段。这些结果不能全部表述为小补丁。",
        "[S06 对齐顺序](repairs/S06-low/joint/patch.diff) · [S13 并发与横推修订](repairs/S13/second/patch.diff) · [S16 原稿](repairs/S16/initial.py) · [S16 修订规模](repairs/S16/verdict.json) · [全部修复明细](tables/repairs.csv)",
        f"**新增双缺陷。** 保留一个跨工步或状态错误，再加入独立的载荷归属或缺字段错误，六场共 24 份。原来的单步确定性编辑两轮通过 {d['old_final']}/24。联合修改首轮通过 {d['first']}/24。该对照只运行旧版的本地编辑部分。",
        f"**分档敏感性。** 在 18 份原始自然错误上，排除区域控制结构重建后，原调用保留比例下限从 70% 提高到 90%，仍有 {data['sensitivity'][2]['passed']}/18 份通过，为旧版原始成功数的 {data['sensitivity'][2]['passed']/b['old_final']:.2f} 倍。要求全部调用原样保留时仍有 {data['sensitivity'][3]['passed']} 份通过。调用未变不代表执行顺序、作用域和同步关系未变。[阈值与场景](tables/sensitivity.csv)",
        "## 4. 扩展验证及局限",
        f"原归档包含 241 条去重自然失败记录，78 条没有形成 DSL 源码。其余 163 份中，扣除用于开发的 18 份，保留 145 份有源码的失败记录。这些样本来自相同工艺与不同生成组。没有将未形成源码的记录计作修复成功。原来 4/18 的基准只适用于原配对集。",
        md(
            ["145 份扩展集", "通过", "说明"],
            [
                ["旧版本地工具", ratio(e["old_final"], 145), "无模型补丁，不等同旧版完整 R3"],
                ["联合修复", ratio(e["joint_final"], 145), "未使用扩展集调整该版本"],
                ["加入重复次数和撤离检查", ratio(e["passed"], 145), "冻结后在扩展集复验"],
                [
                    "补充实验 1 · 修复调用格式与参数",
                    ratio(e["extra_pass"], 145),
                    "已查看扩展失败模式后改进，仅作回顾分析",
                ],
                [
                    "补充实验 2 · 同一首轮补丁，调整第二轮",
                    ratio(e["aligned_pass"], 145),
                    "静态核对缺失动作及并发汇合，按条件重排，仅作回顾分析",
                ],
            ],
        ),
        f"补充方案依据可匹配的设备和技能，对载荷、参数表达和重复调用做一次一对一匹配。相对第三轮有 {e['typed_regressions']} 份由通过转为失败。按同样的保留比例与局部修改界限，补充方案中 {e['typed_local']} 份属于小改通过。不能将大面积参数替换、区域重组与局部修复的难度混为一谈。",
        f"两次追加分析共用首轮补丁，第二次增加 {e['aligned_gains']} 份通过，回退 {e['aligned_losses']} 份。新增规则允许补齐定位、停带和撤离，条件是全部非定位类设备调用的设备、技能和实参多重集完全相同，且总调用匹配比例至少为 50%。有 {e['aligned_motion']} 份通过这一途径修复。这个比例用于第二轮候选准入。最终改动分档仍按原稿和最终稿的 70% 标准。",
        md(
            ["版本", "原 18 份通过", "其中局部", "扩展 145 份通过", "其中局部", "扩展集按场景等权"],
            [
                [
                    "次数和撤离检查",
                    b["passed"],
                    b["local"],
                    e["passed"],
                    e["local"],
                    str(e["passed_macro_pct"]) + "%",
                ],
                [
                    "补充 1",
                    b["extra_pass"],
                    b["typed_local"],
                    e["extra_pass"],
                    e["typed_local"],
                    str(e["extra_pass_macro_pct"]) + "%",
                ],
                [
                    "补充 2",
                    b["aligned_pass"],
                    b["aligned_local"],
                    e["aligned_pass"],
                    e["aligned_local"],
                    str(e["aligned_pass_macro_pct"]) + "%",
                ],
            ],
        ),
        f"末版在扩展集的成功案例中有 {e['aligned_local']} 份较小局部修改、{e['aligned_reflow']} 份结构重排、{e['aligned_large']} 份较大改动。仍有 {e['n']-e['aligned_pass']} 份无法修复。错误包括缺失主要操作、循环和显式展开无法可靠对应、调用格式无法解析。按场景等权时，先计算每个配置的修复率，再取平均。[逐场分解](tables/extension-by-case.csv) · [各轮明细](tables/repairs.csv)",
        f"**新错误复验。** 取 3.1 未约束分组中所有失败的 {recovery['n']} 份程序，来自 S02、S04、S16。修复器只取输入、源码和诊断，不接收纠正后的控制树。补充 2 通过 {recovery['passed']}/{recovery['n']}，其中 {recovery['local']} 份局部修改、{recovery['reflow']} 份重排、{recovery['large']} 份较大改动。该组与原 18 份、扩展 145 份分别统计。它只检验本轮原分组的顺序问题。[跨阶段逐稿结果](tables/raw-recovery.csv)",
        f"**剩余失败。** 最末一次有记录的编辑中，{failures.get('rejected',0)} 份编译未通过，{failures.get('invalid_edit',0)} 份未能形成有效补丁，{failures.get('failed',0)} 份回放等待超时。[逐份错误和原稿](unresolved.md) · [失败清单](tables/unresolved.csv)",
        "## 5. 结论适用范围",
        "如果论文考察约束指导的代码生成，可以报告 54/54 的系统首稿通过率，并同时报告原分组和无模型对照。若考察局部修复能力，应优先报告固定版本的局部成功数与改动量。补充实验说明结构恢复能够提高工程交付率，无法直接支持局部修复能力随版本同步提升。",
        "**保留结果。** 本轮只验证程序生成与修复。原始 3.3、原任务书、旧证据和工况结果逐文件核对，未对新版本声称跨工况通过。新规则按当前已支持的工艺族编写，覆盖率与有效性结论限于这些协议。",
        "在仓库根目录运行 `python -B -X utf8 test/test3/algorithm/optimize.py verify` 可离线校验归档。所有新请求、模型输出、修订、独立物理回执及复算代码见 [evidence.zip](evidence.zip)。",
    ]
    return "\n\n".join(lines) + "\n"


def render(out, summary, gen, rep):
    """Avoid injecting model text as markup in the standalone, offline dashboard."""
    template = Path(__file__).with_name("index.html").read_text(encoding="utf8")
    payload = json.dumps(
        dict(summary=summary, generation=gen, repairs=rep),
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).replace("<", "\\u003c")
    write(out / "index.html", template.replace("__PAYLOAD__", payload))
    write(out / "README.md", narrative(summary))


def publish(root, out):
    print("Checking baseline", check_sources(root), flush=True)
    out.mkdir(parents=True, exist_ok=True)
    summary, gen, rep, _ = summarize(root, out)
    summary["repeat"] = samples(root, out, gen, rep)
    summary["remaining"] = remaining_cases(root, out, rep)
    render(out, summary, gen, rep)
    print("Packaging evidence", flush=True)
    summary["archive"] = snapshot(root, out)
    write(out / "summary.json", summary)
    checksum(out)
    print(verify(out), flush=True)
