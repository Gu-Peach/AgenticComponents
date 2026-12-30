"""Re-score saved requests, bindings, step transitions and message edges.

No request to a model, access to runtime credentials or code execution from the DSL
is needed to inspect a completed run.
"""

from __future__ import annotations

import json
import sqlite3
import zlib
from collections import Counter, defaultdict

from .model import digest, json_object
from .roles import roles as expected_roles
from .skills import catalog, schema


def rows_for(database, run=None):
    with sqlite3.connect(database) as db:
        db.row_factory = sqlite3.Row
        query = "SELECT * FROM calls" + (" WHERE run=?" if run else "") + " ORDER BY id"
        return [dict(x) for x in db.execute(query, (run,) if run else ())]


def ratio(good, total):
    return {"correct": good, "total": total, "percent": round(good * 100 / total, 3) if total else None}


def outcome(row):
    try:
        return json_object(row.get("response") or "")
    except (ValueError, TypeError):
        return {}


def first_answer(rows, stage):
    """An HTTP error is a request attempt, not a response from the model."""
    return next((r for r in rows if r["stage"] == stage and r["http"] == 200), None)


def call_summary(rows):
    # A turn denotes one graph/model round; a transport attempt denotes one HTTP request.
    groups = defaultdict(list)
    for r in rows:
        groups[(r["run"], r["decision"], r["stage"])].append(r)
    first_http = sum(rs[0]["verdict"] == "pass" for rs in groups.values())
    first = sum(
        next((r["verdict"] == "pass" for r in rs if r["http"] == 200), False) for rs in groups.values()
    )
    final = sum(rs[-1]["verdict"] == "pass" for rs in groups.values())
    return {
        "requests": len(rows),
        "decisions": len(groups),
        "http_200": sum(r["http"] == 200 for r in rows),
        "valid_json": sum(r["status"] == "ok" for r in rows),
        "valid_answers": sum(r["verdict"] == "pass" for r in rows),
        "transport_retries": sum(r["attempt"] > 1 for r in rows),
        "correction_calls": sum(
            max(0, sum(r["attempt"] == 1 for r in rs) - 1)
            for rs in groups.values()
            if rs[0]["stage"] != "reference"
        ),
        "input_tokens": sum(r["input_tokens"] or 0 for r in rows),
        "output_tokens": sum(r["output_tokens"] or 0 for r in rows),
        "no_usage": sum(r["input_tokens"] is None for r in rows),
        "first_http": ratio(first_http, len(groups)),
        "first": ratio(first, len(groups)),
        "final": ratio(final, len(groups)),
    }


def summarize_by(rows, column):
    groups = defaultdict(list)
    for r in rows:
        groups[r[column]].append(r)
    return {k: call_summary(v) for k, v in sorted(groups.items())}


def check_decision(record, tasks, scene, finish):
    answer = record["answer"]
    dev = record["device"]
    stage = record["stage"]
    if stage == "allocate":
        return (
            set(answer.get("roles", {})) == set(tasks)
            and answer.get("materialCount") == len(scene.materials)
            and answer.get("palletCount") == len(scene.pallets)
            and all(
                answer["roles"][d] == task["parameters"].get("roleCode", task["role"])
                for d, task in tasks.items()
            )
        )
    if stage == "accept":
        t = tasks.get(dev, {})
        return (
            answer.get("device") == dev
            and answer.get("action") == "TASK_ACCEPT"
            and answer.get("skill") == t.get("skill")
            and answer.get("taskId") == t.get("taskId")
            and t.get("instanceId") == dev
            and t.get("runId") == record["run"]
        )
    if stage == "review":
        return (
            answer.get("executed") == finish["executed"]
            and answer.get("deliveredRecords") == len(finish["delivered"])
            and answer.get("action") == ("ESCALATE" if finish["error"] else "AUDIT")
        )
    if not schema("protocols/decision.schema.json").is_valid(answer):
        return False
    if stage == "choose":
        if answer.get("evidenceRefs") != record["evidence"]:
            return False
        opts = record["options"]
        if record.get("hazard"):
            return answer["action"] == "ESCALATE" and answer["code"] == record["hazard"]
        if not opts:
            return answer["action"] == "WAIT" and not record["step"]
        return answer["action"] == "PROPOSE" and opts.get(answer["candidateId"]) == record["step"]
    if stage == "notify":
        return (
            answer["action"] == "NOTIFY"
            and answer["messageType"] == "ACTION_COMPLETED"
            and answer["to"] == record["targets"][0]
        )
    return False


def evidence_metrics(scene, plan, final, events, info, database):
    """Link each logged response back to a real request and its actual outcome."""
    rows = rows_for(database, info["run"])
    calls = {r["id"]: r for r in rows}
    skills = catalog()
    scores = defaultdict(Counter)
    bad = []

    def score(name, ok, ref):
        scores[name]["total"] += 1
        scores[name]["correct"] += int(bool(ok))
        if not ok and len(bad) < 25:
            bad.append({"stage": name, "ref": ref})

    def at_end(s):
        return {k: ratio(m["correct"], m["total"]) for k, m in sorted(s.items())}

    tasks = {r["recipient"]: r["task"] for r in events if r["kind"] == "TASK_ASSIGN"}
    labels = expected_roles(scene, plan)
    if any("roleCode" in t["parameters"] for t in tasks.values()):
        for actor, label in labels.items():
            score(
                "role_semantics",
                tasks.get(actor, {}).get("parameters", {}).get("roleCode") == label,
                actor,
            )
    roles = {name for name, t in scene.types.items() if t != "workpiece"} | {"Supervisor"}
    finish = {"executed": info["executed"], "error": info.get("error"), "delivered": final["delivered"]}
    latest = {}
    proposals = {}
    notices = {}
    started = {}
    receipts = {}
    acked = set()
    sent = {}
    locks = {}
    active = {}
    by_role = set()
    phases = {}
    confirmed = set()
    seen_calls = set()
    step_types = Counter()
    inputs = {}
    with sqlite3.connect(database) as conn:
        for row in rows:
            # Check injection from exact request bodies, not just the reported skill filename.
            blob = conn.execute("SELECT data FROM inputs WHERE sha=?", (row["context_sha"],)).fetchone()
            expected = (
                "supervisor"
                if row["agent"] == "Supervisor"
                else scene.types.get(row["agent"], "").replace("_", "-")
            )
            sk = skills.get(expected)
            raw = zlib.decompress(blob[0]).decode() if blob else ""
            payload = json.loads(raw) if raw else {}
            messages = payload.get("messages", [])
            valid = (
                sk
                and row["skill"] == sk.name
                and row["skill_sha"] == sk.sha
                and digest(raw) == row["context_sha"]
                and messages
                and sk.content in messages[0]["content"]
                and row["model"] == info["model"] == payload.get("model")
            )
            score("skill_context", valid, row["id"])
            if row["verdict"] == "pass":
                score(
                    "model_identity",
                    row["model"] == row["response_model"] and bool(row["provider_id"]),
                    row["id"],
                )
            if row["verdict"] == "pass" and valid:
                # The full business input is the second line of the first user message.
                data = json.loads(messages[1]["content"].splitlines()[1])
                inputs[row["id"]] = (data, messages[0]["content"])
    history = defaultdict(list)
    for e in events:
        kind = e["kind"]
        dev = e["device"]
        key = e.get("step")
        stamp = e["seq"]
        if kind == "STATE":
            phases[dev] = e["state"]
        elif kind == "MODEL":
            ids = e["callIds"]
            last = calls.get(ids[-1], {}) if ids else {}
            valid = (
                ids
                and last
                and last.get("verdict") == "pass"
                and last["agent"] == dev
                and last["decision"] == e["decision"]
                and last["skill_sha"] == e["skillHash"]
                and outcome(last) == e["answer"]
                and last["stage"] == e["stage"]
                and not seen_calls.intersection(ids)
                and check_decision(e, tasks, scene, finish)
            )
            score("model_" + e["stage"], valid, stamp)
            incoming, prompt = inputs.get(ids[-1], ({}, "")) if ids else ({}, "")
            if e["stage"] == "allocate":
                for target, entry in incoming.get("devices", {}).items():
                    if "applicable" in entry:
                        count = len(entry["applicable"])
                        step_types["role_single" if count == 1 else "role_multiple"] += 1
                        score(
                            "role_scope",
                            count > 0 and e["answer"]["roles"].get(target) in entry["applicable"],
                            target,
                        )
            if "dispatchPolicy" in incoming:
                score(
                    "dispatch_policy",
                    incoming["dispatchPolicy"] == skills["robot-arm"].reference("s14-priority"),
                    stamp,
                )
            for ref in e["references"]:
                body = skills[e["skill"]].reference(ref["topic"])
                score("reference_context", ref["sha"] == digest(body) and body in prompt, stamp)
            seen_calls.update(ids)
            if valid:
                by_role.add(dev)
            if e["stage"] == "choose":
                obs, mem = incoming.get("observation", {}), incoming.get("memory", {})
                scope = dict(sceneInstanceId=scene.id, runId=info["run"], instanceId=dev, planVersion=1)
                score(
                    "observation_binding",
                    all(obs.get(k) == v for k, v in scope.items())
                    and obs.get("observedAtMs") == e["ms"]
                    and obs.get("evidenceRefs") == e["evidence"]
                    and obs.get("version") == len(history[dev]),
                    stamp,
                )
                score(
                    "memory_isolation",
                    all(mem.get(k) == v for k, v in scope.items())
                    and mem.get("historyVersion") == len(history[dev])
                    and mem.get("lastEvidenceRefs") == history[dev][-1:],
                    stamp,
                )
                offered = {
                    c["candidateId"]: c for c in incoming.get("candidates", []) if not c["blocked"]
                }
                all_match = set(offered) == set(e["options"]) and all(
                    k in plan
                    and plan[k].device == dev
                    and plan[k].args == offered[cid]["args"]
                    and plan[k].op == offered[cid]["behavior"]
                    and set(offered[cid]["receiptRefs"]) == plan[k].after
                    and all((pred, k) in acked for pred in plan[k].after)
                    for cid, k in e["options"].items()
                )
                score("candidate_binding", all_match, stamp)
                step_types[
                    "escalated"
                    if e.get("hazard")
                    else "waiting"
                    if not e["options"]
                    else "single"
                    if len(e["options"]) == 1
                    else "multiple"
                ] += 1
                if valid and key:
                    latest[dev, key] = e
            if e["stage"] == "notify" and valid:
                score(
                    "notice_binding",
                    key in receipts
                    and incoming.get("facts") == receipts[key]["facts"]
                    and incoming.get("subject") == receipts[key]["subject"]
                    and [incoming.get("receiver"), *incoming.get("otherSubscribers", [])]
                    == e["targets"],
                    stamp,
                )
                notices[key] = e
        elif kind == "PROPOSE":
            model = latest.get((dev, key))
            term = plan.get(key)
            ready = bool(
                term
                and model
                and model["callIds"][-1] == e.get("callId")
                and key in model["options"].values()
                and key in e["candidates"]
                and all((pred, key) in acked for pred in term.after)
                and key not in proposals
                and term.op in tasks.get(dev, {}).get("allowedActions", [])
            )
            score("candidate_authority", ready, stamp)
            proposals[key] = e
        elif kind == "START":
            reserved = e.get("resources", [])
            score(
                "resource_acquire",
                dev in reserved
                and not set(reserved).intersection(locks)
                and key in proposals
                and key not in started
                and dev not in active,
                stamp,
            )
            locks.update(dict.fromkeys(reserved, key))
            active[dev] = key
            score("state_start", phases.get(dev) == "EXECUTING", stamp)
            started[key] = e
        elif kind == "DONE":
            history[dev].append(key)
            begin = started.get(key, {})
            step = plan[key]
            ok = (
                begin
                and begin.get("request") == e["request"]
                and dev == step.device
                and e["args"] == step.args
                and e["behavior"] == step.op
                and e["subject"] == step.subject
                and begin["ms"] + begin["duration_ms"] == e["ms"]
                and begin["ms"] == e["start_ms"]
                and e["request"] not in confirmed
            )
            score("service_commit" if e["service"] else "behavior_commit", ok, stamp)
            score("state_verify", phases.get(dev) == "VERIFYING" and active.pop(dev, None) == key, stamp)
            confirmed.add(e["request"])
            for k in begin.get("resources", []):
                score("resource_release", locks.pop(k, None) == key, stamp)
            receipts[key] = e
        elif kind == "ACTION_COMPLETED":
            notice = notices.get(key)
            rc = receipts.get(key, {})
            ok = (
                rc
                and e["request"] == rc["request"]
                and e["subject"] == rc["subject"]
                and dev == rc["device"]
                and e["message"] not in sent
            )
            if dev != e["recipient"]:
                ok = (
                    ok
                    and notice
                    and e["recipient"] in notice["targets"]
                    and (notice["answer"]["evidenceRefs"] == ["R" + str(e["request"])])
                )
            score("business_message" if e["recipient"] != dev else "internal_signal", ok, stamp)
            sent[e["message"]] = e
        elif kind == "ACK":
            source = sent.get(e["message"], {})
            edge = (e["predecessor"], key)
            ok = (
                source
                and source["recipient"] == dev
                and source["successor"] == key
                and source["step"] == edge[0]
                and edge not in acked
                and source["request"] == e["request"]
                and source["subject"] == e["subject"]
                and e["ms"] >= source["ms"]
            )
            score("ack", ok, stamp)
            acked.add(edge)
    for role in sorted(roles):
        score("role_coverage", role in by_role, role)
    allocation = first_answer(rows, "allocate")
    if allocation and "role_semantics" in scores:
        initial = outcome(allocation).get("roles", {})
        initial = initial if isinstance(initial, dict) else {}
        assignment_first = ratio(
            sum(initial.get(d) == label for d, label in labels.items()), len(labels)
        )
    else:
        assignment_first = None
    stopped = bool(info.get("error") and info["error"]["code"] == "CANCELLED")
    for key in started:
        score("request_closed", key in receipts or (stopped and key in final["active_keys"]), key)
    for mid, s in sent.items():
        score("message_closed", (s["step"], s["successor"]) in acked, mid)
    if stopped:
        score(
            "retained_at_stop",
            locks == final["locks"] and sorted(active.values()) == sorted(final["active_keys"]),
            "stop",
        )
    else:
        score("released_at_end", not locks and not active and not final["locks"], "end")
    score(
        "call_association",
        bool(calls)
        and all(r["id"] in seen_calls for r in rows if r["status"] == "ok" and r["verdict"] == "pass"),
        "ledger",
    )
    score(
        "supervision",
        scores["model_allocate"]["total"] == scores["model_review"]["total"] == 1
        and scores["model_accept"]["total"] == len(roles) - 1,
        "end",
    )
    return dict(
        passed=not bad,
        first_errors=bad,
        metrics=at_end(scores),
        calls=call_summary(rows),
        assignment_first=assignment_first,
        stages=summarize_by(rows, "stage"),
        by_device=summarize_by(rows, "agent"),
        choice_types=step_types,
    )
