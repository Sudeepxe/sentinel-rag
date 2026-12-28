"""Compare two experiment results with bootstrap confidence intervals
computed from paired per-case metric values (not just aggregate deltas).
"""

from __future__ import annotations

from sentinel.experiments.stats import paired_bootstrap_diff
from sentinel.schemas.evaluation import CaseEvaluation
from sentinel.schemas.experiments import ComparisonMetric, ExperimentComparison, ExperimentResult


def _case_scores(
    result: ExperimentResult, cases: list[CaseEvaluation] | None
) -> dict[str, dict[str, float | None]]:
    if cases:
        return {c.case_id: {name: mv.value for name, mv in c.metrics.items()} for c in cases}
    return result.case_metrics


def compare_experiments(
    baseline: ExperimentResult,
    candidate: ExperimentResult,
    baseline_cases: list[CaseEvaluation] | None = None,
    candidate_cases: list[CaseEvaluation] | None = None,
) -> ExperimentComparison:
    """Per-case scores come from the saved results. Pass `*_cases` to use a
    report held in memory instead."""
    metrics: list[ComparisonMetric] = []
    notes: list[str] = []

    all_metric_names = sorted(set(baseline.metrics) | set(candidate.metrics))
    base_scores = _case_scores(baseline, baseline_cases)
    cand_scores = _case_scores(candidate, candidate_cases)
    paired_ids = [case_id for case_id in base_scores if case_id in cand_scores]
    if not base_scores or not cand_scores:
        missing = " and ".join(
            name for name, scores in (("baseline", base_scores), ("candidate", cand_scores)) if not scores
        )
        notes.append(
            f"No confidence intervals: the {missing} result has no per-case scores. "
            "Run `sentinel evaluate` again to save them."
        )
    elif baseline.dataset_version != candidate.dataset_version:
        paired_ids = []
        notes.append("No confidence intervals: the results use different dataset versions.")

    for name in all_metric_names:
        base_mv = baseline.metrics.get(name)
        cand_mv = candidate.metrics.get(name)
        base_val = base_mv.value if base_mv else None
        cand_val = cand_mv.value if cand_mv else None

        abs_diff = (cand_val - base_val) if (base_val is not None and cand_val is not None) else None
        rel_diff = (
            (cand_val - base_val) / abs(base_val) * 100
            if (base_val not in (None, 0) and cand_val is not None)
            else None
        )

        ci_low = ci_high = None
        n_boot = 0
        significant = None
        if paired_ids:
            base_series, cand_series = [], []
            for case_id in paired_ids:
                b = base_scores[case_id].get(name)
                c = cand_scores[case_id].get(name)
                if b is not None and c is not None:
                    base_series.append(b)
                    cand_series.append(c)
            if len(base_series) >= 5:
                boot = paired_bootstrap_diff(base_series, cand_series)
                ci_low, ci_high, n_boot, significant = boot.ci_low, boot.ci_high, boot.n_bootstrap, boot.significant
            elif base_series:
                notes.append(f"{name}: only {len(base_series)} paired cases, skipping bootstrap CI (need >= 5)")

        metrics.append(
            ComparisonMetric(
                metric=name,
                baseline=base_val,
                candidate=cand_val,
                absolute_diff=abs_diff,
                relative_diff_pct=rel_diff,
                ci_low=ci_low,
                ci_high=ci_high,
                n_bootstrap=n_boot,
                significant=significant,
            )
        )

    return ExperimentComparison(
        baseline_id=baseline.experiment_id, candidate_id=candidate.experiment_id, metrics=metrics, notes=notes
    )
