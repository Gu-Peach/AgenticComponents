"""Publish a redacted, self-contained result ledger. Read only existing platform runs."""

from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import argparse
import csv
import io
import re
import json
import shutil
import statistics
from algorithms.contracts import APPS, PUBLIC, read, save, require, digest
from algorithms.verification.assess import audit
from algorithms.verification.coverage import publish_tree_views
from algorithms.verification.requests import verify_requests
from algorithms.generation.schedule import explain
from algorithms.benchmark import inputs

OUTPUT = APPS / "docs/development-plans/evidence/017"
DATA = APPS / ".agentic"
FILES = (
    "input.json",
    "snapshot.json",
    "model-calls.json",
    "observation/scene.json",
    "observation/id-map.json",
    "observation/top.png",
    "observation/oblique.png",
    "tasks.json",
    "sag.json",
    "proposal.json",
    "control-proposal.json",
    "stage1/steps.json",
    "stage1/status.json",
    "stage1/execution.json",
    "stage1/validation.json",
    "problem.json",
    "points.json",
    "trajectory.json",
    "request.json",
    "process.py",
    "task-spec.json",
    "program.st",
    "node-map.json",
    "ports.json",
    "binding-map.json",
    "schedule.json",
    "call-map.json",
    "compiled.json",
    "tree.json",
    "run.json",
    "events.jsonl",
    "acceptance.json",
    "audit.json",
    "result.json",
    "lineage.json",
    "scene.bundle.json",
    "runtime.jsonl",
    "original/result.json",
    "original/schedule.json",
    "original/call-map.json",
    "original/acceptance.json",
    "original/audit.json",
)


def case_row(provider, root, key, name):
    folder = root / key
    result = read(folder / "result.json")
    p = result.get("points", {})
    proposal = result.get("proposal", {})
    calls = result.get("modelCalls", [])
    rejection = proposal.get("reason", "")
    planned = result.get("steps", [])
    error = result.get("error", {})
    row = {
        "model": (calls[0].get("returnedModel") or calls[0]["model"]) if calls else provider,
        "provider": provider,
        "scene": key,
        "name": name,
        "steps": len(planned),
        "points": len(p.get("points", [])),
        "segments": len(p.get("segments", [])),
        "requests": len(calls),
        "tokens": sum(c.get("usage", {}).get("total_tokens") or 0 for c in calls),
        "apiSeconds": round(sum(c["seconds"] for c in calls), 3),
        "duration": result["duration_s"],
        "firstPass": proposal.get("valid"),
        "note": rejection or result.get("controlProposal", {}).get("reason") or error.get("message", ""),
        "controlPass": result.get("controlProposal", {}).get("valid"),
        "inputHashes": [call["inputHash"] for call in calls],
        "outcome": result["status"],
        "ticks": None,
        "delivered": None,
        "unit": None,
        "programHash": result.get("program", {}).get("hash"),
        "planHash": p.get("candidate_sha256"),
        "verified": False,
    }
    if key == "S06":
        ok = (
            error.get("code") == "TARGET_UNREACHABLE"
            and error.get("material") == "M04"
            and error["stage"] == "points"
            and "program" not in result
            and not (folder / "acceptance.json").exists()
            and not (folder / "process.py").exists()
        )
        row.update(verified=ok, outcome="blocked" if ok else "failed")
    elif (folder / "acceptance.json").is_file():
        report = audit(folder)
        run = read(folder / "acceptance.json")
        row.update(
            terminalEvents=run.get("telemetry", {}).get("events"),
            calls=len(read(folder / "call-map.json")),
            stStates=len(read(folder / "node-map.json")["states"]),
        )
        row.update(
            verified=True,
            outcome="delivered",
            ticks=report["ticks"],
            delivered=report["delivered"],
            unit=report["unit"],
            audit=report["checks"],
            runId=report["runId"],
        )
    elif not error:
        row["outcome"] = "unverified"
    else:
        row["outcome"] = "failed"
    return row


def export_workcells(cases, provider_root):
    directory = DATA / "evidence" / "scenes"
    if not all((directory / (c["id"] + ".scene.json")).is_file() for c in cases):
        return False
    with ZipFile(OUTPUT / "workcells.zip", "w", ZIP_DEFLATED) as archive:
        archive.writestr(
            "README.txt",
            (
                "在本项目工作台中通过「文件 → 导入项目 JSON / 场景 JSON」选择一个 .scene.json 文件。\n"
                "各场景包含 GLB 索引、订单、设备和布局，工作台从同一版本的本地目录加载已校验模型。请先在 apps 下运行 npm run build 或 npm run dev。\n"
                "导入后点「订单」重新规划。每个目录的 example 中保存本次测试的独立工艺、点表和回执，供离线对照。\n"
                "直接在工作台左下单击 W01–W05 也可加载发布版。\n"
                "W02、W03、W05 还附有 alternate-order.json。选中相应工位，在右栏使用「导入订单」即可替换原订单。\n"
            ).encode("utf-8-sig"),
        )
        for case in cases:
            key = case["id"]
            doc = directory / (key + ".scene.json")
            data = read(doc)
            require(
                data["format"] == "agentic-scene/1"
                and data["sceneId"] == key
                and not data["artifacts"]
                and data["sampleOrder"]["instruction"] == case["order"],
                "SCENE",
                "导出现场和订单不一致 " + key,
            )
            archive.write(doc, key + "/" + doc.name)
            archive.write(APPS / "workcells" / (key + ".json"), key + "/recipe.json")
            extra = DATA / "evaluation/orders-v1/local" / key
            if (extra / "audit.json").exists():
                order = read(extra / "input.json")["order"]
                require(
                    read(extra / "audit.json")["status"] == "passed"
                    and read(extra / "result.json")["sceneId"] == key,
                    "SCENE",
                    "复测订单与工位不符",
                )
                archive.writestr(
                    key + "/alternate-order.json",
                    json.dumps({"instruction": order}, ensure_ascii=False, indent=2).encode(),
                )
                for docname in (
                    "process.py",
                    "task-spec.json",
                    "points.json",
                    "acceptance.json",
                    "audit.json",
                ):
                    archive.write(extra / docname, key + "/alternate/" + docname)
            src = provider_root / key
            if (src / "audit.json").exists():
                for file in (
                    "tasks.json",
                    "points.json",
                    "trajectory.json",
                    "process.py",
                    "call-map.json",
                    "program.st",
                    "task-spec.json",
                    "audit.json",
                    "acceptance.json",
                ):
                    archive.write(src / file, key + "/example/" + file)
    return True


def web_evidence(cases, shots):
    checks = {}
    collected = DATA / "evidence"
    with ZipFile(OUTPUT / "browser-evidence.zip", "w", ZIP_DEFLATED) as archive:
        for case in cases:
            if "web" not in case:
                continue
            web = case["web"]
            key = case["id"]
            require(re.fullmatch("[0-9a-f-]{36}", web["jobId"]), "WEB", "任务标识不合法")
            work = DATA / "jobs" / web["jobId"]
            source = work / "runtime.jsonl"
            rows = [json.loads(line) for line in source.read_bytes().splitlines()]
            events = [row for row in rows if row["runId"] == web["last"]["runId"]]
            require(
                len(events) == len({e["eventId"] for e in events}) == web["events"]
                and [e["seq"] for e in events] == list(range(1, len(events) + 1))
                and all(
                    e["programHash"] == web["source"] and e["sceneId"] == key and e["jobId"] == web["jobId"]
                    for e in events
                )
                and events[-1]["eventId"] == web["last"]["eventId"]
                and sum(e["type"] == "delivery" for e in events) == web["deliveries"],
                "WEB",
                "运行事件有重复、缺失或不属于当前程序 " + key,
            )
            require(
                digest((work / "process.py").read_bytes()) == web["source"]
                and read(work / "points.json")["candidate_sha256"] == web["plan"],
                "WEB",
                "网页程序或点表已变化 " + key,
            )
            archive.write(source, key + "/runtime.jsonl")
            for f in (
                "input.json",
                "snapshot.json",
                "process.py",
                "points.json",
                "compiled.json",
                "task-spec.json",
                "program.st",
                "node-map.json",
                "events.jsonl",
            ):
                archive.write(work / f, key + "/" + f)
            archive.write(collected / (key + "-web.json"), key + "/summary.json")
        for src in collected.glob("*.json"):
            if not src.name.startswith(
                (
                    "s08-",
                    "s01-",
                    "contrast",
                    "terminal-latency",
                    "generated-feedback",
                    "alternate-orders",
                    "isolation",
                    "suite",
                    "st-coverage",
                    "before",
                    "adjustments",
                )
            ):
                continue
            archive.write(src, "measurements/" + src.name)
            shutil.copyfile(src, OUTPUT / src.name)
            checks[src.stem] = read(src)
    return checks


def paired_requests(groups, folders):
    """Compare the same roles and messages. A rejected proposal remains a measured result."""
    if not {"llm", "dashscope"} <= groups.keys():
        return [], []
    cases, calls = [], []
    right = {row["scene"]: row for row in groups["dashscope"]["rows"]}
    for left in groups["llm"]["rows"]:
        key = left["scene"]
        other = right.get(key)
        if other is None:
            continue
        a, b = [read(folders[p][key] / "result.json") for p in ("llm", "dashscope")]
        expected = ["routes"]
        if read(folders["llm"][key] / "input.json")["controlCall"]:
            expected.append("control")
        same = (
            a["orderHash"] == b["orderHash"]
            and a["snapshotHash"] == b["snapshotHash"]
            and all([r["role"] for r in result["modelCalls"]] == expected for result in (a, b))
        )
        for role in expected:
            x, y = [next((r for r in result["modelCalls"] if r["role"] == role), None) for result in (a, b)]
            if not (x and y and x["ok"] and y["ok"] and x["inputHash"] == y["inputHash"]):
                same = False
                continue
            decision = "firstPass" if role == "routes" else "controlPass"
            calls.append(
                {
                    "scene": key,
                    "role": role,
                    "inputHash": x["inputHash"],
                    "llm": left[decision],
                    "dashscope": other[decision],
                    "llmSeconds": x["seconds"],
                    "dashscopeSeconds": y["seconds"],
                    "llmRequest": x["request"],
                    "dashscopeRequest": y["request"],
                }
            )
        cases.append(
            {
                "scene": key,
                "inputMatch": same,
                "llm": left["firstPass"],
                "dashscope": other["firstPass"],
                "sameGeometry": bool(
                    a.get("points")
                    and b.get("points")
                    and all(a["points"][k] == b["points"][k] for k in ("points", "segments"))
                ),
                "sameTree": bool(
                    a.get("compiled")
                    and b.get("compiled")
                    and a["compiled"]["treeHash"] == b["compiled"]["treeHash"]
                ),
                "sameResult": bool(
                    left["verified"]
                    and other["verified"]
                    and all(left.get(k) == other.get(k) for k in ("outcome", "delivered", "unit", "ticks"))
                ),
            }
        )
    return cases, calls


def publish(model_runs, corrections=None, replay=None, dashscope_previous=None):
    corrections = corrections or {}
    replay = replay or {}
    OUTPUT.mkdir(exist_ok=True, parents=True)
    shots = OUTPUT / "screens"
    shots.mkdir(exist_ok=True)
    selected = inputs()
    cases = []
    names = {row["id"]: row["name"] for row in read(PUBLIC / "scene/index.json")["entries"]}
    names.update({k: v[0]["name"] for k, v in selected.items() if k not in names})
    for key, (snapshot, order) in selected.items():
        if not key.startswith("W"):
            continue
        case = read(APPS / "workcells" / (key + ".json"))
        web = DATA / "evidence" / (key + "-web.json")
        if web.is_file():
            record = read(web)
            require(
                not record["errors"]
                and record["last"]["type"] == "accept"
                and record["last"]["level"] == "info",
                "WEB",
                "现场回执未通过 " + key,
            )
            case["web"] = record
        for stage in ["assembly", "plan", "running", "accepted"]:
            src = DATA / "evidence" / (key + "-" + stage + ".png")
            if src.exists():
                shutil.copyfile(src, shots / src.name)
        cases.append(case)
    for f in (DATA / "evidence").glob("*.png"):
        if not f.name.startswith("W") and f.name.startswith(
            ("s01-", "s08-", "empty-", "tree-", "st-", "before-")
        ):
            shutil.copyfile(f, shots / f.name)
    measurements = web_evidence(cases, shots)
    feedback = measurements.get("generated-feedback", {}).get("rows", [])
    if feedback:
        require(
            len(feedback) == len({(r["id"], r["variant"]) for r in feedback}) == 12
            and len({r["runId"] for r in feedback}) == 12
            and all(r["passed"] for r in feedback),
            "STUDY",
            "生成版故障验证有遗漏或失败",
        )
        for sid in ("S08", "W02"):
            frozen = {(r["source"], r["points"], r["task"]) for r in feedback if r["id"] == sid}
            require(len(frozen) == 1, "STUDY", "跨工况更换了程序、点表或任务书 " + sid)
    references = publish_tree_views(OUTPUT)
    measurements["st-coverage"] = references
    summary = {}
    by_provider = {}
    for provider, label in model_runs.items():
        base = DATA / "evaluation" / label / provider
        rows = []
        original = []
        folders = {}
        by_provider[provider] = folders
        previous = {}
        if provider == "dashscope" and dashscope_previous and label != dashscope_previous:
            prior = DATA / "evaluation" / dashscope_previous / provider
            for key in selected:
                if (prior / key / "result.json").is_file():
                    original.append(
                        {**case_row(provider, prior, key, names[key]), "label": dashscope_previous}
                    )
                    previous[key] = prior / key
        amendments = corrections.get(provider, {})
        for key in selected:
            if not (base / key / "result.json").is_file():
                continue
            current = amendments.get(key, label)
            root = DATA / "evaluation" / current / provider
            if current != label:
                previous[key] = base / key
                before = case_row(provider, base, key, names[key])
                original.append({**before, "label": label})
                require(
                    read(base / key / "input.json") == read(root / key / "input.json"),
                    "REPORT",
                    "复测的场景或订单输入不同 " + key,
                )
            if provider in replay:
                verified = DATA / "evaluation" / replay[provider] / provider
                lineage = read(verified / key / "lineage.json")
                require(
                    lineage["originalLabel"] == current
                    and read(root / key / "input.json") == read(verified / key / "input.json")
                    and read(root / key / "model-calls.json") == read(verified / key / "model-calls.json"),
                    "REPORT",
                    "复核记录不属于指定模型实测 " + key,
                )
                root = verified
            folders[key] = root / key
            row = case_row(provider, root, key, names[key])
            rows.append({**row, "label": current})
        if not rows:
            continue
        valid = [r for r in rows if r["firstPass"] is not None]
        calls = (
            [item for r in rows for item in read(folders[r["scene"]] / "model-calls.json")]
            if provider != "local"
            else []
        )
        usage = sorted((DATA / "usage" / provider).glob("*.json"))
        require(len(usage) <= 40, "BUDGET", "请求预算超出")
        summary[provider] = {
            "model": rows[0]["model"],
            "firstAccepted": sum(r["firstPass"] for r in valid),
            "proposals": len(valid),
            "controlAccepted": sum(r["controlPass"] is True for r in valid),
            "controls": sum(r["controlPass"] is not None for r in valid),
            "verified": sum(r["verified"] for r in rows),
            "delivered": sum(r["outcome"] == "delivered" for r in rows),
            "stopped": sum(r["outcome"] == "blocked" and r["verified"] for r in rows),
            "calls": len(calls),
            "terminalEvents": sum(row.get("terminalEvents") or 0 for row in rows),
            "used": len(usage),
            "seconds": round(sum(r["apiSeconds"] for r in rows), 3),
            "medianSeconds": round(statistics.median(c["seconds"] for c in calls), 3) if calls else None,
            "tokens": sum(r["tokens"] for r in rows),
            "rows": rows,
            "superseded": original,
            "allRunTokens": sum(r["tokens"] for r in rows + original),
            "allRunSeconds": round(sum(r["apiSeconds"] for r in rows + original), 3),
        }
        with ZipFile(OUTPUT / (provider + "-evidence.zip"), "w", ZIP_DEFLATED, compresslevel=7) as archive:
            for row in rows:
                key = row["scene"]
                if provider != "local" and row["firstPass"] is not None:
                    traced = verify_requests(folders[key])
                    row["reviewedCalls"] = len(traced)
                    if row["outcome"] == "delivered":
                        folder = folders[key]
                        dispatch = explain(
                            read(folder / "tree.json")["body"],
                            read(folder / "call-map.json"),
                            read(folder / "schedule.json")["proposal"],
                        )
                        archive.writestr(
                            key + "/dispatch-review.json",
                            json.dumps(dispatch, ensure_ascii=False, indent=2).encode(),
                        )
                    archive.writestr(
                        key + "/request-review.json",
                        json.dumps(traced, ensure_ascii=False, indent=2).encode(),
                    )
                for filename in FILES:
                    file = folders[key] / filename
                    if file.is_file():
                        archive.write(file, key + "/" + filename)
                    if key in previous:
                        old = previous[key] / filename
                        if old.is_file():
                            archive.write(old, "superseded/" + key + "/" + filename)
            for file in sorted((APPS / "workcells").glob("W*.json")):
                archive.write(file, "workcells/" + file.name)
        stream = io.StringIO()
        csv_out = csv.writer(stream)
        fields = [k for k in rows[0] if k not in ("inputHashes", "audit", "runId")]
        csv_out.writerow(fields)
        for row in rows:
            csv_out.writerow([row.get(f) for f in fields])
        save(OUTPUT / (provider + "-cases.csv"), stream.getvalue().encode("utf-8-sig"))
    pair, comparisons = paired_requests(summary, by_provider)
    if comparisons:
        stream = io.StringIO()
        writer = csv.DictWriter(stream, fieldnames=list(comparisons[0]))
        writer.writeheader()
        writer.writerows(comparisons)
        save(OUTPUT / "paired-requests.csv", stream.getvalue().encode("utf-8-sig"))
    primary = replay.get("llm", model_runs.get("llm", "run1"))
    portable = export_workcells(cases, DATA / "evaluation" / primary / "llm")
    data = {
        "portable": portable,
        "schema": "workbench-evaluation/1",
        "models": summary,
        "cases": cases,
        "pairs": pair,
        "pairedRequests": comparisons,
        "scope": list(selected.keys()),
        "measurements": list(measurements),
        "alternates": measurements.get("alternate-orders", []),
        "before": len(measurements.get("before", {}).get("shots", [])) == 6,
        "timing": [
            {
                "delay": g["delay"],
                "p95": round(g["p95"], 1),
                "count": g["sampleCount"],
                "trials": sum(r["status"] == "failed" for r in g["rows"]),
                "first": round(max(r.get("latency") or 0 for r in g["rows"]), 1),
            }
            for g in measurements.get("s08-clock", {}).get("groups", [])
            if "p95" in g
        ],
    }
    save(OUTPUT / "report.json", data)
    template = (APPS / "algorithms/resources/report.html").read_text("utf8")
    save(
        OUTPUT / "index.html",
        template.replace("%%DATA%%", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")).encode(),
    )
    for name, group in summary.items():
        print(name, {k: v for k, v in group.items() if k not in ("rows", "superseded")})
    print("Paired inputs", len(pair), "identical", sum(r["inputMatch"] for r in pair))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dashscope", default="run1")
    parser.add_argument(
        "--dashscope-previous", help="Preserve an earlier attempt outside the paired comparison"
    )
    parser.add_argument("--llm", default="run1")
    parser.add_argument(
        "--llm-recheck", help="Corrected S01/W05 IDs, S10 batch unit and S16 buffer assignments"
    )
    parser.add_argument("--llm-replay", help="Offline mapping verification and fresh physical reruns")
    args = parser.parse_args()
    for label in (args.dashscope, args.dashscope_previous, args.llm, args.llm_recheck, args.llm_replay):
        require(not label or re.fullmatch(r"[a-zA-Z0-9_-]{1,36}", label), "ID", "运行标签不合法")
    rerun = (
        {"llm": {key: args.llm_recheck for key in ("S01", "S10", "W05", "S16")}} if args.llm_recheck else {}
    )
    publish(
        {"llm": args.llm, "dashscope": args.dashscope},
        rerun,
        {"llm": args.llm_replay} if args.llm_replay else {},
        args.dashscope_previous,
    )


if __name__ == "__main__":
    main()
