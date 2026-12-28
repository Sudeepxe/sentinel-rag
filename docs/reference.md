# Command and API reference

[Documentation index](README.md)

Run commands from the repository root, because default paths are relative to it.

## Commands

| Command | Purpose |
|---|---|
| `sentinel doctor` | Check Python, git state and the golden dataset |
| `sentinel init [DIRECTORY]` | Create empty configuration, dataset and report folders |
| `sentinel dataset validate PATH` | Check a dataset against the schema |
| `sentinel dataset inspect PATH [--case-id ID]` | List cases, or show one |
| `sentinel evaluate --config FILE` | Run evaluation and diagnosis, then save the result. `--with-attacks` also records attack success, and `--out FILE` writes a copy |
| `sentinel diagnose --config FILE [--case-id ID]` | Print failure records |
| `sentinel replay --config FILE --dataset FILE --case ID` | Show one case's full trace |
| `sentinel repair suggest --config FILE` | Propose configuration changes |
| `sentinel repair run --config FILE --repair-id ID` | Test one repair and accept or reject it |
| `sentinel attack generate --dataset FILE --out FILE` | Build attacks, from 20 questions unless `--limit-cases` is set |
| `sentinel attack run --attacks FILE` | Run attacks and classify the outcomes. `--provider` and `--model` override `--config` |
| `sentinel experiment run --config FILE` | Same as `evaluate` |
| `sentinel experiment ablation --stages A,B,C` | Run configurations in order and show each one's effect |
| `sentinel compare --baseline ID --candidate ID` | Compare two saved results, with 95% intervals |
| `sentinel gate --baseline ID --candidate ID` | Fail when a candidate regresses too far, or cannot be checked |
| `sentinel benchmark` | Evaluate the baseline and rewrite `reports/latest.*` |
| `sentinel report generate --config FILE --out PREFIX` | Write Markdown, JSON and HTML reports |

Most commands accept `--format json`. `repair run` and `gate` exit with code 1 when
they reject, so they can stop a CI job. `evaluate` and `attack run` exit with code 2 when
some cases or attacks could not run. [Engineering](engineering.md#the-regression-gate)
explains the gate's rules.

`openai` and `anthropic` need a model name:

```bash
sentinel attack run --attacks /tmp/attacks.json --provider openai --model gpt-4o-mini
```

## Make targets

| Target | What it runs |
|---|---|
| `make install` | Creates `.venv` and installs the `dev` extra |
| `make dev` | Also installs the embeddings, provider and observability extras |
| `make test` | All tests |
| `make check` | Ruff, mypy, Bandit and the tests |
| `make gate` | Evaluates the baseline and runs the regression gate |
| `make verify` | Reruns all experiments and compares them with the committed results |
| `make audit` | Checks `uv.lock` for known vulnerabilities (needs `uv`) |
| `make experiments` | All ten experiments, overwriting the committed summary |
| `make reproduce` | `check`, then the dataset, benchmark and experiments |
| `make serve` | The API on port 8000, with reload |
| `make docker-build` | The Docker image |
| `make docker-test` | Builds the image, then runs the gate and the API in it |

## HTTP API

```bash
uvicorn sentinel.api.main:app --port 8000
```

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Health check |
| POST | `/datasets` | Validate a dataset file |
| POST | `/evaluations` | Run and save an evaluation |
| GET | `/evaluations/{experiment_id}` | Read a saved result |
| GET, POST | `/experiments` | List results, or run an evaluation |
| GET | `/experiments/{experiment_id}` | Read a saved result |
| POST | `/attacks` | Generate and run attacks |
| POST | `/diagnose` | Return failure records |
| POST | `/repair` | Return repair proposals |
| GET | `/reports/{experiment_id}` | Read `reports/{experiment_id}.md` |

Running a repair, comparing, gating and replaying are available only in the CLI.

```bash
curl -X POST localhost:8000/evaluations \
  -H 'content-type: application/json' \
  -d '{"config_path": "configs/experiments/baseline.yaml"}'
```

Interactive documentation is served at `/docs`. The API has no authentication and
opens file paths given in requests, so keep it on a trusted network.

## Configuration

An experiment file sets `name`, `dataset_path`, `seed`, `retrieval` and `generation`.

| `retrieval` setting | Default | Meaning |
|---|---|---|
| `strategy` | `hybrid_rrf` | `bm25`, `dense` or `hybrid_rrf` |
| `top_k` | `5` | Chunks returned |
| `chunk_size` | `400` | Words per chunk |
| `chunk_overlap` | `50` | Words shared by neighbouring chunks |
| `use_mmr` | `false` | Prefer varied chunks over near-duplicates |
| `mmr_lambda` | `0.5` | MMR balance: 1 is pure relevance |
| `use_reranker` | `false` | Reorder candidates by word overlap |
| `rerank_top_n` | `20` | Candidates given to the reranker |
| `query_rewrite` | `none` | `none`, `expansion`, `hyde`, `decompose` or `keyword` |
| `freshness_policy` | `no-preference` | Or `latest`, `highest-authority`, `latest-with-authority` |
| `metadata_filter` | `{}` | Exact matches on `source` or document metadata |

| `generation` setting | Default | Meaning |
|---|---|---|
| `provider` | `deterministic_local` | Or `openai`, `anthropic` |
| `model` | `sentinel-deterministic-v1` | Paid providers are refused without a real model name |
| `temperature` | `0.0` | Sent to OpenAI only. Anthropic's current SDK and models do not accept it |
| `max_context_chunks` | `5` | Chunks given to the generator |
| `refuse_below_evidence_score` | `0.15` | Offline generator's refusal threshold |

Paid providers need `pip install -e ".[providers]"` and an exported `OPENAI_API_KEY` or
`ANTHROPIC_API_KEY`. No published result uses them.

Two more files hold decision thresholds:

- `configs/experiments/acceptance_default.yaml`: at least 5% relative recall gain, at
  most 15% more latency, and no drop in answer relevance or citation precision.
- `configs/experiments/regression_gate.yaml`: the largest allowed changes for the gate.

## Evaluate your own system

Implement three methods, then pass the results to the evaluator:

```python
from sentinel.adapters.reference import ReferenceRAGAdapter
from sentinel.diagnosis.engine import DiagnosisEngine
from sentinel.evaluation.evaluator import CaseEvaluator
from sentinel.storage.dataset_store import load_dataset

case = load_dataset("datasets/golden/v1.json").cases[0]

system = ReferenceRAGAdapter()  # replace with your own RAGSystem subclass
system.ingest(case.documents)
retrieval = system.retrieve(case.question)
generation = system.generate(case.question, retrieval)

result = CaseEvaluator(top_k=5).evaluate(case, retrieval, generation)
failures = DiagnosisEngine().diagnose(case, result, system.full_ranking(case.question))
print(result.metrics["recall_at_5"].value, failures)
```

`ExperimentRunner`, the CLI and the API always create the reference pipeline, so they
cannot yet run another adapter. `full_ranking` is optional. Without it, a diagnosis
says that a document was missed, but not its rank.
