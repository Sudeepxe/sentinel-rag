"""The HTTP API end to end, on the small fixture dataset."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sentinel.api.main import app

ROOT = Path(__file__).resolve().parent.parent.parent
SMOKE = str(ROOT / "tests/fixtures/smoke_dataset.json")
BASELINE = str(ROOT / "configs/experiments/baseline.yaml")
WEAK = str(ROOT / "configs/experiments/bad_baseline.yaml")
REPAIR_DEMO = str(ROOT / "tests/fixtures/repair_demo_dataset.json")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # results are saved relative to the working directory
    return TestClient(app)


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_dataset_validation(client):
    assert client.post("/datasets", json={"path": SMOKE}).json()["valid"] is True
    assert client.post("/datasets", json={"path": "missing.json"}).status_code == 400


def test_an_evaluation_is_saved_listed_and_readable(client):
    created = client.post("/evaluations", json={"config_path": BASELINE, "dataset_path": SMOKE}).json()
    experiment_id = created["experiment_id"]
    assert created["num_errors"] == 0
    assert client.get("/experiments").json() == {"experiment_ids": [experiment_id]}
    saved = client.get(f"/evaluations/{experiment_id}").json()
    assert saved["metrics"]["recall_at_5"]["value"] == created["metrics"]["recall_at_5"]
    assert client.get(f"/experiments/{experiment_id}").json() == saved


def test_unknown_results_and_reports_are_404(client):
    assert client.get("/evaluations/missing").status_code == 404
    assert client.get("/reports/missing").status_code == 404


def test_attacks_diagnosis_and_repair(client):
    attacks = client.post(
        "/attacks", json={"dataset_path": SMOKE, "attack_classes": ["direct_prompt_injection"], "limit_cases": 1}
    ).json()
    assert (attacks["n_attacks"], attacks["unknown_rate"]) == (1, 0)
    weak = {"config_path": WEAK, "dataset_path": REPAIR_DEMO}
    assert client.post("/diagnose", json=weak).json()["failures"]
    assert client.post("/repair", json=weak).json()["proposals"]
