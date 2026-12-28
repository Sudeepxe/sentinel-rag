.PHONY: install dev lint typecheck security test test-unit test-integration test-adversarial \
        check gate verify audit dataset evaluate benchmark attack experiments reproduce serve api docker-build docker-test \
        docker-up clean

VENV := .venv
PY := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
CANDIDATE ?= /tmp/sentinel-candidate.json
PIP_AUDIT_VERSION := 2.10.1

install:
	python3.12 -m venv $(VENV)
	$(PIP) install --upgrade pip
	$(PIP) install -e ".[dev]"

dev: install
	$(PIP) install -e ".[dev,embeddings,providers,observability]"

lint:
	$(VENV)/bin/ruff check src tests scripts demo

format:
	$(VENV)/bin/ruff format src tests scripts

typecheck:
	$(VENV)/bin/mypy src/sentinel

security:
	$(VENV)/bin/bandit -c pyproject.toml -r src/sentinel -q

test:
	$(VENV)/bin/pytest tests/ -q

test-unit:
	$(VENV)/bin/pytest tests/unit tests/property tests/evaluation -q

test-integration:
	$(VENV)/bin/pytest tests/integration -q

test-adversarial:
	$(VENV)/bin/pytest tests/adversarial -q

check: lint typecheck security test

# Evaluate the baseline configuration and compare it with the committed result.
gate:
	$(VENV)/bin/sentinel evaluate --config configs/experiments/baseline.yaml --with-attacks --no-save --out $(CANDIDATE)
	$(VENV)/bin/sentinel gate --baseline experiments/results/baseline_v2.json --candidate $(CANDIDATE)

# Rerun all published experiments. Writes only to a temporary directory.
verify:
	$(PY) scripts/verify_reproduction.py

# Check every package in uv.lock against the public advisory databases.
audit:
	uv export --locked --all-extras --no-emit-project --quiet --output-file .audit-requirements.txt
	uvx pip-audit@$(PIP_AUDIT_VERSION) --requirement .audit-requirements.txt --disable-pip --require-hashes

dataset:
	$(PY) scripts/build_golden_dataset.py

evaluate:
	$(VENV)/bin/sentinel evaluate --config configs/experiments/baseline.yaml

benchmark:
	$(VENV)/bin/sentinel benchmark --config configs/experiments/baseline.yaml

attack:
	$(VENV)/bin/sentinel attack generate --dataset datasets/golden/v1.json --out /tmp/attacks.json
	$(VENV)/bin/sentinel attack run --attacks /tmp/attacks.json

experiments:
	$(PY) scripts/run_all_experiments.py

reproduce: check dataset benchmark experiments
	@echo "Reproduced: lint/typecheck/security/tests passed, dataset regenerated, benchmark + experiments re-run."

serve:
	$(VENV)/bin/uvicorn sentinel.api.main:app --reload --port 8000

docker-build:
	docker build -t sentinel-rag:latest .

docker-test: docker-build
	scripts/check_docker_image.sh sentinel-rag:latest

docker-up:
	docker compose up --build

clean:
	rm -rf $(VENV) .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage
	find . -name "__pycache__" -not -path "./.venv/*" -exec rm -rf {} +
