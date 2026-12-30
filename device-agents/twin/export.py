"""Generate the terminal report and reproducible, credential-free score tables."""

from __future__ import annotations

import argparse
import csv
import io
from collections import Counter, defaultdict
from zipfile import ZIP_DEFLATED, ZipFile

from .metrics import call_summary, rows_for, summarize_by
from .model import digest
from .observe import STAGES, fmt, log
from .run import WORLDS, save
from .scene import BASE, read, require
from .suite import DB, ROOT, recheck


def sheet(rows):
    rows = list(rows)
    if not rows:
        return ""
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
    writer.writeheader()
    for record in rows:
        safe = {
            k: ("'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v)
            for k, v in record.items()
        }
        writer.writerow(safe)
    return stream.getvalue()


def write_csv(path, rows):
    path.write_bytes(sheet(rows).encode("utf-8-sig"))


def stage_line(sid, name, stage, rows):
    data = call_summary(rows)
    return {
        "场景": sid,
        "设备": name,
        "阶段": STAGES.get(stage, stage),
        "请求次数": data["requests"],
        "逻辑决策点": data["decisions"],
        "首答正确": data["first"]["correct"],
        "首答正确率%": data["first"]["percent"],
        "最终正确": data["final"]["correct"],
        "最终正确率%": data["final"]["percent"],
        "传输重试": data["transport_retries"],
        "模型修正": data["correction_calls"],
        "输入token": data["input_tokens"],
        "输出token": data["output_tokens"],
    }


def grouped(rows, keys):
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[k] for k in keys)].append(row)
    return sorted(groups.items())


def unit_label(sid, doc):
    stats = doc["stats"]
    if doc["error"]:
        return "受控停止，0/4 出库"
    data = read(ROOT / doc["run"] / "final.json")
    if sid in {"S02", "S07", "S05"}:
        return f"{len(data['departures'])} 盘出线"
    if sid == "S13":
        return "1 盘 3 排交付"
    if sid in {"S11", "S12", "S15", "S09"}:
        return f"{len(data['delivered'])} 套交付"
    if sid == "S16":
        return f"{len(data['delivered'])} 盘交付，{stats['boxes']} 盒"
    if sid == "S17":
        return "3 组交付，5 张骨架排出"
    if sid == "S18":
        return f"{len(data['parked'])} 盘停靠"
    return f"{len(data['delivered'])} 件交付"


def record_export(doc):
    sid = doc["scene"]
    by_id = {e["callIds"][-1]: e for e in log(ROOT / doc["run"]) if e["kind"] == "MODEL"}
    run_rows = rows_for(DB, doc["run"])
    for row in run_rows:
        effect = by_id.get(row["id"], {})
        yield {
            "场景": sid,
            "运行": doc["run"],
            "调用ID": row["id"],
            "设备": row["agent"],
            "阶段": STAGES.get(row["stage"], row["stage"]),
            "决策ID": row["decision"],
            "推理轮次": row["turn"],
            "传输尝试": row["attempt"],
            "请求模型": row["model"],
            "返回模型": row["response_model"],
            "服务回执摘要": digest(row["provider_id"])[:16] if row.get("provider_id") else "",
            "HTTP": row["http"],
            "传输与解析": row["status"],
            "工序判定": row["verdict"],
            "未通过原因": row["issue"],
            "耗时秒": row["seconds"],
            "输入token": row["input_tokens"],
            "输出token": row["output_tokens"],
            "技能": row["skill"],
            "正文摘要": row["skill_sha"],
            "输入摘要": row["context_sha"],
            "工步": effect.get("step", ""),
            "模拟毫秒": effect.get("ms", ""),
            "动作": effect.get("answer", {}).get("action", ""),
            "依据": effect.get("answer", {}).get("reason", ""),
        }


def gather(batch):
    index = read(ROOT / batch / "index.json")
    require(
        index["status"] == "passed" and set(WORLDS) <= set(index["runs"]), "批次未通过或未覆盖全部18场"
    )
    result = {}
    for name in sorted(index["runs"]):
        row = index["runs"][name]
        checked = recheck(ROOT / row["run"])
        require(
            checked["scene"] == name
            and checked["fingerprint"] == index["fingerprint"]
            and checked["model"] == index["model"],
            "版本、场景或模型不符",
        )
        result[name] = checked
    return index, result


def tables(path, index, docs):
    calls = []
    stages = []
    identities = []
    verification = []
    scene_rows = []
    task_tests = []
    org = {v["run"]: k for k, v in docs.items()}
    with ZipFile(path / "调用与工步明细.zip", "w", compression=ZIP_DEFLATED, compresslevel=7) as bundle:
        for name, doc in docs.items():
            run = doc["run"]
            folder = ROOT / run
            meta = read(folder / "run.json")
            rows = rows_for(DB, run)
            stats = doc["stats"]
            details = doc["metrics"]
            if name in WORLDS:
                calls.extend(rows)
            for (agent, stage), subset in grouped(rows, ["agent", "stage"]):
                identities.append(stage_line(name, agent, stage, subset))
            for (stage,), subset in grouped(rows, ["stage"]):
                stages.append(stage_line(name, "全部", stage, subset))
            for item, metric in details["metrics"].items():
                verification.append(
                    {
                        "场景": name,
                        "指标": item,
                        "正确": metric["correct"],
                        "检查总数": metric["total"],
                        "准确率%": metric["percent"],
                    }
                )
            for t in doc["tests"]:
                task_tests.append(
                    {"场景": name, "检查": t["name"], "通过": t["passed"], "明细": t["detail"]}
                )
            sc = details["calls"]
            choice = details["choice_types"]
            scene_rows.append(
                {
                    "场景": name,
                    "分组": "原始" if name in WORLDS else "额外对照",
                    "验收": "符合预期" if doc["passed"] else "未通过",
                    "结果": unit_label(name, doc),
                    "模型身份数": details["metrics"]["role_coverage"]["total"],
                    "工艺动作": stats["actions"],
                    "内部服务": stats["services"],
                    "跨设备依赖通知": stats["cross_device"],
                    "消息确认": stats["acks"],
                    "模拟毫秒": meta["ms"],
                    "真实请求": len(rows),
                    "逻辑决策点": sc["decisions"],
                    "首答正确": sc["first"]["correct"],
                    "最终正确": sc["final"]["correct"],
                    "首答准确率%": sc["first"]["percent"],
                    "最终准确率%": sc["final"]["percent"],
                    "单候选": choice.get("single", 0),
                    "多候选": choice.get("multiple", 0),
                    "等待": choice.get("waiting", 0),
                    "上报": choice.get("escalated", 0),
                    "模型修正": sc["correction_calls"],
                    "传输重试": sc["transport_retries"],
                    "运行号": run,
                }
            )
            bundle.writestr(name + "/calls.csv", sheet(record_export(doc)).encode("utf-8-sig"))
            for file in (
                "events.jsonl",
                "final.json",
                "report.json",
                "version.json",
                "run.json",
                "metrics.json",
                "memory.json",
            ):
                bundle.write(folder / file, name + "/" + file)
    for filename, rows in [
        ("逐场验收", scene_rows),
        ("各场阶段", stages),
        ("各设备各阶段", identities),
        ("执行链核验", verification),
        ("逐项断言", task_tests),
    ]:
        write_csv(path / (filename + ".csv"), rows)
    global_rows = rows_for(DB)
    gate = index["gate"]
    a0 = read(ROOT / gate["a0"] / "a0.json")
    master = {x["run"]: x["case"] for x in gate["runs"]}

    def category(r):
        if r in org:
            return "正式18场" if org[r] in WORLDS else "额外变体"
        if r in master:
            return "S16先导-" + master[r]
        if r.startswith(a0["run"]):
            return "A0最终"
        if r.startswith("A0"):
            return "A0研发"
        if r.startswith("probe-") or r.startswith("preflight"):
            return "接入试验"
        if r.startswith("choice-S14-"):
            return "S14 双候选盲测"
        if r.startswith("roles-probe-"):
            return "主控角色对照"
        return "研发与复验"

    all_attempts = []
    for r in global_rows:
        all_attempts.append(
            {
                "类别": category(r["run"]),
                "请求ID": r["id"],
                "运行号": r["run"],
                "场景": r["scene"],
                "角色": r["agent"],
                "阶段": r["stage"],
                "决策": r["decision"],
                "轮次": r["turn"],
                "传输尝试": r["attempt"],
                "HTTP": r["http"],
                "返回模型": r["response_model"],
                "传输及解析": r["status"],
                "本次判定": r["verdict"],
                "耗时秒": r["seconds"],
                "输入token": r["input_tokens"],
                "输出token": r["output_tokens"],
            }
        )
    write_csv(path / "全部调用台账.csv", all_attempts)
    counts = Counter(a["类别"] for a in all_attempts)
    save(path / "S16准入.json", gate)
    save(path / "A0试验.json", a0)
    save(path / "批次.json", index)
    summary = {
        "total": call_summary(calls),
        "stages": summarize_by(calls, "stage"),
        "breakdown": counts,
        "all_requests": len(global_rows),
        "all_status": Counter(r["status"] for r in global_rows),
    }
    save(path / "统计汇总.json", summary)
    return scene_rows, verification, summary, a0


def markdown(index, docs, scene_rows, verify, summary, a0):
    primary = [r for r in scene_rows if r["分组"] == "原始"]
    completed = sum(docs[n]["error"] is None for n in WORLDS)
    totals = summary["total"]
    names = dict(
        allocate="主 Agent 分工",
        accept="设备受理",
        choose="本机选择与等待",
        notify="核验后通知",
        review="主 Agent 收尾",
    )
    checks = Counter()
    good = Counter()
    for row in verify:
        if row["场景"] in WORLDS:
            key = row["指标"]
            checks[key] += row["检查总数"]
            good[key] += row["正确"]
    ab = a0["checks"]["A0.4"]
    a3 = a0["checks"]["A0.3"]
    all_roles = [d["metrics"]["assignment_first"] for k, d in docs.items() if k in WORLDS]
    role_score = sum(r["correct"] for r in all_roles)
    role_total = sum(r["total"] for r in all_roles)
    role_single = sum(docs[s]["metrics"]["choice_types"].get("role_single", 0) for s in WORLDS)
    role_multi = sum(docs[s]["metrics"]["choice_types"].get("role_multiple", 0) for s in WORLDS)
    n_single = sum(r["单候选"] for r in primary)
    n_multi = sum(r["多候选"] for r in primary)
    waiting = sum(r["等待"] for r in primary)
    risks = sum(r["上报"] for r in primary)
    lines = [
        "# 设备 Agent 离散事件验收",
        "",
        f"批次 `{index['batch']}` · 源码与技能摘要 `{index['fingerprint'][:12]}` · 指定模型 `{index['model']}`",
        "",
        f"**原始 18 场中，{completed} 场完成整单，{18 - completed} 场按任务边界停止。** "
        "S06 第四件带载净空不足，原任务交付为 0/4。低箱正例单列。"
        "本结果只验证 Python 与 SimPy 离散协作，接触、可达性、夹持力、连续轨迹和真实生产节拍未验证。",
        "",
        f"正式 18 场使用 **{totals['requests']:,} 次 HTTP 请求**，覆盖 {totals['decisions']:,} 个模型决策点。"
        f"模型修正 {totals['correction_calls']:,} 次，网络重试 {totals['transport_retries']:,} 次。"
        f"全部开发、接入、先导、变体与正式实验合计 {summary['all_requests']:,} 次，分类见下表。",
        "",
        "## 每个阶段的准确性",
        "",
        "每个独立决策只计一个分母。首答使用第一条 HTTP 200 响应，格式错误与非法提案均记错。"
        "初次传输失败后的成功重试不会抬高首答分母。首个网络尝试和最终有效答复另计。"
        "仅按可核对的结构、候选、工位授权、操作身份及事件结果计分，不评价任意自然语言解释的主观质量。",
        "",
        "| 阶段 | 请求 | 第一次网络尝试通过 | 首答准确率 | 最终准确率 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for key, name in [*names.items(), ("all", "合计")]:
        r = totals if key == "all" else summary["stages"][key]
        lines.append(
            f"| {name} | {r['requests']:,} | {fmt(r['first_http'])} | {fmt(r['first'])} | {fmt(r['final'])} |"
        )
    lines.extend(
        [
            "",
            f"主 Agent 每场提交一份整单角色表，任一设备错配都会导致整份分工退回。"
            f"拆到单设备，首答角色正确 {role_score}/{role_total}。设备受理核对任务、实例、技能和合法答复。"
            f"模型收到按类型和控制权筛选的角色选项，其中单选范围 {role_single} 台次，存在多个选项 {role_multi} 台次。"
            "工步选择检查当轮可用候选、阻塞与证据。通知检查消息类型、收件方和对应回执。收尾核对已完成工步与交付记录数和停止处理。",
            "",
            f"决策中有 {n_single:,} 次单候选提议、{n_multi:,} 次多候选选择、{waiting} 次等待和 {risks} 次边界上报。"
            "S16 从订单与托盘槽位构造依赖，其余场景主要在已有工艺依赖和行为绑定下决策。"
            "可选集合很小时，结果说明了模型按约束执行与等待的能力，不能据此推断开放式自主路线规划能力。",
            "",
            "| 执行核验项 | 正确 | 计分单位 |",
            "| --- | ---: | --- |",
        ]
    )
    for key, title, unit in [
        ("role_coverage", "决策身份覆盖", "主 Agent 与设备实例"),
        ("role_semantics", "角色语义符合职责", "各场设备实例"),
        ("skill_context", "技能正文实际进入请求", "HTTP 尝试"),
        ("reference_context", "参考章节内容与版本", "章节引用"),
        ("observation_binding", "观测身份、版本与时刻", "决策点"),
        ("memory_isolation", "实例隔离和上一工步索引", "决策点"),
        ("candidate_binding", "候选、载荷、前序回执匹配", "决策点"),
        ("candidate_authority", "提案与当前授权一致", "提案"),
        ("business_message", "跨设备通知正确关联", "跨设备消息"),
        ("ack", "接收确认正确关联", "跨设备与本机依赖"),
        ("resource_acquire", "独占资源无重叠", "开始事件"),
        ("behavior_commit", "工艺动作执行与回执一致", "工艺工步"),
        ("service_commit", "内部服务与回执一致", "辅助事件"),
        ("state_verify", "完成时的状态合法", "动作与服务"),
        ("supervision", "主控与全体接单记录齐全", "原始场景"),
    ]:
        lines.append(f"| {title} | {good[key]:,}/{checks[key]:,} | {unit} |")
    lines.extend(
        [
            "",
            "执行核验表按程序可观测事实逐条复算。与模型首答评估分开，拒绝错误提案不属于成功执行。",
            "",
            "## 逐场结果",
            "",
            "| 场景 | 结论 | 工艺动作 | 内部服务 | 模型请求 | 首答准确率 |",
            "| --- | --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for r in scene_rows:
        lines.append(
            f"| {r['场景']} | {r['结果']} | {r['工艺动作']} | {r['内部服务']} | "
            f"{r['真实请求']} | {r['首答准确率%']:.2f}% |"
        )
    lines.extend(
        [
            "",
            "带后缀的场景属于额外对照，不替换原始订单。S06 的限位条件由模型配置和已知横梁高度换算。"
            "输出保留前三件入库与 L1 持有 M04。S06-low 使用 0.30 m 箱高。S14-unequal 只更改两台车床周期。",
            "",
            "## 先导试验与复核",
            "",
            f"A0 实际发起 {a0['attempts']} 次请求。20 次按需查询中，"
            f"{a3.get('first_topic_correct', '未计')} 次首选正确章节，{a3['references_read']} 次最终取得条款。"
            f"等待时间和阈值均正确 {ab.get('observation_correct', '未计')}/20，"
            f"动作正确 {ab.get('action_correct', '未计')}/20，配对合格 {ab['pairs']}/{ab['total']}。"
            "记录见 [A0 结果](A0试验.json)。",
            "",
            "S16 首轮输出出现动作名和候选编号拼接，程序拒绝执行。后续明确字段、补充启动前条件与后置确认的区别，"
            "并把自由文本分工换成可核对的职责代码。S17 为每个料箱单独汇合入箱回执，切割床返回时同步改变成员位置。"
            "S16 另行验证通信重投、北侧延迟、共享缠膜位暂忙和叉车持载取消。",
            "",
            "## 所有请求的归属",
            "",
            "| 使用范围 | HTTP 请求数 |",
            "| --- | ---: |",
            *[f"| {name} | {n:,} |" for name, n in sorted(summary["breakdown"].items())],
            f"| 合计 | {summary['all_requests']:,} |",
            "",
            f"正式 18 场服务报告输入 {totals['input_tokens']:,} token、输出 {totals['output_tokens']:,} token。"
            f"未返回用量的尝试 {totals['no_usage']} 次，不推算费用。",
            "",
            "## 证据文件",
            "",
            "[逐场验收](逐场验收.csv) · [各场阶段](各场阶段.csv) · [逐设备逐阶段](各设备各阶段.csv) · "
            "[执行链核验](执行链核验.csv) · [逐项断言](逐项断言.csv) · [全部调用台账](全部调用台账.csv) · "
            "[调用与工步明细](调用与工步明细.zip)",
            "",
            "明细包按场景保存脱敏请求索引、事件、实例记忆、终态、判据与源码摘要。"
            "模型访问密钥及原始输入数据库不进入包内。重放同一批证据时保留运行号，另行调用模型需新建运行号。",
        ]
    )
    return "\n".join(lines) + "\n"


def export(batch):
    index, docs = gather(batch)
    folder = BASE / "results" / batch
    folder.mkdir(parents=True, exist_ok=True)
    args = tables(folder, index, docs)
    report = markdown(index, docs, *args)
    (folder / "验收报告.md").write_text(report, encoding="utf8")
    print(folder / "验收报告.md")
    print(report.split("## 逐场结果")[0])
    return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("batch")
    export(parser.parse_args().batch)
