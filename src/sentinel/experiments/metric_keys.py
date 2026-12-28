"""Match metrics between two runs that were scored at different `top_k`.

Metric names carry the k they were measured at (`recall_at_5`), and a run only
records its own operating point. Changing `top_k` therefore renames the metric.
Comparing `recall_at_5` in one run with `recall_at_1` in the other answers the
question that matters for a repair or a release: did recall get better or worse
at the depth we actually serve?
"""

from __future__ import annotations

from sentinel.schemas.experiments import ExperimentResult

_K_PARAMETERIZED_PREFIXES = ("recall_at_", "precision_at_", "hit_rate_at_", "ndcg_at_")


def resolve_metric_key(metric: str, baseline: ExperimentResult, candidate: ExperimentResult) -> tuple[str, str]:
    """Return the name of `metric` in each run.

    Falls back to the literal name when both runs have it, or when a run has no
    metric of the same family.
    """
    if metric in baseline.metrics and metric in candidate.metrics:
        return metric, metric
    prefix = next((p for p in _K_PARAMETERIZED_PREFIXES if metric.startswith(p)), None)
    if prefix is None:
        return metric, metric
    base_key = next((k for k in baseline.metrics if k.startswith(prefix)), metric)
    cand_key = next((k for k in candidate.metrics if k.startswith(prefix)), metric)
    return base_key, cand_key
