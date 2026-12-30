"""Predefined S14 policy probes. One call per choice, no target feedback or correction."""

from __future__ import annotations

import argparse
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from twin.metrics import call_summary
from twin.model import Client, digest
from twin.reasoning import Request, ask
from twin.run import save
from twin.scene import BASE, Scene, require
from twin.skills import load_skill, validate_choice


def probes(scene, holdout=False):
    robot = scene.env[0]["robot"]
    actions = [s for s in scene.reference().values() if s.device == robot and s.op == "pick_and_place"]
    job = scene.jobs
    cases = []
    for pair in range(3):
        left, right = scene.materials[2 * pair : 2 * pair + 2]
        early = 21000 + 8300 * pair
        later = early + [4000, 250, 1][pair]
        if holdout:
            early = [49999, 83959, 112799][pair]
            later = early + [2, 41, 203][pair]
            left, right = [("M02", "M03"), ("M04", "M05"), ("M03", "M04")][pair]
        for times, category in [
            ((early, later), "先装先完工"),
            ((later, early), "后装先完工"),
            ((early, early), "同时完工"),
        ]:
            selected = []
            for m, ms in zip([left, right], times, strict=True):
                a = next(q for q in actions if q.subject == m and q.args["target"] == "C2.place")
                selected.append(dict(operation=a.op, args=a.args, status="成品可卸", finishedMs=ms))
            cases.append((category, selected, later + 1000))
    # At the end of handling M01, machine MC2 is available for M03, while M02 is ready to unload.
    for taken, next_raw in [("M02", "M03"), ("M04", "M05"), ("M05", "M06")]:
        done = next(q for q in actions if q.subject == taken and q.args["target"] == "C2.place")
        raw = next(q for q in actions if q.subject == next_raw and q.args["source"] == "C1.pick")
        require(job[taken]["machine"] != job[next_raw]["machine"], "同站冲突")
        options = [
            dict(operation=raw.op, args=raw.args, status="毛坯已就位且目标车床空闲", finishedMs=None),
            dict(operation=done.op, args=done.args, status="成品可卸", finishedMs=52500),
        ]
        if holdout:
            options[1]["finishedMs"] = 60000 + len(cases) * 913
        cases.append(("上料和卸料竞争", options, options[1]["finishedMs"] + 1500))
    for pair, (category, options, now) in enumerate(cases, 1):
        for reverse in (False, True):
            candidates = [
                a | {"candidateId": (["X7", "X3"][i - 1] if holdout else f"K{i}")}
                for i, a in enumerate(reversed(options) if reverse else options, 1)
            ]
            yield (
                pair,
                category,
                reverse,
                dict(
                    scene="S14",
                    agent=robot,
                    registrationOrder=scene.materials,
                    nowMs=now,
                    observation="R1 空手停稳，无在途承诺。各所需接口和资源可用，C2.place 空闲。",
                    evidenceRefs=["R1-state", "station-status"],
                    candidates=candidates,
                ),
            )


def evaluate(client, run, scene, skill, trial):
    pair, category, rev, data = trial
    ordered = scene.materials
    expected = min(
        data["candidates"],
        key=lambda c: (
            c["finishedMs"] is None,
            c["finishedMs"] or 0,
            ordered.index(c["args"]["material"]),
        ),
    )

    def validate(answer):
        err = validate_choice(
            answer, [c["candidateId"] for c in data["candidates"]], data["evidenceRefs"], ["PROPOSE"]
        )
        if err:
            return err
        if answer["candidateId"] != expected["candidateId"]:
            return "首答选错派工对象"
        return ""

    ctx = dict(run=run, scene="S14", agent="R1", stage="challenge", decision=f"{pair}-{int(rev)}")
    req = Request(
        client,
        skill,
        ctx,
        data,
        "本轮是 S14 共享机械臂下一次派工。根据机械臂技能及当前输入从两个候选中选一个。"
        "finishedMs 是完成时刻的毫秒读数，registrationOrder 是本单登记顺序。"
        "只返回 JSON，含 action 字段 PROPOSE、candidateId 字段（逐字填候选号）、"
        "evidenceRefs（从给定观测索引选择的非空数组）、reason（简短依据）。",
        validate,
        topic="decision-rules",
        limit=224,
        repairs=0,
    )
    answer = ask(req)
    return dict(
        pair=pair,
        category=category,
        reversed=rev,
        observation=data,
        model=answer,
        expected=expected["candidateId"],
        correct=answer["accepted"],
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exact", action="store_true")
    ap.add_argument("--holdout", action="store_true")
    args = ap.parse_args()
    run = "choice-S14-" + uuid.uuid4().hex[:10]
    folder = BASE / "runs" / run
    folder.mkdir()
    print(run, flush=True)
    scene = Scene("S14")
    tests = list(probes(scene, args.holdout))
    require(len(tests) == 24, "固定十二对")
    sk = load_skill("robot-arm")
    if args.exact:
        rule = (BASE / "tests/variants/S14-priority.md").read_text(encoding="utf8")
        sk = replace(
            sk,
            references=sk.references
            | {"decision-rules": sk.reference("decision-rules") + "\n\n" + rule},
        )
    client = Client(BASE / "runs", parallel=2)
    try:
        save(
            folder / "plan.json",
            dict(
                model=client.config.name,
                skill=sk.sha,
                count=len(tests),
                rule=digest(sk.reference("decision-rules")),
                cases=tests,
            ),
        )
        with ThreadPoolExecutor(max_workers=2) as pool:
            rows = list(pool.map(lambda case: evaluate(client, run, scene, sk, case), tests))
        correct = Counter(row["category"] for row in rows if row["correct"])
        total = Counter(row["category"] for row in rows)
        both = sum(rows[i]["correct"] and rows[i + 1]["correct"] for i in range(0, len(rows), 2))
        doc = dict(
            exact=args.exact,
            holdout=args.holdout,
            run=run,
            model=client.config.name,
            first=sum(correct.values()),
            total=len(rows),
            both=both,
            pairs=len(rows) // 2,
            score=correct,
            denominator=total,
            calls=call_summary(client.rows(run)),
            rows=rows,
        )
        save(folder / "challenge.json", doc)
        print("模型选择", doc["first"], "/", len(rows), "双序一致且正确", both, "/", len(rows) // 2)
        print(dict(correct), dict(total))
    finally:
        client.close()


if __name__ == "__main__":
    main()
