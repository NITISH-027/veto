#!/usr/bin/env python3
"""Turn one gate on or off, re-run the backtest, rebuild the screen. One command.

    python flip.py breadth     toggle the breadth gate and rebuild everything
    python flip.py --status    show which gates are live
    python flip.py --reset     back to the shipped list

It edits the same single constant a person would edit by hand, then runs the
same two commands. Nothing else changes.
"""
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "veto", "config.py")
GATES = ["regime", "volatility", "cost-to-edge", "breadth", "attention"]
SHIPPED_OFF = ["volatility", "cost-to-edge", "breadth", "attention"]
LINE = re.compile(r"^SHIPPED_DISABLED_GATES = frozenset\(\{(.*)\}\)[ \t]*$", re.M)


def read_off():
    src = open(CONFIG).read()
    match = LINE.search(src)
    if match is None:
        sys.exit("could not find SHIPPED_DISABLED_GATES in veto/config.py")
    names = [n.strip().strip('"').strip("'") for n in match.group(1).split(",") if n.strip()]
    return src, match, names


def write_off(src, match, names):
    # keep the canonical gate order so the file reads the same after any toggle
    ordered = [g for g in GATES if g in names]
    line = ("SHIPPED_DISABLED_GATES = frozenset({"
            + ", ".join(f'"{n}"' for n in ordered) + "})")
    open(CONFIG, "w").write(src[:match.start()] + line + src[match.end():])


def status(names):
    live = [g for g in GATES if g not in names]
    off = [g for g in GATES if g in names]
    print(f"live:  {', '.join(live) if live else 'none'}")
    print(f"off:   {', '.join(off) if off else 'none'}")


def main():
    args = [a for a in sys.argv[1:]]
    src, match, names = read_off()

    if not args or args[0] in ("--status", "-s"):
        status(names)
        return

    if args[0] == "--reset":
        write_off(src, match, SHIPPED_OFF)
        print("reset to the shipped list")
    else:
        gate = args[0]
        if gate not in GATES:
            sys.exit(f"unknown gate {gate!r}. one of: {', '.join(GATES)}")
        if gate in names:
            names = [n for n in names if n != gate]
            state = "ON"
        else:
            names = names + [gate]
            state = "OFF"
        write_off(src, match, names)
        print(f"{gate} -> {state}")

    t0 = time.time()
    run = subprocess.run([sys.executable, "run_backtest.py", "--skip-fetch"],
                         cwd=HERE, capture_output=True, text=True)
    if run.returncode != 0:
        print(run.stdout[-2000:])
        print(run.stderr[-2000:])
        sys.exit("backtest failed")
    build = subprocess.run([sys.executable, "app.py", "--build-only"], cwd=HERE,
                           capture_output=True, text=True)
    if build.returncode != 0:
        print(build.stderr[-2000:])
        sys.exit("dashboard build failed")
    elapsed = time.time() - t0

    with open(os.path.join(HERE, "outputs", "metrics.json")) as fh:
        m = json.load(fh)
    i, o = m["in_sample"], m["out_of_sample"]
    status(read_off()[2])
    print(f"in-sample  {i['total_return_pct']:+7.2f}%   drawdown {i['max_drawdown_pct']:7.2f}%   "
          f"{i['trades']:3d} trades")
    print(f"2026       {o['total_return_pct']:+7.2f}%   drawdown {o['max_drawdown_pct']:7.2f}%   "
          f"{o['trades']:3d} trades")
    print(f"dashboard rebuilt in {elapsed:.1f}s -> dashboard.html")


if __name__ == "__main__":
    main()
