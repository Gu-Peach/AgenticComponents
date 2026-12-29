"""Collect test results without retaining terminal output, user directories or environment variables."""

from pathlib import Path
import argparse
import subprocess
import sys
import re
from algorithms.contracts import APPS, digest, read, require, save, contained, VERSIONS


def browser_cases(suite):
    for spec in suite.get("specs", []):
        for test in spec["tests"]:
            result = test["results"][-1]
            yield {
                "file": "e2e/" + spec["file"].replace("\\", "/"),
                "name": spec["title"],
                "status": result["status"],
                "attempts": len(test["results"]),
                "durationMs": result["duration"],
            }
    for child in suite.get("suites", []):
        yield from browser_cases(child)


def python_cases(folder):
    cmd = [sys.executable, "-B", "-X", "utf8", "-m", "unittest", "discover", "-s", folder, "-v"]
    value = subprocess.run(
        cmd, cwd=APPS, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf8", errors="replace"
    )
    if value.returncode:
        print(value.stdout[-1800:])
        raise RuntimeError("单测未通过 " + folder)
    summary = re.search(r"Ran (\d+) tests? in ([\d.]+)s", value.stdout)
    require(summary and "OK" in value.stdout, "TEST", "缺少测试汇总 " + folder)
    tests = [line.split(" ... ")[0] for line in value.stdout.splitlines() if line.startswith("test_")]
    return {"folder": folder, "count": int(summary[1]), "seconds": float(summary[2]), "tests": tests}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--playwright", default="e2e-final.json", help="JSON reporter file under apps/.agentic"
    )
    args = parser.parse_args()
    work = APPS / ".agentic"
    browser = read(contained(work, args.playwright))
    cases = list(browser_cases(browser))
    stats = browser["stats"]
    require(
        cases
        and all(row["status"] == "passed" for row in cases)
        and stats["expected"] == len(cases)
        and not browser["errors"]
        and not stats["unexpected"]
        and not stats["flaky"]
        and not stats["skipped"],
        "BROWSER",
        "浏览器测试仍存在失败或未执行项",
    )
    unit = read(work / "vitest-report.json")
    require(
        unit["success"] and unit["numPassedTests"] == unit["numTotalTests"] > 0, "TEST", "Vitest 未全部通过"
    )
    tests = []
    for spec in unit["testResults"]:
        name = Path(spec["name"]).resolve().relative_to(APPS).as_posix()
        tests.append({"file": name, "passed": len(spec["assertionResults"]), "status": spec["status"]})
    code = {}
    for directory in ("src", "algorithms", "scripts", "workcells", "e2e", "tests"):
        for file in sorted((APPS / directory).rglob("*")):
            if file.is_file() and file.suffix in (
                ".ts",
                ".tsx",
                ".css",
                ".py",
                ".json",
                ".mjs",
                ".st",
                ".html",
            ):
                code[file.relative_to(APPS).as_posix()] = digest(file.read_bytes())
    record = {
        "versions": VERSIONS,
        "sourceDigest": digest(code),
        "nextBuild": (APPS / ".next/BUILD_ID").read_text().strip(),
        "nodeLockHash": digest((APPS / "package-lock.json").read_bytes()),
        "assetCatalog": digest((APPS / "public/scene/index.json").read_bytes()),
        "workcellCatalog": digest((APPS / "public/workcells/index.json").read_bytes()),
        "vitest": {"passed": unit["numPassedTests"], "files": tests},
        "playwright": {"stats": stats, "specs": cases},
        "python": [python_cases("scripts/tests"), python_cases("algorithms/tests")],
    }
    save(work / "evidence/suite.json", record)
    print(
        "passed",
        len(cases),
        "browser",
        unit["numPassedTests"],
        "Vitest",
        sum(p["count"] for p in record["python"]),
        "Python",
    )


if __name__ == "__main__":
    main()
