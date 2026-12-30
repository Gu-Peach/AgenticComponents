"""Summarize raw, single-turn role assignment probes. No models are called here."""

from __future__ import annotations

import argparse
import json
import sqlite3
import zlib
from collections import Counter

from twin.export import write_csv
from twin.model import digest, json_object
from twin.roles import roles, validate_roles
from twin.run import WORLDS, make_world
from twin.scene import BASE, read, require
from twin.suite import DB, ROOT

DESIGNS = [
    "首版输入。保留工作范围，只给全场角色字典",
    "移除工作范围，在指令补充职责说明",
    "区分托管供料、托管库存和观察，补充类型约束",
    "区分托管职责，增加输送动作目标位置",
    "按设备类型、是否独立发令与全场角色集合限制候选",
    "同一候选约束，完整场景重跑",
]


def inspect(keys):
    detail, changes = [], []
    with sqlite3.connect(DB) as db:
        db.row_factory = sqlite3.Row
        for n, key in enumerate(keys):
            scores = Counter()
            snapshot = read(ROOT / key / "index.json") if key.startswith("batch-") else None
            attempts = 0
            for sid in sorted(WORLDS):
                scene = make_world(sid)
                reference = roles(scene.scene, scene.plan)
                run = snapshot["runs"][sid]["run"] if snapshot else key
                args = db.execute(
                    """SELECT c.*,i.data FROM calls c JOIN inputs i ON i.sha=c.context_sha
                        WHERE c.run=? AND c.scene=? AND c.stage='allocate' ORDER BY c.id""",
                    (run, sid),
                ).fetchall()
                first = next(r for r in args if r["http"] == 200)
                raw = zlib.decompress(first["data"]).decode()
                require(digest(raw) == first["context_sha"], "模型输入摘要不符")
                task = json.loads(json.loads(raw)["messages"][1]["content"].splitlines()[1])
                pred = json_object(first["response"])
                assignments = pred.get("roles", {})
                valid = not validate_roles(pred, reference, scene.scene)
                scores["valid"] += valid
                attempts += len(args)
                for dev, value in sorted(reference.items()):
                    eligible = task["devices"][dev].get("applicable")
                    require(eligible is None or value in eligible, "错误过滤了真实角色")
                    ok = assignments.get(dev) == value
                    scores["checked"] += 1
                    scores["correct"] += ok
                    scores["restricted"] += int(eligible is not None and len(eligible) == 1)
                    detail.append(
                        {
                            "组别": n,
                            "来源": key,
                            "场景": sid,
                            "调用号": first["id"],
                            "设备": dev,
                            "类型": scene.scene.types[dev],
                            "候选范围": ",".join(eligible) if eligible else "全场字典",
                            "模型首答": assignments.get(dev, ""),
                            "验收角色": value,
                            "首答匹配": ok,
                            "整表匹配": valid,
                        }
                    )
            changes.append((DESIGNS[n], scores, attempts))
    return detail, changes


def report(keys):
    detail, changes = inspect(keys)
    path = BASE / "results" / keys[-1]
    write_csv(path / "角色分工对照.csv", detail)
    lines = [
        "# 主 Agent 分工的逐项复核",
        "",
        "同一套 18 场原始订单，按首次收到的 HTTP 200 答复评分。主 Agent 一次提交一场角色表。缺失、越权或类型不符会使整份角色表被退回。每个实例另有一分，用来定位集中在哪些设备。服务限流另记为传输重试。",
        "",
        "| 组 | 输入处理 | 整表首答 | 实例首答 | 仅一个可选角色的实例 | 分工 HTTP 次数 |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for n, (name, s, calls) in enumerate(changes):
        lines.append(
            f"| {n} | {name} | {s['valid']}/18 | {s['correct']}/{s['checked']} | {s['restricted']} | {calls} |"
        )
    lines.extend(
        [
            "",
            "第 0、5 组来自两个完整批次，其分工请求数已计入相应批次。第 1–4 组各为一次独立角色测试，每场只评一答。对照试验调试过这些场景，不用于估计未知布局上的效果。",
            "",
            "## 如何解释结果",
            "",
            "- 取消原有工作范围后，模型更容易把联动输送、随动轴当作独立发令设备。保留控制权描述很重要。",
            "- 仓储料箱与环境供料都可能没有独立工步。二者在库存归属、来料和通知责任上有差别，不能只按设备名称判断。",
            "- 最终版由程序根据类型、工艺中是否有独立调用及本场角色字典生成可选集合，模型从中派工。仅剩一个角色时只能检验约束内确认。",
            "- 此处每组只复算首答。模型未通过后重新作答的结果可在正式批次分阶段统计中查看。",
            "",
            "[设备、候选、首答与角色清单](角色分工对照.csv) · [角色定义与判据](../../twin/roles.py)",
        ]
    )
    (path / "主控角色复核.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    print(*lines[:12], sep="\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("runs", nargs=6)
    report(p.parse_args().runs)
