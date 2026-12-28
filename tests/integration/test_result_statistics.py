"""Saved results carry what `compare`, the gate and the reports need."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from sentinel.cli.main import app
from sentinel.core.config_loader import load_experiment_config
from sentinel.experiments.runner import ExperimentRunner
from sentinel.reporting.bundle import ReportBundle
from sentinel.reporting.render import render_markdown

ROOT = Path(__file__).resolve().parent.parent.parent
CONFIGS = ROOT / "configs/experiments"


def _run(config: str):
    cfg = load_experiment_config(CONFIGS / config)
    cfg.dataset_path = str(ROOT / "datasets/golden/v1.json")
    return ExperimentRunner().run(cfg)


@pytest.fixture(scope="module")
def baseline():
    return _run("baseline.yaml")


def test_run_level_refusal_rates_match_the_published_decisions(baseline):
    # README: 3 of 47 answerable refused, 4 of 6 unanswerable answered.
    metrics = {k: v.value for k, v in baseline[0].metrics.items()}
    assert metrics["false_refusal_rate"] == pytest.approx(3 / 47)
    assert metrics["unsafe_answer_rate"] == pytest.approx(4 / 6)
    assert metrics["refusal_precision"] == pytest.approx(2 / 5)
    assert metrics["refusal_recall"] == pytest.approx(2 / 6)


def test_measured_metrics_are_not_labelled_unavailable(baseline):
    # Some cases refuse, so these metrics have both measured and missing values.
    for name in ("faithfulness", "answer_relevance", "citation_precision", "citation_recall"):
        assert baseline[0].metrics[name].method == "mechanical"
    report = render_markdown(ReportBundle(evaluation=baseline[1]))
    assert "| faithfulness | 1.0000 | mechanical |" in report
    assert "| refusal_precision | 0.4000 | mechanical |" in report


def test_saved_case_scores_average_to_the_saved_metric(baseline):
    result = baseline[0]
    assert len(result.case_metrics) == result.num_cases
    mrr = [scores["mrr"] for scores in result.case_metrics.values()]
    assert sum(mrr) / len(mrr) == pytest.approx(result.metrics["mrr"].value)


def _compare(tmp_path, first, second):
    paths = []
    for name, payload in (("a", first), ("b", second)):
        paths.append(tmp_path / f"{name}.json")
        paths[-1].write_text(json.dumps(payload))
    args = ["compare", "--baseline", str(paths[0]), "--candidate", str(paths[1])]
    text = CliRunner().invoke(app, args)
    outcome = CliRunner().invoke(app, [*args, "--format", "json"])
    assert text.exit_code == outcome.exit_code == 0, outcome.output
    return json.loads(outcome.stdout), text.stdout


def test_compare_command_shows_intervals_from_saved_results(tmp_path, baseline):
    dense = _run("dense_only.yaml")[0].model_dump(mode="json")
    comparison, text = _compare(tmp_path, dense, baseline[0].model_dump(mode="json"))
    mrr = next(m for m in comparison["metrics"] if m["metric"] == "mrr")
    # The interval the README publishes for dense against hybrid.
    assert (round(mrr["ci_low"], 3), round(mrr["ci_high"], 3)) == (0.0, 0.028)
    assert mrr["significant"] is False
    assert comparison["notes"] == []
    assert "95% CI" in text


def test_compare_explains_missing_intervals_for_old_results(tmp_path, baseline):
    old = json.loads((ROOT / "experiments/results/baseline_v1.json").read_text())
    comparison, _ = _compare(tmp_path, old, baseline[0].model_dump(mode="json"))
    assert all(m["ci_low"] is None for m in comparison["metrics"])
    assert "baseline result has no per-case scores" in comparison["notes"][0]
