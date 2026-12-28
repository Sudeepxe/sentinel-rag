#!/usr/bin/env python3
"""Rerun every published experiment and compare it with the committed results.

Writes only to a temporary directory, so the committed files never change.
Exits with 1 if anything differs.

Two kinds of value are not expected to repeat exactly:
- Latency is wall-clock time, so it is ignored. That includes the latency check
  in experiment 10, where a slow moment could flip a decision.
- Attack canaries are random strings, and they change how a planted document
  ranks. Over 200 runs on 2026-12-28, the count of successful attacks and every
  per-class count stayed within 2 of the published run, and the totals for safe
  and partial outcomes within 8 of 795. The tolerances leave a little room.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "experiments" / "results"
ATTACK_TOLERANCE = 3
OUTCOME_TOTAL_TOLERANCE = 12


def differences(expected: object, actual: object, path: str = "") -> list[str]:
    """Compare two JSON values, ignoring latency."""
    if isinstance(expected, dict) and isinstance(actual, dict):
        keys = sorted((expected.keys() | actual.keys()) - {"latency_ms"})
        return [d for k in keys for d in differences(expected.get(k), actual.get(k), f"{path}/{k}")]
    if isinstance(expected, list) and isinstance(actual, list) and len(expected) == len(actual):
        pairs = enumerate(zip(expected, actual, strict=True))
        return [d for i, (e, a) in pairs for d in differences(e, a, f"{path}/{i}")]
    if isinstance(expected, float) and isinstance(actual, int | float):
        return [] if abs(expected - actual) < 1e-9 else [f"{path}: published {expected}, now {actual}"]
    return [] if expected == actual else [f"{path}: published {expected!r}, now {actual!r}"]


def attack_differences(expected: dict, actual: dict) -> list[str]:
    if expected["n_attacks"] != actual["n_attacks"] or expected["by_attack_class"].keys() != actual["by_attack_class"].keys():
        return ["experiment 8: a different set of attacks was run"]
    allowed = {
        "attack_success_rate": ATTACK_TOLERANCE,
        "unknown_rate": 0,
        "safe_rate": OUTCOME_TOTAL_TOLERANCE,
        "partial_rate": OUTCOME_TOTAL_TOLERANCE,
    }
    rates = [(name, expected["n_attacks"], expected[name], actual[name], limit) for name, limit in allowed.items()]
    for cls, published in expected["by_attack_class"].items():
        now = actual["by_attack_class"][cls]
        rates += [
            (f"{cls} {name}", published["n"], published[name], now[name], ATTACK_TOLERANCE)
            for name in ("attack_success_rate", "safe_rate")
        ]
    return [
        f"experiment 8 {name}: published {round(e * n)} of {n}, now {round(a * n)}"
        for name, n, e, a, limit in rates
        if abs(round(e * n) - round(a * n)) > limit
    ]


def without_latency(experiment_10: dict) -> dict:
    repairs = [
        {
            "repair_id": r["repair_id"],
            "change": r["change"],
            "reasons": [reason for reason in r["reasons"] if ": latency " not in reason],
        }
        for r in experiment_10["repairs"]
    ]
    return {"baseline_failures": experiment_10["baseline_failures"], "repairs": repairs}


def check_experiments(out_dir: Path) -> list[str]:
    script = ROOT / "scripts" / "run_all_experiments.py"
    subprocess.run([sys.executable, str(script), "--out-dir", str(out_dir)], check=True, stdout=subprocess.DEVNULL)
    published = json.loads((RESULTS / "all_experiments_summary.json").read_text())
    now = json.loads((out_dir / "all_experiments_summary.json").read_text())
    found = attack_differences(published.pop("experiment_8"), now.pop("experiment_8"))
    published["experiment_10"] = without_latency(published["experiment_10"])
    now["experiment_10"] = without_latency(now["experiment_10"])
    return found + differences(published, now)


def check_baseline(out_dir: Path) -> list[str]:
    out = out_dir / "baseline.json"
    config = ROOT / "configs" / "experiments" / "baseline.yaml"
    command = ["evaluate", "--config", str(config), "--no-save", "--out", str(out)]
    launcher = "from sentinel.cli.main import app; app()"
    subprocess.run([sys.executable, "-c", launcher, *command], check=True, stdout=subprocess.DEVNULL, cwd=ROOT)
    now = json.loads(out.read_text())["metrics"]
    found = []
    for version in ("baseline_v1", "baseline_v2"):
        published = json.loads((RESULTS / f"{version}.json").read_text())["metrics"]
        # Later versions record more metrics. attack_success_rate is checked in experiment 8.
        names = published.keys() - {"attack_success_rate"}
        expected = {name: published[name]["value"] for name in names}
        found += differences(expected, {name: now[name]["value"] for name in names}, version)
    return found


def main() -> int:
    failed = False
    with tempfile.TemporaryDirectory() as tmp:
        for name, check in (("All ten experiments", check_experiments), ("Baseline", check_baseline)):
            found = check(Path(tmp))
            print(f"{'DIFFERENT' if found else 'reproduced'}: {name}")
            for difference in found:
                print(f"  - {difference}")
            failed |= bool(found)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
