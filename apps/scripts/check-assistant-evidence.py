"""Offline consistency check for a 018 evidence bundle. Uses only Python's standard library.

    python -B scripts/check-assistant-evidence.py <path-to-evidence.zip>

Reads records without extracting or executing programs. To rerun the simulation,
see apps/docs/workbench-assistant.md.
"""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile


def verify(value, message):
    if not value:
        raise ValueError(message)


def check(path):
    with ZipFile(path) as archive:
        def read(name):
            return json.loads(archive.read(name))

        def lines(name):
            return [json.loads(x) for x in archive.read(name).splitlines() if x]

        def sha(name):
            return hashlib.sha256(archive.read(name)).hexdigest()

        checksums = read("sha256.json")
        names = archive.namelist()
        verify(len(set(names)) == len(names), "duplicate entries")
        verify(set(names) == set(checksums) | {"sha256.json"}, "incomplete manifest")
        for name, expected in checksums.items():
            verify(sha(name) == expected, name + " checksum mismatch")

        manifest = read("manifest.json")
        summary = read("summary.json")
        attempts = lines("model-requests.jsonl")
        ids = {r["attemptId"] for r in attempts}
        verify(len(ids) == len(attempts) == summary["overall"]["calls"], "model call count")
        verify(all(r["provider"] == summary["provider"] and r["model"] == summary["model"] and
                   r["suiteId"] == summary["suite"] and r["outcome"] != "pending" for r in attempts), "scope")
        cases = {r["caseId"]: r for r in read("cases.json")}
        verify(len(cases) == len(manifest["cases"]) == 25, "case inventory")
        counted = set()
        for trial in read("trials.json"):
            part = set(trial["ids"])
            verify(not (part & counted) and len(part) == trial["calls"], "duplicate billing")
            prefix = f"{trial['level']}/{trial['caseId']}/{trial['trialId']}/"
            if part:
                verify(part == {e["usage"]["attemptId"] for e in read(prefix + "events.json") if "usage" in e},
                       prefix + " usage events")
            counted.update(part)
        aux = {r["attemptId"] for r in attempts if r["caseId"].startswith("_")}
        verify(not (counted & aux) and counted | aux == ids, "unattributed requests")
        verify(sum(x["calls"] for x in summary["byLevel"].values()) + len(aux) == len(ids), "subtotals")
        totals = Counter()
        targets = set()
        for item in manifest["cases"]:
            key = item["caseId"]
            row, goal = cases[key], item["expected"]
            trial = row["trial"]
            prefix = f"release/{key}/{trial['trialId']}/"
            web = read(prefix + "web.json")
            proof = read(prefix + "verified.json")
            verify(web["buildId"] == summary["release"] and web["passed"] and not web["specialists"], key + " release")
            verify(0 < web["modelCalls"] == len(trial["ids"]), key + " no agent")
            verify(proof["outcome"] == goal["outcome"] == row["result"], key + " outcome")
            plan = read(prefix + "plan/result.json")
            verify(plan["provider"] == "local" and not plan["modelCalls"], key + " worker")
            if goal["outcome"] == "blocked":
                verify(key == "S06-N" and "program" not in plan and "runId" not in web, "invalid negative")
                verify(all(plan["error"][k] == goal[k] for k in ("stage", "code", "device", "reference", "material")), "block reason")
                verify("program_build" not in web["tools"] and "request_confirmation" not in web["tools"], "unexpected execution")
            else:
                targets.add(item["sceneId"])
                generated = prefix + "generation/"
                result = read(generated + "result.json")
                replay = read(prefix + "independent/acceptance.json")
                audit = read(prefix + "independent/audit.json")
                verify(result["parentJobId"] == plan["jobId"] and result["points"] == plan["points"], key + " handoff")
                verify(sha(generated+"process.py") == web["sourceHash"] == replay["sourceHash"] == result["compiled"]["hash"], key + " DSL")
                verify(sha(generated+"task-spec.json") == web["goalHash"] == replay["goalHash"], key + " goal")
                verify(result["points"]["candidate_sha256"] == web["pointsHash"] == replay["candidate"], key + " points")
                verify(replay["verified"] and not replay["resources"] and audit["status"]=="passed", key + " audit")
                verify(web["runId"] != replay["runId"] and web["tick"] == replay["ticks"], key + " independence")
                verify(audit["delivered"] == web["deliveries"] == goal["total"] and audit["unit"] == goal["unit"], key + " target")
                for name, run_id in [(generated,web["runId"]), (prefix+"independent/",replay["runId"])]:
                    logs = lines(name+"runtime.jsonl")
                    verify(all(e["runId"] == run_id and e["programHash"] == web["sourceHash"] for e in logs), key + " runtime identity")
                    verify(logs[-1]["type"]=="accept" and logs[-1]["level"]=="info", key + " terminal")
                    deliveries = [e["material"] for e in logs if e["type"]=="delivery"]
                    verify(len(set(deliveries)) == len(deliveries) == goal["total"], key + " delivered")
            totals[goal["outcome"]] += 1
        verify(len(targets)==24 and totals=={"verified":24,"blocked":1}, "release gate")
        print(f"{summary['release']} PASS | 24 deliveries, 1 expected block | {len(ids)} model requests | {len(checksums)} files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    check(parser.parse_args().archive)
