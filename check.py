#!/usr/bin/env python3
"""One command runs every check.

    python check.py            compile, lint, tests, coverage      (no network, about 5s)
    python check.py --full     re-run the backtest first, so the tests have fresh
                               outputs, then the checks above, then verify the
                               headline numbers against the values written here

Exit code 0 means everything passed.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
TARGETS = ["veto", "tests", "run_backtest.py", "app.py", "flip.py", "check.py"]

# The numbers the submission quotes. If a code change moves any of them, --full
# fails and says which one, so the screen and the document cannot drift apart.
GOLDEN = {
    "in_sample": {"total_return_pct": 48.83, "max_drawdown_pct": -19.48,
                  "trades": 81, "profit_factor": 1.84},
    "out_of_sample": {"total_return_pct": -13.81, "max_drawdown_pct": -16.86,
                      "trades": 44, "profit_factor": 0.22},
}

MIN_COVERAGE = 85.0


def run(name, cmd):
    print(f"\n== {name} ==")
    proc = subprocess.run(cmd, cwd=HERE)
    ok = proc.returncode == 0
    print(f"-- {name}: {'PASS' if ok else 'FAIL'}")
    return ok


def main() -> int:
    full = "--full" in sys.argv
    results = {}
    m = None

    if full:
        # The backtest runs first on purpose. The tests read outputs/, and a
        # fresh clone has none, so building them here is what lets CI run with
        # no network and nothing committed but the cached prices.
        results["backtest"] = run("backtest", [PY, "run_backtest.py", "--skip-fetch"])
        if results["backtest"]:
            with open(os.path.join(HERE, "outputs", "metrics.json")) as fh:
                m = json.load(fh)

    results["compile"] = run("compile", [PY, "-m", "compileall", "-q"] + TARGETS)
    results["lint"] = run("lint", [PY, "-m", "flake8"] + TARGETS)

    coverage_ok = run("coverage", [PY, "-m", "coverage", "run", "--source=veto",
                                   "-m", "unittest", "discover", "-s", "tests"])
    results["tests"] = coverage_ok
    if coverage_ok:
        report = subprocess.run([PY, "-m", "coverage", "report"], cwd=HERE,
                                capture_output=True, text=True)
        print(report.stdout)
        total = 0.0
        for line in report.stdout.splitlines():
            if line.startswith("TOTAL"):
                total = float(line.split()[-1].rstrip("%"))
        results["coverage"] = total >= MIN_COVERAGE
        print(f"-- coverage {total:.0f}% against a {MIN_COVERAGE:.0f}% floor: "
              f"{'PASS' if results['coverage'] else 'FAIL'}")

    if full and m is not None:
        drift = []
        for window, fields in GOLDEN.items():
            for field, expected in fields.items():
                got = m[window][field]
                if abs(got - expected) > 0.02:
                    drift.append(f"{window}.{field}: expected {expected}, got {got}")
        for window, exp_pct, exp_date in (("in_sample", -15.74, "2024-06-04"),
                                          ("out_of_sample", -3.46, "2026-03-04")):
            wd = m[window].get("worst_day") or {}
            if abs(wd.get("pct", 0.0) - exp_pct) > 0.02 or wd.get("date") != exp_date:
                drift.append(f"{window}.worst_day: expected {exp_pct} on {exp_date}, got {wd}")
        results["golden"] = not drift
        print("\n== golden numbers ==")
        if drift:
            for d in drift:
                print("  DRIFT", d)
        else:
            print("  all headline numbers match the values this script carries")
        print(f"-- golden: {'PASS' if not drift else 'FAIL'}")

    print("\n== summary ==")
    for name, ok in results.items():
        print(f"  {name:10s} {'PASS' if ok else 'FAIL'}")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
