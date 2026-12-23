"""Copy representative before/after records for inspection without unzipping the full study."""

from ac3.core import read, write, require, sha
from ac3.experiments.paired import load_rows


def examples(root, out):
    controlled = load_rows(root, "controlled")
    natural = load_rows(root, "natural")
    missing = next(
        v for v in controlled if v["case"] == "S05" and v["label"]["category"] == "NO_OPERATION"
    )
    multiple = next(v for v in natural if v["case"] == "S08")
    selection = []
    for v in (missing, multiple):
        p = root / "paired" / v["id"]
        selection.append((v["case"], p / "first", p / "R3", v["kind"]))
    for s in ("S02", "S09"):
        options = sorted(root.glob(f"generation/{s}/M/*/repairs/R3/repair.json"))
        if not options:
            continue
        result = next((p for p in options if read(p)["passed"]), options[0])
        selection.append((s, result.parents[2], result.parent, "pipeline"))
    index = []
    for scene, first, edits, kind in selection:
        dest = out / "repair-examples" / scene
        repair = read(edits / "repair.json")
        require(sha(first / "process.py") == repair["input"], "Mismatched walkthrough")
        write(dest / "repair.json", repair)
        for p, name in [(first, "initial")] + [
            (edits / f"r{i}", f"r{i}") for i in range(1, repair["rounds"] + 1)
        ]:
            for file in (
                "process.py",
                "diagnosis.json",
                "assessment.json",
                "revision.json",
                "change.diff",
            ):
                if (p / file).is_file():
                    write(dest / name / file, (p / file).read_bytes())
        index.append(
            dict(
                case=scene,
                kind=kind,
                source=first.relative_to(root).as_posix(),
                repairs=edits.relative_to(root).as_posix(),
                rounds=repair["rounds"],
                passed=repair["passed"],
            )
        )
    write(out / "repair-examples/index.json", index)
