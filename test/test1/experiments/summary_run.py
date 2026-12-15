"""Score fresh trials without requiring the historical revision or S16 development copies."""

from collections import Counter
from pathlib import Path

from common import WORK, write
from collect import trial_groups, csv_table, summarize_group


def main():
    groups = trial_groups(["all18", "completeM", "confirmed", "extra"])
    if not groups:
        raise SystemExit("No new runs found under " + str(WORK / "runs"))
    by_key = {}
    incomplete = []
    for key, records in groups.items():
        if set(records) != {1, 2, 3} and not any(v["status"] == "rejected" for p, v in records.values()):
            incomplete.append(":".join(key))
        entry = summarize_group(key, records, strict=False)
        by_key[entry["summary"]["trace_id"]] = entry
    summary = [v["summary"] for v in by_key.values()]
    folder = WORK / "rescored"
    write(folder / "case_scores.json", by_key)
    csv_table(folder / "cases.csv", summary)
    print("Output", folder)
    print("Observed method/case combinations", len(summary))
    print("Incomplete repeated measurements", len(incomplete))
    print("Counts", dict(Counter(row["verdict"] for row in summary)))
    if incomplete or len(summary) != 510:
        print("Partial input. No claim of a complete run is made.")


if __name__ == "__main__":
    main()
