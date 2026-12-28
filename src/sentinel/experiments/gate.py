"""Regression gate: compare a candidate run with a baseline, and fail closed.

A rule that cannot be checked is a failure, never a pass. A gate that skips
metrics it cannot find would approve exactly the runs it knows least about.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator

from sentinel.experiments.metric_keys import resolve_metric_key
from sentinel.schemas.experiments import ExperimentResult

_HINTS = {
    "attack_success_rate": "run `sentinel evaluate --with-attacks`",
    "refusal_precision": "missing from older results, and undefined when a run refuses nothing",
}


class GateThresholds(BaseModel):
    """Allowed absolute change per metric. Unknown keys are errors, so that a
    misspelled section cannot switch its rules off."""

    model_config = ConfigDict(extra="forbid")

    max_regression: dict[str, float] = Field(default_factory=dict, description="metric -> largest allowed drop")
    max_increase: dict[str, float] = Field(default_factory=dict, description="metric -> largest allowed rise")

    @model_validator(mode="after")
    def _has_rules(self) -> GateThresholds:
        if not self.max_regression and not self.max_increase:
            raise ValueError("the gate has no rules, so it would pass everything")
        return self


class GateCheck(BaseModel):
    metric: str = Field(description="`a->b` when the runs were scored at different top_k")
    baseline: float | None
    candidate: float | None
    allowed_change: float
    direction: str = Field(description="max_regression | max_increase")
    passed: bool


class GateResult(BaseModel):
    passed: bool
    violations: list[str]
    checks: list[GateCheck]


def evaluate_gate(
    baseline: ExperimentResult, candidate: ExperimentResult, thresholds: GateThresholds
) -> GateResult:
    violations: list[str] = []
    checks: list[GateCheck] = []

    if (baseline.dataset_version, baseline.num_cases) != (candidate.dataset_version, candidate.num_cases):
        violations.append(
            f"different datasets: baseline {baseline.dataset_version} ({baseline.num_cases} cases), "
            f"candidate {candidate.dataset_version} ({candidate.num_cases} cases)"
        )
    # Failed cases are left out of every average, so they could hide a regression.
    if candidate.num_errors:
        violations.append(f"{candidate.num_errors} candidate case(s) failed to run")

    rules = [("max_regression", m, limit) for m, limit in thresholds.max_regression.items()]
    rules += [("max_increase", m, limit) for m, limit in thresholds.max_increase.items()]

    for direction, metric, limit in rules:
        base_key, cand_key = resolve_metric_key(metric, baseline, candidate)
        base_mv, cand_mv = baseline.metrics.get(base_key), candidate.metrics.get(cand_key)
        base = base_mv.value if base_mv else None
        cand = cand_mv.value if cand_mv else None
        name = base_key if base_key == cand_key else f"{base_key}->{cand_key}"

        if base is None or cand is None:
            where = " and ".join(n for n, v in (("baseline", base), ("candidate", cand)) if v is None)
            hint = f" ({_HINTS[metric]})" if metric in _HINTS else ""
            violations.append(f"{name} has no value in the {where}, so it cannot be checked{hint}")
            passed = False
        else:
            falling = direction == "max_regression"
            change = base - cand if falling else cand - base
            # Tolerate float noise when the change equals the limit.
            passed = change <= limit + 1e-9
            if not passed:
                violations.append(
                    f"{name} {'dropped' if falling else 'rose'} {change:.4f} "
                    f"({base:.4f} to {cand:.4f}, max allowed {limit})"
                )
        checks.append(
            GateCheck(
                metric=name, baseline=base, candidate=cand, allowed_change=limit, direction=direction, passed=passed
            )
        )

    return GateResult(passed=not violations, violations=violations, checks=checks)
