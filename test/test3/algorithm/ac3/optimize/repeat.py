"""One additional independent Jolt world for each byte-distinct constrained submission."""

from ac3.core import read, write, sha, require
from ac3.datasets.inputs import source
from ac3.experiments.assess import cached
from .common import batch, recheck
from .planning import network, decode


def verify_repeat(item, root):
    s, trial = item
    directory = root / "generation" / s
    prior = directory / "constrained" / trial
    old = read(prior / "result.json")
    dest = root / "repeat" / s / old["source"]
    if (dest / "result.json").exists():
        return read(dest / "result.json")
    f = source(s)
    response = read(directory / "agent" / trial / "answer.json")["parsed"]
    text, _, _ = decode(f.inputs, response)
    require(sha(text) == old["source"] == sha(prior / "process.py"), "Different lowering")
    row = recheck(f, text, dest, replicate=32)
    m, v = cached(old["key"])
    m2, w = cached(row["key"])
    equal = dict(
        tree=m["program_hash"] == m2["program_hash"],
        bundle=m["bundle"] == m2["bundle"],
        frames=v.get("frameHash") == w.get("frameHash") if v and w else False,
        status=old["passed"] == row["passed"],
        ticks=old["ticks"] == row["ticks"],
    )
    row.update(case=s, trial=trial, repeat_of=old["key"], equal=equal)
    write(dest / "result.json", row)
    return row


def repeat(root, workers=4):
    jobs = {}
    for p in sorted(root.glob("generation/*/constrained/*/result.json")):
        r = read(p)
        if r.get("source"):
            jobs.setdefault(r["source"], (r["case"], p.parent.name))
    return batch(list(jobs.values()), lambda args: verify_repeat(args, root), workers)
