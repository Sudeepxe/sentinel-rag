"""The README's quick start, run through the command line."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from sentinel.cli.main import app

ROOT = Path(__file__).resolve().parent.parent.parent
CONFIGS = ROOT / "configs/experiments"
SMOKE = str(ROOT / "tests/fixtures/smoke_dataset.json")


@pytest.fixture
def cli(tmp_path, monkeypatch):
    """Run from a copy of the inputs, so nothing is written to the repository."""
    (tmp_path / "configs").symlink_to(ROOT / "configs")
    (tmp_path / "datasets").symlink_to(ROOT / "datasets")
    monkeypatch.chdir(tmp_path)

    def run(*args: str, exit_code: int = 0):
        outcome = CliRunner().invoke(app, [*args, "--format", "json"])
        assert outcome.exit_code == exit_code, outcome.output
        return json.loads(outcome.stdout)

    return run


def test_doctor_accepts_the_repository(cli):
    assert cli("doctor")["golden_dataset_cases"] == 53


def test_diagnose_shows_the_published_example(cli):
    config = str(CONFIGS / "bad_baseline.yaml")
    failures = cli("diagnose", "--config", config, "--case-id", "sem-005")["failures"]
    assert failures[0]["primary"] == "WRONG_RANKING"


def test_repairs_match_the_published_decisions_apart_from_latency(cli):
    config = str(CONFIGS / "bad_baseline.yaml")
    proposals = cli("repair", "suggest", "--config", config)["proposals"]
    assert len(proposals) == 7
    lenient = Path("acceptance.yaml")
    lenient.write_text(
        "min_relative_improvement: {recall_at_5: 0.05}\n"
        "max_latency_regression_pct: 1000\n"  # sub-millisecond timings are noise
        "forbid_regression_metrics: [answer_relevance, citation_precision]\n"
    )
    accepted = []
    for proposal in proposals:
        repair = proposal["repair_id"]
        args = ["repair", "run", "--config", config, "--repair-id", repair, "--acceptance", str(lenient)]
        outcome = CliRunner().invoke(app, [*args, "--format", "json"])
        decision = json.loads(outcome.stdout)
        assert outcome.exit_code == (0 if decision["accepted"] else 1)
        if decision["accepted"]:
            accepted.append(repair)
    assert accepted == ["repair-missing_relevant_chunk-8662f707"]


def test_ablation_reports_marginal_effects(cli):
    stages = f"{CONFIGS / 'dense_only.yaml'},{CONFIGS / 'baseline.yaml'}"
    payload = cli("experiment", "ablation", "--stages", stages, "--metric", "mrr")
    assert payload["marginal_deltas"][0][1] is None
    assert payload["marginal_deltas"][1][1] == pytest.approx(0.0094, abs=1e-4)


def test_replay_and_report(cli):
    config = str(CONFIGS / "baseline.yaml")
    assert cli("replay", "--config", config, "--dataset", SMOKE, "--case", "smoke-001")["case_id"] == "smoke-001"
    outcome = CliRunner().invoke(app, ["report", "generate", "--config", config, "--out", "reports/run"])
    assert outcome.exit_code == 0, outcome.output
    assert all(Path(f"reports/run.{suffix}").stat().st_size for suffix in ("md", "json", "html"))
