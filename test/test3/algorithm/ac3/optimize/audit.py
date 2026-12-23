"""Independent connections between tables, model requests, revisions and measured runs."""

from __future__ import annotations

from collections import Counter
import csv
import json
from ac3.core import LAB, require, read, sha
from ac3.datasets.inputs import POSITIVES
from ac3.datasets.transfer import TRANSFER
from .common import PREVIOUS, files, prior_json
from .patching import header
from .planning import decode, network, canonical


def rows(out, filename):
    with (out / "tables" / filename).open(encoding="utf-8-sig", newline="") as fp:
        return list(csv.DictReader(fp))


def baseline(get, digest, summary):
    archive = get("study/baseline.json")
    require(
        archive["directory"] == summary["baseline_hash"] == sha(archive["files"]), "Wrong base study"
    )
    require(archive["datasets"] == files(LAB / "dataset"), "Old dataset changed")
    require(archive["model_count"] == summary["calls"]["before"], "Wrong budget origin")
    version = read(PREVIOUS / "protocol.json")["runtime"]["engine"]
    require(version["engine"] == archive["worker"], "Different worker")
    for label in ("generation", "repair", "refinement", "typed", "alignment", "challenge"):
        lock = get("study/" + label + ".lock.json")
        require(lock["engine"] == version, "Engine mismatch")
        for name, value in lock["files"].items():
            require(digest["source/ac3/optimize/" + name] == value, "Phase source drift " + name)
    return version


def proof(get, digest, path, result):
    score = get(path + "/assessment.json")
    require(
        score["key"] == result["key"]
        and digest[path + "/process.py"] == score["source"] == result["source"]
        and score["complete"] == result["passed"],
        "Bad score chain " + path,
    )
    return score


def generation(out, summary, records, old, get, fixture, digest, physical, quick):
    g = summary["generation"]
    rules = {}
    counts = Counter()
    distinct = set()
    for r in records:
        s, t = r["case"], int(r["trial"])
        require(s in POSITIVES and t in (1, 2, 3), "Trial outside manifest")
        folder = f"study/generation/{s}"
        if s not in rules:
            x = fixture(s).inputs
            graph = network(x)
            code, tree, _ = decode(x, graph.default(), graph)
            rules[s] = sha(canonical(x, tree))
            path = folder + "/rules/01"
            result = get(path + "/result.json")
            proof(get, digest, path, result)
            require(sha(code) == result["source"], "Unreproducible non-model control")
            counts["rules"] += int(result["passed"])
        first = prior_json(old, f"generation/{s}/M/{t:02d}/assessment.json")["complete"]
        last = first or prior_json(old, f"generation/{s}/M/{t:02d}/repairs/R3/repair.json")["passed"]
        b0 = prior_json(old, f"generation/{s}/B0/01/initial.json")["source"]
        candidate = get(folder + f"/constrained/{t:02d}/result.json")
        isolated = get(folder + f"/raw/{t:02d}/result.json")
        require(candidate["call"] == isolated["call"] == int(r["call"]), "Different ablation input")
        for name, flag in dict(
            old_first=first,
            old_final=last,
            same_tree=candidate["normalized"] == rules[s],
            same_bytes_v1=candidate["source"] == b0,
            passed=candidate["passed"],
            raw_pass=isolated["passed"],
            projected=candidate["projected"],
            compiled=candidate["compiled"],
            assembled=candidate["assembled"],
        ).items():
            counts[name] += int(flag)
            require((r[name] == "True") == flag, "Inconsistent generation table " + name)
        distinct.add((s, candidate["source"]))
        if t == 1:
            require(
                sha(out / "programs" / s / "process.py") == candidate["source"], "Wrong printed program"
            )
    require(all(g[k] == v for k, v in counts.items()), "Incorrect generation totals")
    require(len(distinct) == g["unique"] == summary["repeat"]["n"], "Missing independent replay")
    matches = 0
    for s, key in distinct:
        path = f"study/repeat/{s}/{key}"
        r = get(path + "/result.json")
        original = get(f"study/generation/{s}/constrained/{r['trial']}/result.json")
        require(
            r["source"] == original["source"] == key and r["repeat_of"] == original["key"],
            "Invalid repeat",
        )
        proof(get, digest, path, r)
        if not quick:
            a, v = physical(r["repeat_of"])
            b, w = physical(r["key"])
            require(
                a["request"]["replicate"] == 31 and b["request"] == dict(a["request"], replicate=32),
                "Independent nominal request changed",
            )
            observed = dict(
                tree=a["program_hash"] == b["program_hash"],
                bundle=a["bundle"] == b["bundle"],
                frames=bool(v["frameHash"]) and v["frameHash"] == w["frameHash"],
                status=original["passed"] == r["passed"],
                ticks=original["ticks"] == r["ticks"],
            )
            require(observed == r["equal"], "Repeat metrics drifted")
        matches += int(all(r["equal"].values()))
    require(matches == summary["repeat"]["same"], "Repeat status drifted")
    require(get("study/generation/S06/block.json") == fixture("S06").inputs.blocked, "S06 changed")


def transfers(summary, get, fixture, digest):
    blocked = delivered = n = 0
    for case in TRANSFER:
        x = fixture(case).inputs
        for i in range(1, 2 if x.blocked else 4):
            path = f"study/transfer/{case}/{i}"
            r = get(path + "/result.json")
            require(r["input"] == sha(x.raw()), "Different transfer")
            if x.blocked:
                require(
                    r["status"] == "blocked" and r["causes"] == x.blocked and "source" not in r,
                    "Incorrect missing skill decision",
                )
                blocked += 1
                continue
            n += 1
            q = get(f"study/generation/{x.scene}/agent/{i:02d}/answer.json")
            require(q["n"] == r["original_call"], "Resampled transfer")
            graph = network(x)
            proposal = q["parsed"].copy()
            parts = [[k for k in group if k in graph.nodes] for group in proposal["waves"]]
            proposal["waves"] = [w for w in parts if w]
            text, _, _ = decode(x, proposal, graph)
            require(sha(text) == r["source"], "Wrong transferred program")
            proof(get, digest, path, r)
            delivered += r["passed"]
    t = summary["transfer"]
    require((blocked, n, delivered) == (t["blocked"], t["n"], t["passed"]), "Transfer rates changed")


def compare_alignment(folder, uid, initial, get, digest):
    root = f"{folder}/alignment/{uid}"
    record = get(root + "/result.json")
    typed = f"{folder}/typed/{uid}"
    t = get(typed + "/result.json")
    one = get(typed + "/1/result.json")
    require(
        record["first_digest"] == sha(one) and record["first"] == one["passed"],
        "Shared edit was changed",
    )
    require(record["initial"] == t["initial"] == initial, "Unpaired supplemental trial")
    last = typed + "/1" if record["first"] else root + "/2"
    final = get(last + "/result.json")
    require(record["passed"] == final["passed"] and record["key"] == final.get("key"), "Bad revision")
    if final.get("key"):
        proof(get, digest, last, final)
    if record["passed"]:
        require(digest[root + "/final.py"] == final["source"] == record["source"], "Final file mismatch")
    return record, t


def repair(out, summary, records, get, digest, old, z):
    originals = {
        r["id"]: r
        for row in old.read("study/natural.jsonl").splitlines()
        if (r := json.loads(row))["has_source"]
    }
    require(
        len(originals) == 163
        and set(originals) == {r["uid"] for r in records if r["kind"] in ("extension", "natural")},
        "Archived natural failures omitted",
    )
    for r in records:
        uid, kind = r["uid"], r["kind"]
        root = f"study/repair/{uid}"
        initial = r["initial"]
        if kind in ("extension", "natural"):
            old_row = originals[uid]
            require(
                old_row["input"] == initial and bool(old_row.get("selected")) == (kind == "natural"),
                "Changed natural cohort",
            )
        if kind == "double":
            require(not get(root + "/negative/assessment.json")["complete"], "Invalid mutated draft")
            history = get(root + "/single_edit_control.json")
            old_flag = bool(history and history[-1]["passed"])
        elif kind == "extension":
            local = get(f"study/legacy-local/{uid}/verdict.json")
            require(local["initial"] == initial, "Different original input")
            old_flag = local["passed"]
        else:
            local = prior_json(old, f"paired/{uid}/R3/repair.json")
            require(local["input"] == initial, "Unpaired R3 draft")
            old_flag = local["passed"]
        require(old_flag == (r["old_final"] == "True"), "Invalid baseline flag")
        joint = get(root + "/verdict.json")
        require(joint["passed"] == (r["joint_final"] == "True"), "Invalid joint outcome")
        path = root if kind == "double" else f"study/refinement/{uid}"
        main = get(path + "/verdict.json")
        require(
            main["passed"] == (r["passed"] == "True") and main["repair_type"] == r["repair_type"],
            "Main repair flag or type drift",
        )
        if main["passed"]:
            raw = z.read(root + "/initial.py").decode()
            revised = z.read(path + "/final.py").decode()
            require(header(raw) == header(revised), "Changed order header")
        if kind != "double":
            aligned, typed = compare_alignment("study", uid, initial, get, digest)
            require(
                aligned["passed"] == (r["aligned_pass"] == "True")
                and typed["passed"] == (r["extra_pass"] == "True"),
                "Additional outcome mismatch",
            )
    for stat in summary["repair"]:
        subset = [r for r in records if r["kind"] == stat["group"]]
        for k in (
            "old_first",
            "old_final",
            "joint_first",
            "joint_final",
            "first",
            "passed",
            "extra_initial",
            "extra_pass",
            "aligned_pass",
        ):
            if stat[k] is not None:
                require(stat[k] == sum(q[k] == "True" for q in subset), "Invalid repair rate " + k)
        for k, label in [("local", "local"), ("large", "large_change"), ("reflow", "reflow")]:
            require(
                stat[k] == sum(r["passed"] == "True" and r["repair_type"] == label for r in subset),
                "Edit scale drift",
            )
    rejected = [r for r in records if r["kind"] == "extension" and r["aligned_pass"] == "False"]
    listing = rows(out, "unresolved.csv")
    require(
        len(listing) == len(rejected) and {r["uid"] for r in listing} == {r["uid"] for r in rejected},
        "Missing residuals",
    )
    require(
        dict(Counter(r["last_status"] for r in listing)) == summary["remaining"], "Error totals changed"
    )
    for item in listing:
        uid = item["uid"]
        require(
            sha(out / "unresolved" / uid / "initial.py")
            == digest[f"study/repair/{uid}/initial.py"]
            == item["initial"],
            "Wrong unresolved source",
        )
        final = get(f"study/alignment/{uid}/2/result.json")
        if not final.get("changed"):
            final = get(f"study/typed/{uid}/1/result.json")
        require(
            final["status"] == item["last_status"] and (final.get("error") or "") == item["last_error"],
            "Wrong residual evidence",
        )
    failures = {
        r["case"] + "-" + r["trial"] for r in rows(out, "generation.csv") if r["raw_pass"] == "False"
    }
    challenge = rows(out, "raw-recovery.csv")
    require(
        failures == {r["uid"] for r in challenge} and len(challenge) == summary["recovery"]["n"],
        "Unprojected failures omitted",
    )
    for r in challenge:
        s, t = r["case"], int(r["trial"])
        key = digest[f"study/generation/{s}/raw/{t:02d}/process.py"]
        require(
            r["initial"] == key == digest[f"study/challenge/repair/{r['uid']}/initial.py"],
            "Challenge baseline mismatch",
        )
        a, b = compare_alignment("study/challenge", r["uid"], key, get, digest)
        require(
            (r["passed"] == "True") == a["passed"] and (r["typed"] == "True") == b["passed"],
            "Invalid challenge grade",
        )
    require(
        sum(r["passed"] == "True" for r in challenge) == summary["recovery"]["passed"], "Recovery totals"
    )
