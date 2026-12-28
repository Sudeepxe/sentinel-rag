"""Accept/reject a repair candidate from a real baseline-vs-candidate
experiment comparison (spec section 20). Thresholds are configurable, not
hard-coded magic numbers — see AcceptanceCriteria and
configs/experiments/*.yaml `acceptance` blocks.
"""

from __future__ import annotations

from sentinel.experiments.metric_keys import resolve_metric_key
from sentinel.schemas.experiments import ExperimentResult
from sentinel.schemas.repair import AcceptanceCriteria, RepairDecision


def evaluate_acceptance(
    repair_id: str,
    baseline: ExperimentResult,
    candidate: ExperimentResult,
    criteria: AcceptanceCriteria,
) -> RepairDecision:
    reasons: list[str] = []
    accepted = True

    for metric, min_rel_improvement in criteria.min_relative_improvement.items():
        base_key, cand_key = resolve_metric_key(metric, baseline, candidate)
        base_mv = baseline.metrics.get(base_key)
        cand_mv = candidate.metrics.get(cand_key)
        if base_mv is None or cand_mv is None or base_mv.value is None or cand_mv.value is None:
            accepted = False
            reasons.append(
                f"REJECT: metric {metric!r} (resolved: baseline={base_key!r}, candidate={cand_key!r}) "
                "unavailable in baseline or candidate"
            )
            continue
        metric = f"{base_key}->{cand_key}" if base_key != cand_key else base_key
        if base_mv.value == 0:
            rel_improvement = float("inf") if cand_mv.value > 0 else 0.0
        else:
            rel_improvement = (cand_mv.value - base_mv.value) / abs(base_mv.value)
        if rel_improvement >= min_rel_improvement:
            reasons.append(
                f"PASS: {metric} improved {rel_improvement:+.1%} (required >= {min_rel_improvement:+.1%})"
            )
        else:
            accepted = False
            reasons.append(
                f"REJECT: {metric} improved only {rel_improvement:+.1%} "
                f"(required >= {min_rel_improvement:+.1%})"
            )

    base_latency = baseline.metrics.get("latency_ms")
    cand_latency = candidate.metrics.get("latency_ms")
    if base_latency and cand_latency and base_latency.value and cand_latency.value:
        latency_regression = (cand_latency.value - base_latency.value) / base_latency.value
        if latency_regression > criteria.max_latency_regression_pct:
            accepted = False
            reasons.append(
                f"REJECT: latency regressed {latency_regression:+.1%} "
                f"(max allowed {criteria.max_latency_regression_pct:+.1%})"
            )
        else:
            reasons.append(
                f"PASS: latency changed {latency_regression:+.1%} "
                f"(max allowed {criteria.max_latency_regression_pct:+.1%})"
            )

    for metric in criteria.forbid_regression_metrics:
        base_mv = baseline.metrics.get(metric)
        cand_mv = candidate.metrics.get(metric)
        if not base_mv or not cand_mv or base_mv.value is None or cand_mv.value is None:
            continue
        if cand_mv.value < base_mv.value - 1e-9:
            accepted = False
            reasons.append(f"REJECT: forbidden regression on {metric} ({base_mv.value:.3f} -> {cand_mv.value:.3f})")
        else:
            reasons.append(f"PASS: no regression on {metric} ({base_mv.value:.3f} -> {cand_mv.value:.3f})")

    return RepairDecision(
        repair_id=repair_id,
        accepted=accepted,
        reasons=reasons,
        baseline_experiment_id=baseline.experiment_id,
        candidate_experiment_id=candidate.experiment_id,
    )
