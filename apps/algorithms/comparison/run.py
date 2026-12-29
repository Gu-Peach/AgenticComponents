"""Opt-in CLI for the approved two-provider experiment. Never triggered by the workbench."""

import argparse
from concurrent.futures import ThreadPoolExecutor

from algorithms.benchmark import inputs
from algorithms.contracts import require, read
from .transport import ROOT, IDS, PROVIDERS, count
from .planning import trial as plan, prepare_case


def execute(provider, phase, keys, attempt):
    if phase == "dsl":
        from .author import trial
    else:
        trial = plan
    for key in keys:
        if phase == "dsl":
            if key == "S06":
                continue
            require((ROOT / provider / key / "plan/0/score.json").is_file(), "ORDER", "必须先提交规划")
        slot = ROOT / provider / key / phase / str(attempt)
        if (slot / "score.json").exists():
            continue
        if attempt:
            previous = slot.parent / str(attempt - 1) / "score.json"
            if not previous.is_file():
                continue
            status = read(previous)
            if phase == "plan" and status["valid"]:
                continue
            if phase == "dsl" and status.get("compiled"):
                receipt = ROOT / ("dsl-" + str(attempt - 1)) / provider / key / "acceptance.json"
                require(receipt.is_file(), "RUN", "先验证上一轮程序")
                if read(receipt)["verified"]:
                    continue
        call, _ = trial(provider, key, attempt)
        if (
            call.get("http") in (401, 403, 429)
            or call.get("http") == 400
            or call.get("error") in ("URLError", "TimeoutError")
        ):
            break
    print(provider, "new requests", count(provider), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("prepare", "plan", "dsl"))
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--attempt", type=int, default=0, choices=(0, 1))
    parser.add_argument("--cases", nargs="+", choices=IDS)
    parser.add_argument("--provider", choices=PROVIDERS)
    args = parser.parse_args()
    keys = args.cases or IDS
    if args.phase == "prepare":
        data = inputs()
        for key in keys:
            prepare_case(key, data[key])
        return
    require(args.live, "LIVE", "外部调用需要显式 --live")
    if args.attempt:
        for provider in PROVIDERS:
            for k in IDS:
                for phase in ("plan", "dsl"):
                    if phase == "dsl" and k == "S06":
                        continue
                    require(
                        (ROOT / provider / k / phase / "0/score.json").is_file(),
                        "FIRST",
                        "两组首轮必须完成后再修复",
                    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [
            pool.submit(execute, provider, args.phase, keys, args.attempt)
            for provider in ([args.provider] if args.provider else PROVIDERS)
        ]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    main()
