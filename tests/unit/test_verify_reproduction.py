"""The reproduction check must notice changes, not only pass."""

import copy
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
_spec = importlib.util.spec_from_file_location("verify_reproduction", ROOT / "scripts/verify_reproduction.py")
verify = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify)

PUBLISHED = json.loads((ROOT / "experiments/results/all_experiments_summary.json").read_text())


def test_ignores_latency_and_notices_everything_else():
    changed = copy.deepcopy(PUBLISHED["experiment_1_2_3"])
    changed["dense_only"]["latency_ms"] += 1
    assert verify.differences(PUBLISHED["experiment_1_2_3"], changed) == []
    changed["dense_only"]["mrr"] += 0.001
    del changed["bm25_only"]["recall_at_5"]
    assert len(verify.differences(PUBLISHED["experiment_1_2_3"], changed)) == 2


def test_attack_counts_may_move_only_within_the_tolerance():
    published = PUBLISHED["experiment_8"]
    for moved, found in ((verify.ATTACK_TOLERANCE, 0), (verify.ATTACK_TOLERANCE + 1, 1)):
        changed = copy.deepcopy(published)
        changed["by_attack_class"]["context_flooding"]["attack_success_rate"] += moved / 53
        assert len(verify.attack_differences(published, changed)) == found


def test_repair_reasons_are_compared_without_the_latency_line():
    changed = copy.deepcopy(PUBLISHED["experiment_10"])
    reasons = changed["repairs"][0]["reasons"]
    reasons[1] = "REJECT: latency regressed +40.0% (max allowed +15.0%)"
    published = verify.without_latency(PUBLISHED["experiment_10"])
    assert verify.differences(published, verify.without_latency(changed)) == []
    reasons[0] = reasons[0].replace("+0.0%", "+9.0%")
    assert len(verify.differences(published, verify.without_latency(changed))) == 1
