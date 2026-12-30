"""Export a four-arm paired policy test, separately from the original scene batch."""

from __future__ import annotations

import argparse
import json
import sqlite3
import zlib
from collections import Counter

from twin.export import write_csv
from twin.model import digest
from twin.scene import BASE, read, require
from twin.suite import DB, ROOT


def summarize(names):
    rows = []
    summary = []
    categories = []
    with sqlite3.connect(DB) as con:
        for i, key in enumerate(names):
            folder = ROOT / key
            plan, report = read(folder / "plan.json"), read(folder / "challenge.json")
            sample = "变化组" if i >= 2 else "初始组"
            label = "精确条款" if i % 2 else "原 Skill"
            require(
                bool(report.get("holdout")) == (i >= 2) and bool(report.get("exact")) == bool(i % 2),
                "组序错误",
            )
            require(
                plan["model"] == report["model"] and len(plan["cases"]) == len(report["rows"]) == 24,
                "设置有误",
            )
            if not i % 2:
                control = plan
            else:
                require(
                    plan["skill"] == control["skill"]
                    and plan["model"] == control["model"]
                    and plan["cases"] == control["cases"]
                    and plan["rule"] != control["rule"],
                    "对照不成对",
                )
            score = Counter()
            pairs = Counter()
            for spec, r in zip(plan["cases"], report["rows"], strict=True):
                data = r["observation"]
                require(spec == [r["pair"], r["category"], r["reversed"], data], "现场与登记记录不同")
                actual = r["model"]["answer"]
                cid = r["model"]["callIds"][-1]
                raw, resp, model, run = con.execute(
                    "SELECT i.data,c.response,c.response_model,c.run FROM calls c JOIN inputs i ON i.sha=c.context_sha WHERE c.id=?",
                    (cid,),
                ).fetchone()
                msg = json.loads(zlib.decompress(raw))["messages"]
                require(
                    run == key
                    and model == plan["model"]
                    and json.loads(resp) == actual
                    and json.loads(msg[1]["content"].splitlines()[1]) == data,
                    "请求与记录不符",
                )
                require(
                    digest(msg[0]["content"].split("本次适用资料 decision-rules\n", 1)[1])
                    == plan["rule"],
                    "条款版本不符",
                )
                eligible = [c for c in data["candidates"] if c["finishedMs"] is not None]
                soon = min(c["finishedMs"] for c in eligible)
                chosen = next(
                    c
                    for m in data["registrationOrder"]
                    for c in eligible
                    if c["args"]["material"] == m and c["finishedMs"] == soon
                )
                correct = actual.get("candidateId") == chosen["candidateId"] and r["model"]["accepted"]
                require(correct == r["correct"], "答案判定冲突")
                score[r["category"]] += int(correct)
                pairs[r["pair"]] += int(correct)
                options = data["candidates"]
                rows.append(
                    {
                        "样本": sample,
                        "条件": label,
                        "场景": r["category"],
                        "配对号": r["pair"],
                        "候选顺序": "倒序" if r["reversed"] else "正序",
                        "请求号": cid,
                        "候选1": options[0]["args"]["material"],
                        "完工1毫秒": options[0]["finishedMs"],
                        "候选2": options[1]["args"]["material"],
                        "完工2毫秒": options[1]["finishedMs"],
                        "应选": chosen["candidateId"],
                        "实选": actual.get("candidateId"),
                        "选择正确": correct,
                        "运行号": key,
                        "规则摘要": plan["rule"],
                    }
                )
            categories.append(score)
            summary.append(
                (
                    sample,
                    label,
                    sum(score.values()),
                    sum(v == 2 for v in pairs.values()),
                    report["calls"]["requests"],
                )
            )
    target = BASE / "results" / "S14-choice"
    target.mkdir(parents=True, exist_ok=True)
    write_csv(target / "双候选记录.csv", rows)
    lines = [
        "# S14 机械臂双候选盲测",
        "",
        "正式场景主要检查给定约束下的受理、动作和交接。此处单独测试两个可行候选之间的优先选择。"
        "使用原场景中的机械臂、物料、工作点与抓放签名，构造完工次序和空手状态。"
        "每个情形交换候选排列，分别新建上下文，使用同一模型。首次返回即评分，不向模型提供正确答案或修改机会。",
        "",
        f"每组 12 对、24 次决定，合计 {sum(s[-1] for s in summary)} 次真实请求。"
        "配对正确要求两种排列都选择同一件正确物料，候选编号随排列改变。"
        "变化组另换完工时间、部分物料组合和候选编号；每组内两个版本的输入逐项一致。",
        "",
        "| 输入 | 技能 | 首选正确 | 两个顺序均正确 | 请求 |",
        "| --- | --- | ---: | ---: | ---: |",
        *[f"| {s} | {n} | {x}/24 | {y}/12 | {z} |" for s, n, x, y, z in summary],
        "",
        "| 决策条件 | 初始原文 | 初始修订 | 变化原文 | 变化修订 |",
        "| --- | ---: | ---: | ---: | ---: |",
        *["| " + k + " | " + " | ".join(f"{s[k]}/6" for s in categories) + " |" for k in categories[0]],
        "",
        "错误集中在后装先完工的情形。模型曾把相差 1 ms 和 250 ms 的完成事件当作同时完成，误按登记顺序选择。"
        "在独立试验副本增加[优先级条款](../../tests/variants/S14-priority.md)，明确成品优先、严格比较整数时间、完全相等时才看登记顺序。",
        "",
        "这里只测指定的双候选选择。盲测后，新版本将同版[精确条款](../../skills/robot-arm/references/s14-priority.md)用于 S14 上下料决策。"
        "首次整单验收记录保持原样，盲测成绩不计入正式场景分数。"
        "变化组也使用同一场景和任务类型，不支持推断其他车间的泛化水平。",
        "",
        "[逐项选择与回执索引](双候选记录.csv) · [试验入口](../../challenge.py)",
    ]
    (target / "双候选盲测.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    print(summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs=4)
    summarize(parser.parse_args().runs)
