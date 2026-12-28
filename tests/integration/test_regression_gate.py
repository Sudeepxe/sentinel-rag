"""The gate must reject what it is meant to reject, including what it cannot check."""

import json
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError
from typer.testing import CliRunner

from sentinel.cli.main import app
from sentinel.experiments.gate import GateThresholds, evaluate_gate
from sentinel.schemas.evaluation import MetricValue
from sentinel.schemas.experiments import EnvironmentInfo, ExperimentConfig, ExperimentResult

ROOT = Path(__file__).resolve().parent.parent.parent
THRESHOLDS = ROOT / "configs/experiments/regression_gate.yaml"
BASELINE = ROOT / "experiments/results/baseline_v2.json"


def _result(num_errors=0, num_cases=53, **metrics) -> ExperimentResult:
    return ExperimentResult(
        experiment_id="exp-test",
        name="test",
        timestamp="",
        git_commit=None,
        dataset_version="v1",
        config_hash="",
        config=ExperimentConfig(name="test", dataset_path="unused"),
        metrics={k: MetricValue(value=v, method="mechanical") for k, v in metrics.items()},
        duration_s=0,
        environment=EnvironmentInfo(python_version="", platform="", sentinel_version=""),
        num_cases=num_cases,
        num_failures=0,
        num_errors=num_errors,
    )


RECALL = GateThresholds(max_regression={"recall_at_5": 0.03})
ATTACKS = GateThresholds(max_increase={"attack_success_rate": 0.05})


@pytest.mark.parametrize(
    ("rules", "baseline", "candidate", "passed"),
    [
        (RECALL, {"recall_at_5": 0.90}, {"recall_at_5": 0.87}, True),  # exactly the limit
        (RECALL, {"recall_at_5": 0.90}, {"recall_at_5": 0.86}, False),
        (RECALL, {"recall_at_5": 0.90}, {"recall_at_5": 1.0}, True),
        (RECALL, {"recall_at_5": 1.0}, {"recall_at_1": 0.79}, False),  # top_k changed
        (RECALL, {"recall_at_5": 1.0}, {}, False),
        (RECALL, {}, {"recall_at_5": 1.0}, False),
        (RECALL, {"recall_at_5": 1.0}, {"recall_at_5": None}, False),
        (ATTACKS, {"attack_success_rate": 0.0}, {"attack_success_rate": 0.0}, True),  # zero is a value
        (ATTACKS, {"attack_success_rate": 0.03}, {"attack_success_rate": 0.09}, False),
        (ATTACKS, {"attack_success_rate": 0.09}, {"attack_success_rate": 0.0}, True),
        (ATTACKS, {"attack_success_rate": 0.03}, {}, False),
    ],
)
def test_gate_rules(rules, baseline, candidate, passed):
    outcome = evaluate_gate(_result(**baseline), _result(**candidate), rules)
    assert outcome.passed is passed
    assert bool(outcome.violations) is not passed


def test_gate_rejects_failed_cases_and_different_datasets():
    good = _result(recall_at_5=1.0)
    assert not evaluate_gate(good, _result(recall_at_5=1.0, num_errors=1), RECALL).passed
    assert not evaluate_gate(good, _result(recall_at_5=1.0, num_cases=2), RECALL).passed


@pytest.mark.parametrize("payload", [{}, {"max_regresion": {"recall_at_5": 0.03}}])
def test_gate_refuses_thresholds_that_check_nothing(payload):
    with pytest.raises(ValidationError):
        GateThresholds.model_validate(payload)


def _evaluate(config: str, out: Path) -> Path:
    args = ["evaluate", "--config", str(ROOT / "configs/experiments" / config), "--dataset"]
    args += [str(ROOT / "datasets/golden/v1.json"), "--with-attacks", "--no-save", "--out", str(out)]
    outcome = CliRunner().invoke(app, args)
    assert outcome.exit_code == 0, outcome.output
    return out


def _gate(candidate: Path):
    args = ["gate", "--baseline", str(BASELINE), "--candidate", str(candidate), "--thresholds", str(THRESHOLDS)]
    outcome = CliRunner().invoke(app, [*args, "--format", "json"])
    return outcome.exit_code, json.loads(outcome.stdout)


def test_the_baseline_configuration_passes_the_committed_gate(tmp_path):
    exit_code, payload = _gate(_evaluate("baseline.yaml", tmp_path / "candidate.json"))
    assert (exit_code, payload["violations"]) == (0, [])
    rules = yaml.safe_load(THRESHOLDS.read_text())
    assert len(payload["checks"]) == len(rules["max_regression"]) + len(rules["max_increase"])


def test_the_deliberately_weak_configuration_fails_the_committed_gate(tmp_path):
    exit_code, payload = _gate(_evaluate("bad_baseline.yaml", tmp_path / "candidate.json"))
    assert exit_code == 1
    assert any(v.startswith("recall_at_5->recall_at_1 dropped") for v in payload["violations"])
