"""Audit the distributed experiment without keys, model access or an .agentic directory."""

from collections import Counter
import csv
import io
import json
import base64
from zipfile import ZipFile

from algorithms.contracts import digest, encode, require
from algorithms.harness.agents import decode
from .author import source_text
from .planning import grade
from .publish import OUT, MEDIA
from .measure import summary, perf
from .transport import PROVIDERS, IDS, CAP


def check_release(path=OUT):
    report = json.loads((path / "results.json").read_bytes())
    require([item["key"] for item in report["cases"]] == list(IDS), "CASES", "场景不完整")
    calls = {p: [] for p in PROVIDERS}
    pairs = {}
    run_ids = set()
    counts = Counter()

    def check(value, description):
        require(value, "VERIFY", description)

    with ZipFile(path / "evidence.zip") as archive:
        entries = archive.namelist()
        check(archive.testzip() is None and len(entries) == len(set(entries)), "压缩包 CRC 或重名")
        for filename in entries:
            check(
                not filename.startswith(("/", "\\"))
                and ".." not in filename.split("/")
                and ".env" not in filename,
                "归档路径",
            )
            if not filename.endswith(".png"):
                check(not MEDIA.search(archive.read(filename)), "凭据样式数据")
        for name in ("results.json", "scenes.csv", "requests.csv"):
            check(archive.read(name) == (path / name).read_bytes(), name)

        def get(filename):
            return json.loads(archive.read(filename))

        def receipt(base, expected_hash, goal, delivered):
            source = archive.read(base + "process.py.txt")
            result = get(base + "result.json")
            compiled = get(base + "compiled.json")
            check(
                digest(source) == expected_hash == compiled["hash"] == result["program"]["hash"],
                "源码身份 " + base,
            )
            check(digest(get(base + "tree.json")) == compiled["treeHash"], "编译树 " + base)
            check(digest(get(base + "task-spec.json")) == goal == compiled["goalHash"], "独立任务书 " + base)
            if compiled.get("bundleHash"):
                check(
                    digest(archive.read(base + "scene.bundle.json")) == compiled["bundleHash"],
                    "仿真包 " + base,
                )
            r = get(base + "acceptance.json")
            verdict = get(base + "verdict.json")
            check(verdict["delivered"] == delivered and verdict["status"] == r["status"], "判定结果 " + base)
            if r.get("runId"):
                check(r["runId"] not in run_ids and r["sourceHash"] == expected_hash, "独立会话 " + base)
                run_ids.add(r["runId"])
                events = [json.loads(t) for t in archive.read(base + "runtime.jsonl").splitlines()]
                check(
                    all(
                        t["seq"] == n and t["runId"] == r["runId"] and t["programHash"] == expected_hash
                        for n, t in enumerate(events, 1)
                    ),
                    "事件顺序或版本 " + base,
                )
                check(
                    len(events) == r["telemetry"]["events"] == len({e["eventId"] for e in events}),
                    "事件漏记或重复 " + base,
                )
            if delivered:
                audit = get(base + "audit.json")
                check(
                    r["verified"]
                    and r["status"] == "succeeded"
                    and not r["resources"]
                    and r["goalHash"] == goal,
                    "交付条件 " + base,
                )
                check(
                    audit["runId"] == r["runId"]
                    and audit["delivered"]
                    == r["telemetry"]["delivered"]
                    == r["telemetry"]["total"]
                    == sum(e["type"] == "delivery" for e in events),
                    "交付事件 " + base,
                )

        for item in report["cases"]:
            key = item["key"]
            ref = "shared/" + key + "/"
            for stem, identity in get(ref + "ready.json")["documents"].items():
                check(identity == digest(get(ref + stem + ".json")), "工单与输入摘要 " + key)
            plan = get(ref + "stage1/steps.json")
            truth = get(ref + "score-key.json")
            goal = digest(get(ref + "task-spec.json")) if key != "S06" else None
            for p in PROVIDERS:
                for c in item[p]["calls"]:
                    role, n = c["stage"], c["attempt"]
                    base = f"{p}/{key}/{role}/{n}/"
                    record = get(base + "call.json")
                    book = get(f"ledger/{p}/{c['number']:03}.json")
                    check(
                        c == record
                        and c["provider"] == p
                        and book["scene"] == key
                        and book["stage"] == role
                        and book["attempt"] == n,
                        "模型记录 " + base,
                    )
                    q = get(base + "request.json")
                    content = [{"type": "text", "text": encode(q["query"]).decode()}]
                    for picture in q["images"]:
                        raw = archive.read(ref + "observation/" + picture["name"])
                        check(digest(raw) == picture["sha256"], "图像 " + base)
                        content.append(
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
                                },
                            }
                        )
                    h = digest(
                        [{"role": "system", "content": q["system"]}, {"role": "user", "content": content}]
                    )
                    check(h == c["inputHash"] and digest(q["settings"]) == c["settingsHash"], "输入 " + base)
                    if not n:
                        pairs.setdefault((key, role), []).append((h, c["settingsHash"]))
                    if c["ok"]:
                        raw = archive.read(base + "response.txt")
                        check(digest(raw) == c["outputHash"], "输出 " + base)
                        if role == "plan":
                            check(
                                all(
                                    "after" not in op and "requires" not in op
                                    for op in q["query"]["operations"]
                                ),
                                "规划输入泄露",
                            )
                            answer = decode(raw.decode())
                            check(
                                answer == get(base + "answer.json")
                                and digest(grade(answer, plan, truth)) == digest(get(base + "score.json")),
                                "规划复核 " + base,
                            )
                        else:
                            step = item[p]["programs"][n]
                            folder = f"dsl-{n}/{p}/{key}/"
                            check(
                                step["sourceHash"]
                                == digest(source_text(raw.decode()).encode())
                                == digest(archive.read(folder + "process.py.txt")),
                                "程序被替换 " + base,
                            )
                            check(
                                get(base + "score.json")["compiled"] == step["compiled"], "编译判定 " + base
                            )
                            if step["compiled"]:
                                receipt(folder, step["sourceHash"], goal, step["delivered"])
                                counts["compiled"] += 1
                            else:
                                check(folder + "acceptance.json" not in entries, "未编译程序有回执")
                    calls[p].append(c)
                product = item[p]["assisted"]
                folder = f"assisted/{p}/{key}/"
                if key == "S06":
                    check(
                        product["error"]["material"] == "M04"
                        and product["error"]["available_m"] < product["error"]["required_m"]
                        and not item[p]["programs"]
                        and folder + "process.py.txt" not in entries,
                        "S06 阻断",
                    )
                else:
                    receipt(folder, product["sourceHash"], goal, product["delivered"])
                    counts["platform"] += 1
        for r in report["probes"]:
            base = f"diagnostic/{r['test']}/{r['provider']}/{r['scene']}/"
            check(not r["scored"] and get(base + "probe.json") == r, "排错组边界")
            receipt(
                base,
                r["changed"],
                digest(get("shared/" + r["scene"] + "/task-spec.json")),
                r["result"]["delivered"],
            )
            counts["probes"] += 1
        for p in PROVIDERS:
            records = calls[p]
            check(
                len(records) <= CAP
                and sorted(c["number"] for c in records) == list(range(1, len(records) + 1)),
                "预算与序号",
            )
            check(all((c["number"] <= 47) == (c["attempt"] == 0) for c in records), "首轮与修复顺序")
            check(perf(records) == report["providers"][p]["usage"], "耗时和用量")
            for j in (0, 1):
                check(summary(report["cases"], p, j) == report["providers"][p]["groups"]["all"][j], "汇总")
            counts[p] = len(records)
    check(len(pairs) == 47 and all(len(v) == 2 and v[0] == v[1] for v in pairs.values()), "首轮配对")
    check(
        len(list(csv.DictReader(io.StringIO((path / "requests.csv").read_text("utf-8-sig")))))
        == sum(map(len, calls.values())),
        "导出行数",
    )
    return dict(counts, pairs=len(pairs), sessions=len(run_ids))


if __name__ == "__main__":
    print(check_release())
