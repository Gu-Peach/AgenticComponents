"""Inspect a single 019 build without calling any provider or starting a browser.

Use --retry-list only after the old Playwright queue has stopped. A trial
without an end marker can be either running or interrupted.
"""

import argparse
import json
import os
import re
from collections import Counter

from algorithms.contracts import APPS, read
from .autonomy import FIXTURE, ROOT, SUITE, check, current_build


def classify(cases, trial_rows, release):
    latest = {}
    for w, audited in trial_rows:
        key = w["caseId"]
        if w["buildId"] == release and (key not in latest or w["start"] > latest[key][0]["start"]):
            latest[key] = (w, audited)
    groups = {k: [] for k in ("done", "audit", "failed", "unfinished", "missing")}
    for key in cases:
        if key not in latest:
            state = "missing"
        else:
            w, audited = latest[key]
            if not w.get("end"):
                state = "unfinished"
            elif not w["passed"]:
                state = "failed"
            else:
                state = "done" if audited else "audit"
        groups[state].append(key)
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--retry-list", action="store_true", help="comma-separated browser cases, including interrupted ones"
    )
    parser.add_argument(
        "--audit-list", action="store_true", help="comma-separated cases ready for independent replay"
    )
    args = parser.parse_args()
    check(re.fullmatch("autonomy-019-[a-zA-Z0-9_-]+", SUITE), "请指定 019 批次")
    release = current_build()
    cases = [x["caseId"] for x in read(FIXTURE)["cases"]]
    saved = ROOT / "assistant/runs" / SUITE
    rows = []
    for f in saved.glob("*/*/web.json"):
        try:
            w = read(f)
        except (OSError, ValueError):
            if args.retry_list:
                raise
            continue
        rows.append((w, (f.parent / "verified.json").is_file()))
    status = classify(cases, rows, release)
    if args.retry_list:
        print(",".join(status["failed"] + status["unfinished"] + status["missing"]))
        return
    if args.audit_list:
        print(",".join(status["audit"]))
        return
    attempts = [read(f) for f in (ROOT / "assistant/usage" / SUITE).glob("*.json")]
    active_ids = {w["trialId"] for w, _ in rows if w["buildId"] == release}
    current = [a for a in attempts if a.get("trialId") in active_ids]
    print(
        json.dumps(
            {
                "batch": SUITE,
                "build": release,
                "cases": len(cases),
                "browserPass": len(status["done"]) + len(status["audit"]),
                "verified": len(status["done"]),
                "awaitingReplay": len(status["audit"]),
                "unstarted": len(status["missing"]),
                "unfinished": status["unfinished"],
                "failed": status["failed"],
                "requests": len(current),
                "outcomes": Counter(x["outcome"] for x in current),
                "batchCalls": len(attempts),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
