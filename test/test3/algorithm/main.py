"""Entry point for Research 3. Offline by default."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

from ac3.core import LAB, WORK, require, read, write, sha
from ac3.datasets.inputs import BASE_CASES, POSITIVES, source
from ac3.datasets.transfer import TRANSFER
from ac3.experiments.generate import GROUPS, path, launch
from ac3.experiments.repair import REPAIR_GROUPS, pipeline
from ac3.experiments.assess import initial, evaluate
from ac3.simulation.compiler import build_worker


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "command",
        choices=[
            "verify",
            "prepare",
            "sources",
            "build",
            "generate",
            "simulate",
            "repair",
            "assess",
            "replay",
            "calibrate",
            "controlled",
            "natural",
            "transfer",
            "stress",
            "supplement",
            "recover",
            "release",
            "usage",
            "offline",
            "full",
        ],
    )
    cli.add_argument("--batch", default="local", help="Local experiment ID in .work/")
    cli.add_argument("--cases", nargs="+", choices=BASE_CASES + TRANSFER)
    cli.add_argument("--methods", nargs="+", choices=GROUPS)
    cli.add_argument("--repair-methods", nargs="+", choices=REPAIR_GROUPS)
    cli.add_argument("--workers", type=int, default=4)
    cli.add_argument("--repeats", type=int, default=3)
    cli.add_argument(
        "--online", action="store_true", help="Explicitly enable the configured model service"
    )
    cli.add_argument("--dry", action="store_true", help="Compile without running physical simulation")
    cli.add_argument("--file", type=Path, help="A submitted process.py to evaluate as data")
    cli.add_argument("--release", default="2026-12-15", help="Name in ../results/")
    cli.add_argument("--quick", action="store_true", help="Verify hashes but skip physical re-scoring")
    cli.add_argument(
        "--include-reference", action="store_true", help="Also run paired reference controls locally"
    )
    return cli


def checked_id(value):
    require(re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value), "Invalid output ID")
    return value


def all_initial(root, cases, methods, repeats):
    from ac3.experiments.generate import enumerate_jobs

    for s, method, i in enumerate_jobs(cases, methods, repeats):
        folder = path(root, s, method, i)
        verdict = initial(source(s), folder)
        print(
            s,
            method,
            i,
            verdict["stage"],
            verdict["status"],
            "accepted" if verdict["complete"] else "",
            str(verdict.get("error") or "")[:160],
            flush=True,
        )


def main(args=None):
    opt = parser().parse_args(args)
    action = opt.command
    require(1 <= opt.repeats <= 20 and 1 <= opt.workers <= 12, "Invalid resources")
    root = WORK / checked_id(opt.batch)
    out = LAB / "results" / checked_id(opt.release)
    cases = tuple(opt.cases or BASE_CASES)
    methods = tuple(opt.methods or (GROUPS if opt.online else ("B0",)))
    n = opt.workers
    if action == "usage":
        from ac3.generation.model import stats

        print(stats())
        return
    if action == "verify":
        from ac3.reporting.archive import verify

        print(verify(out, full=not opt.quick))
        return
    if action == "sources":
        from ac3.datasets.export import unpack_if_missing

        unpack_if_missing(LAB / "dataset")
        return
    if action == "release":
        from ac3.reporting.publish import release

        release(root, out)
        return
    if action == "recover":
        from ac3.experiments.recover import resume

        resume(root, online=opt.online)
        return
    if action == "full":
        require(
            opt.online
            and not opt.dry
            and cases == BASE_CASES
            and methods == GROUPS
            and opt.repeats == 3,
            "Full study requires --online and the registered design",
        )
        require(opt.release != "2026-12-15", "Use a new --release name for new studies")
        if not (root / "generator-version.json").exists():
            from ac3.generation.model import CAP, stats

            require(
                CAP - sum(r[1] for r in stats()) >= 270,
                "Insufficient request budget for the first stage. No model calls made.",
            )
    if action in ("prepare", "full"):
        from ac3.datasets.export import build

        print("Cases", len(build(LAB / "dataset")))
    if action in ("build", "full", "offline"):
        build_worker()
        if action == "build":
            return
    if action == "offline":
        require(not opt.online and methods == ("B0",), "Offline smoke test uses the rule generator")
    if action in ("generate", "full", "offline"):
        launch(root, cases=cases, methods=methods, repeats=opt.repeats, online=opt.online, workers=n)
    if action in ("simulate", "full", "offline", "transfer"):
        from ac3.experiments.replay_batch import replay_pending

        if action == "transfer":
            root = root / "transfer"
            cases = tuple(opt.cases or TRANSFER)
            methods = ("B0", "M") if opt.online else ("B0",)
            launch(
                root, cases=cases, methods=methods, repeats=opt.repeats, online=opt.online, workers=n
            )
        replay_pending(root, cases=cases, methods=methods, repeats=opt.repeats, workers=n, dry=opt.dry)
        if not opt.dry:
            all_initial(root, cases, methods, opt.repeats)
    if action == "assess":
        all_initial(root, cases, methods, opt.repeats)
    if action == "replay":
        require(opt.file and len(cases) == 1 and opt.cases, "Specify --cases CASE and --file PATH")
        f = source(cases[0])
        require(not f.inputs.blocked, "Upstream blocked this layout")
        code = opt.file.read_bytes().decode("utf-8-sig")
        dest = root / "individual" / f.inputs.id / sha(code)[:16]
        write(dest / "process.py", code)
        report, _ = evaluate(f, dest, code)
        print(dest, report["complete"], report["stage"], report.get("error"), report.get("failing"))
        if not report["complete"]:
            raise SystemExit(1)
    if action in ("repair", "full"):
        selected = [m for m in methods if m in ("M", "B1", "B3")]
        require(selected and opt.online, "Repair experiment requires --online, M / B1 / B3")
        pipeline(root, cases, methods=selected, repeats=opt.repeats, workers=n, online=opt.online)
    if action == "calibrate":
        from ac3.datasets.repairs import calibration

        records = calibration(root)
        print("Known programs", sum(r["correct"] for r in records), "/", len(records))
    if action in ("controlled", "natural", "full"):
        from ac3.experiments.paired import build_controlled, natural, compare

        for kind in ("controlled", "natural") if action == "full" else [action]:
            if kind == "controlled":
                build_controlled(root, workers=n)
            else:
                require(opt.online, "Natural errors come from all primary groups")
                natural(root)
            repair_groups = tuple(opt.repair_methods or (REPAIR_GROUPS if opt.online else ("R3",)))
            require(opt.online or repair_groups == ("R3",), "Other groups require --online")
            compare(root, kind, methods=repair_groups, workers=n, online=opt.online)
    if action in ("supplement", "full"):
        from ac3.experiments.constrained import launch_h
        from ac3.experiments.supplement import run_extra

        selection = tuple(opt.cases or POSITIVES)
        require(
            all(s in POSITIVES for s in selection) and opt.online,
            "Select eligible configurations and --online",
        )
        launch_h(root, selection, repeats=opt.repeats, workers=n, online=True)
        run_extra(root, selection, repeats=opt.repeats, workers=n, online=True)
    if action == "full":
        main(["transfer", "--batch", opt.batch, "--workers", str(n), "--online"])
    if action in ("stress", "full"):
        from ac3.experiments.portfolio import cases as candidates, jobs
        from ac3.robustness.freeze import launch as frozen_runs
        from ac3.robustness.score import collect

        selected = [r for r in candidates(root) if not opt.cases or r["case"] in cases]
        submissions = [
            row
            for row in jobs(root, selected, action == "full" or opt.include_reference)
            if not opt.cases or row[0] in cases
        ]
        frozen_runs(root, submissions, workers=n)
        print("Scored", len(collect(root)), "conditions")
    if action == "full":
        from ac3.experiments.reproducibility import check
        from ac3.robustness.controls import challenge
        from ac3.reporting.publish import release

        check(root, workers=n)
        challenge(root)
        release(root, out)


if __name__ == "__main__":
    main()
