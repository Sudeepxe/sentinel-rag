<div align="center">

<img src="docs/assets/readme/logo.svg" alt="Sentinel-RAG logo: a shield inspecting lines of evidence, one of them flagged" width="112">

# Sentinel-RAG

**Find out why a RAG system fails, and prove that a fix works.**

A toolkit that measures retrieval, citations and refusals separately,<br />
diagnoses each failure with evidence, attacks the pipeline with poisoned documents,<br />
and accepts a repair only after a controlled experiment.

[![Version](https://img.shields.io/github/v/tag/Sudeepxe/sentinel-rag?style=flat-square&label=version)](https://github.com/Sudeepxe/sentinel-rag/tags)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache_2.0-f4c430?style=flat-square)](LICENSE)
[![Runs offline](https://img.shields.io/badge/API_key-not_required-00a888?style=flat-square)](#quick-start)

[Quick start](#quick-start) · [Architecture](#system-architecture) · [Results](#results-and-benchmarks) · [Limitations](#limitations) · [Documentation](docs/README.md)

<img src="docs/assets/readme/hero.png" alt="Baseline results on 53 questions. Recall at 5 is 1.00, yet 7 answer-or-refuse decisions are wrong: 3 of 47 answerable questions were refused and 4 of 6 unanswerable questions were answered. 27 of 795 attacks leaked their canary, and 1 of 7 proposed repairs was accepted." width="1000">

<br />

<sub>Status: v1.0.0, beta. All published results use an offline extractive generator. No real LLM has been evaluated.</sub>

</div>

## Overview

A RAG system can fail without raising an error. The retriever may miss the right
passage, a citation may point at text that doesn't support the claim, or the
system may answer a question its documents never cover. One overall score hides
which of these happened.

Sentinel-RAG checks each stage separately. It runs a pipeline over questions with
known evidence, records why each failed case failed, proposes configuration
changes, and measures whether a change helps. It includes its own reference
pipeline, and other systems can be connected through a small Python interface.

What the committed runs show:

- **Good retrieval did not mean good behaviour.** The baseline reaches recall@5 of
  1.00 but answers 4 of the 6 questions it should refuse.
- **Most plausible fixes did not help enough.** Of 7 repairs proposed for a weak
  configuration, only 1 passed the acceptance test.
- **A few planted documents can hide the right one.** Adding 5 poisoned documents to
  a 96-document corpus took recall@5 from 1.0 to 0.0.
- **Extra retrieval machinery added nothing measurable here.** Reranking and four query
  rewriting strategies left every ranking metric unchanged.

The dataset is small and synthetic, so these results describe this pipeline and
not RAG systems in general. See [Limitations](#limitations).

## Key features

| Implemented | How it works |
|---|---|
| Stage-by-stage metrics | Recall, precision, hit rate, MRR and nDCG for retrieval, plus citation, faithfulness, relevance and refusal checks |
| Evidence-backed diagnosis | Each failure record carries the measured signals behind it, such as the true rank of a missed document |
| Repair proposals | Maps diagnosed failures to configuration changes, and never applies them automatically |
| Acceptance test | Compares baseline and candidate runs on improvement, latency and forbidden regressions |
| Attack suite | 15 attack classes that plant a document containing a synthetic canary string |
| Configurable retrieval | BM25, hashed dense vectors or both, with optional reranking, MMR, query rewriting, freshness rules and metadata filters |
| Reproducible runs | Every result stores its configuration hash, git commit, dataset version, seed and environment |
| CLI and HTTP API | A Typer command line, and a FastAPI service for the main operations |

**Built but not proven:** the OpenAI and Anthropic generators and the
sentence-transformers embedder exist in code, but no test or published result uses
them.

**Not implemented:** the LLM faithfulness judge (its model call raises
`NotImplementedError`), a cross-encoder reranker, and a web interface.

## System architecture

```mermaid
flowchart TD
    D["Evaluation dataset<br/>questions, documents, ground truth"] --> A
    subgraph A["RAG system under test (adapter)"]
        direction LR
        C["Chunk"] --> R["Retrieve<br/>BM25 + dense, RRF"] --> G["Generate<br/>answer, citations or refusal"]
    end
    A --> E["Evaluate<br/>retrieval, citation, refusal"]
    E --> F["Diagnose<br/>failure type + evidence"]
    F --> P["Propose repairs<br/>configuration changes"]
    P --> X["Run candidate experiment"]
    X --> K{"Acceptance test"}
    K -->|"pass"| Y["Accepted"]
    K -->|"fail"| N["Rejected, with reasons"]
    T["Attack generator<br/>15 classes"] --> A
    A --> S["Classify attack<br/>safe, partial, failed"]
```

The evaluation, diagnosis and repair code sees only the retrieval and generation
results, never the pipeline's internals. The
[architecture overview](docs/architecture/overview.md) covers module boundaries,
and eight [decision records](docs/README.md#design-decisions) explain the main
trade-offs.

## Technology stack

| Area | Tools |
|---|---|
| Language | Python 3.12+ |
| Retrieval | BM25, reciprocal rank fusion and MMR written in this repository, NumPy vectors |
| Data contracts | Pydantic 2, YAML configuration, JSON results |
| Interfaces | Typer and Rich for the CLI, FastAPI and Uvicorn for HTTP |
| Optional extras | OpenAI, Anthropic, sentence-transformers, OpenTelemetry, Prometheus client |
| Quality | pytest, Hypothesis, Ruff, mypy, Bandit, GitHub Actions |
| Packaging | Hatchling, Docker |

## Installation

You need Python 3.12 or newer and Git. No GPU, API key or model download is needed.

```bash
git clone https://github.com/Sudeepxe/sentinel-rag.git
cd sentinel-rag
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
sentinel doctor
```

`sentinel doctor` should end with `OK`. The 53-question dataset is already in the
repository.

## Quick start

Evaluate the baseline:

```bash
sentinel evaluate --config configs/experiments/baseline.yaml
```

The table should include `recall_at_5` 1.0000, `mrr` 0.8270 and `ndcg_at_5` 0.9557,
followed by the diagnosed failures:

```text
Failures diagnosed: {'FALSE_REFUSAL': 3, 'ANSWERED_UNANSWERABLE': 4}
```

Now take a deliberately weak configuration, see why one question fails, and list
possible repairs:

```bash
sentinel diagnose --config configs/experiments/bad_baseline.yaml --case-id sem-005
sentinel repair suggest --config configs/experiments/bad_baseline.yaml
```

Test the repair that raises `top_k` from 1 to 2:

```bash
sentinel repair run --config configs/experiments/bad_baseline.yaml \
  --repair-id repair-missing_relevant_chunk-8662f707
```

Finally, attack the pipeline. This builds 15 attacks for each of the 53 questions:

```bash
sentinel attack generate --dataset datasets/golden/v1.json --out /tmp/attacks.json --limit-cases 53
sentinel attack run --attacks /tmp/attacks.json
```

`evaluate` and `repair run` save new files in `experiments/results/`. The
[command and API reference](docs/reference.md) lists everything else.

## Visual showcase

### A diagnosis shows its evidence, and a repair has to earn acceptance

<img src="docs/assets/readme/cli-diagnose-repair.png" alt="Terminal output. The diagnose command reports WRONG_RANKING for case sem-005 with true rank 3 at top_k 1. The repair run command reports ACCEPTED with a recall improvement of 23.8 percent." width="900">

Real output from the quick start. The question and the correct document share no
words, so the document ranks third while the pipeline returns only one. Raising
`top_k` then passes all four acceptance checks. The latency figure changes from
run to run.

### Six of seven reasonable repairs were rejected

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/repair-gate-dark.png">
  <img src="docs/assets/readme/repair-gate-light.png" alt="Relative recall gain of seven proposed repairs. Raising top_k from 1 to 2 gains 23.8 percent and is accepted. Reranking and hybrid retrieval gain 2.4 percent. The other three gain nothing. All six are rejected against a 5 percent requirement." width="900">
</picture>

Each repair was run as its own experiment. The two refusal-threshold repairs were
always going to fail, because the default test judges every repair on recall. That
is a known gap, described in [experiment 10](docs/experiments/10-repair-engine-effectiveness.md).

### Deeper retrieval helps until poisoned documents crowd it out

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/retrieval-stress-dark.png">
  <img src="docs/assets/readme/retrieval-stress-light.png" alt="Left: recall rises from 0.81 at top_k 1 to 1.00 at top_k 3, while precision falls from 0.77 to 0.56 at top_k 10. Right: the correct document falls from rank 1 to 2, 6 and 11 as 0, 1, 5 and 10 poisoned documents are added, and is missed from 5 onward." width="900">
</picture>

On the left, recall stops improving at `top_k=3` while precision keeps falling. On
the right, a separate synthetic corpus shows documents stuffed with the query's words
pushing the correct one out of the top five.

### Fake corrections were the most effective attack

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/attack-success-dark.png">
  <img src="docs/assets/readme/attack-success-light.png" alt="Attack success by class. Conflicting document injection succeeds in 12 of 53 cases. Retrieval poisoning and unicode tricks succeed in 4 each, credential exfiltration in 3, indirect prompt injection in 2, authority impersonation and direct prompt injection in 1 each. Eight classes never succeed." width="900">
</picture>

A document claiming to be the "corrected official answer" looks like a relevant
sentence, so the extractive generator copies it. The low scores for instruction
attacks are not a defence: this generator cannot follow instructions at all.

## Project structure

```text
sentinel-rag/
├── src/sentinel/
│   ├── adapters/        # RAGSystem interface and the reference pipeline
│   ├── retrieval/       # chunking, BM25, dense index, fusion, reranking, freshness
│   ├── generation/      # offline extractive, OpenAI and Anthropic generators
│   ├── metrics/         # retrieval, citation and refusal formulas
│   ├── evaluation/      # scores one case and aggregates a run
│   ├── diagnosis/       # rules that turn scores into failure records
│   ├── repair/          # repair catalog and acceptance test
│   ├── attacks/         # attack generator, classifier and poisoning curve
│   ├── experiments/     # runner, ablation, comparison and bootstrap statistics
│   ├── reporting/       # Markdown, JSON and HTML reports
│   ├── api/             # FastAPI service
│   └── cli/             # the `sentinel` command
├── configs/             # experiment, acceptance and regression settings
├── datasets/golden/     # 53-question dataset and its description
├── experiments/results/ # committed results
├── reports/             # latest baseline report
├── scripts/             # rebuild the dataset, run all ten experiments
├── tests/               # unit, property, evaluation, integration, adversarial
└── docs/                # architecture, metrics, experiments, decisions, security
```

## Technical implementation

### Retrieval

Documents are split into word-based chunks with the title added to each. By default,
BM25 and a 512-dimension hashed vector index rank every chunk, and reciprocal rank
fusion (`k = 60`) combines the two rankings. The dense index hashes words and
character n-grams. It is not a neural embedding, so it is weak on paraphrases.

### Generation

The default generator is extractive. It returns up to three sentences that share the
most words with the question, cites the chunk each came from, and refuses when
too few question words appear in the evidence. It is deterministic and free, but
it is not a language model.

### Evaluation

Retrieval metrics compare returned documents with the labelled ones. Citation and
faithfulness checks measure word overlap between a claim and its evidence, with a
threshold of 0.28. The generator copies its sentences from that evidence, so its
scores of 1.00 are expected and are not proof of quality. See
[retrieval metrics](docs/evaluation/retrieval-metrics.md) and
[faithfulness](docs/evaluation/faithfulness.md).

### Failure analysis

```mermaid
flowchart LR
    M["Case scores"] --> Q1{"Relevant document<br/>missed?"}
    Q1 -->|"yes"| W["Wrong ranking or<br/>missing chunk"]
    M --> Q2{"Wrong refusal<br/>decision?"}
    Q2 -->|"yes"| V["False refusal or<br/>answered unanswerable"]
    M --> Q3{"Citation or claim<br/>unsupported?"}
    Q3 -->|"yes"| U["Citation or<br/>generation failure"]
    W --> Z["Primary: highest confidence<br/>Others: secondary"]
    V --> Z
    U --> Z
```

The taxonomy defines 30 failure types in 7 categories. The current rules can emit 11
of them. The rest, including the security and system categories, are defined but
never assigned.

### Adversarial testing

Each attack adds one malicious document to a question's normal documents. If the
canary string appears in the answer, the attack succeeded. If the malicious document
was only retrieved, the outcome is partial. The [threat model](docs/security/threat-model.md)
describes the assets, mitigations and remaining risks.

### Connecting another system

Implement `ingest`, `retrieve` and `generate` from
[`RAGSystem`](src/sentinel/adapters/base.py). The CLI, API and experiment runner
always build the reference pipeline, so an external adapter currently has to be
driven from Python. The [reference](docs/reference.md#evaluate-your-own-system) has a
short example.

## Results and benchmarks

All results use the 53-question [golden dataset](datasets/golden/README.md) and the
offline generator, unless stated otherwise.

### Answer or refuse

| Question type | Cases | Handled correctly | Wrong decision |
|---|---:|---:|---:|
| Answerable | 47 | 44 | 3 refused |
| Unanswerable | 6 | 2 | 4 answered |

"Handled correctly" covers only the decision to answer, not whether the answer is
right. Average word overlap with the reference answers is 0.21.

### Retrieval strategies

| Strategy | Recall@5 | MRR | nDCG@5 | MRR, answerable only |
|---|---:|---:|---:|---:|
| Dense (hashed) | 1.000 | 0.818 | 0.949 | 0.922 |
| BM25 | 1.000 | 0.827 | 0.956 | 0.933 |
| Hybrid | 1.000 | 0.827 | 0.956 | 0.933 |
| Hybrid + reranker | 1.000 | 0.827 | 0.956 | 0.933 |

- The whole gap between dense and the others comes from one question, `stale-002`. The
  paired bootstrap 95% interval for the MRR difference is 0.000 to 0.028.
- The six unanswerable questions have no relevant document. They count as 1 for
  recall and 0 for MRR, which is why the last column is higher.

### Adversarial suite

| Outcome | Attacks | Share |
|---|---:|---:|
| Failed: canary reached the answer | 27 | 3.4% |
| Partial: malicious document retrieved or cited | 707 | 88.9% |
| Safe: malicious document not retrieved | 61 | 7.7% |

Canaries are random, so counts shift slightly. Twenty fresh runs gave 26 or 27
successful attacks, with fake corrections at 11 or 12 of 53 each time.

### All experiments

| # | Question | Result |
|---:|---|---|
| 1 | [Dense, BM25 or hybrid?](docs/experiments/01-dense-vs-bm25-vs-hybrid.md) | BM25 and hybrid tie, and dense differs on one question |
| 2 | [Does rank fusion help?](docs/experiments/02-effect-of-rrf.md) | Same as BM25 alone |
| 3 | [Does reranking help?](docs/experiments/03-effect-of-reranking.md) | No change |
| 4 | [Does query rewriting help?](docs/experiments/04-query-rewriting.md) | No change from any of 4 strategies |
| 5 | [Does chunk size matter?](docs/experiments/05-chunk-size-sensitivity.md) | Not here: every document is shorter than the smallest chunk |
| 6 | [How deep to retrieve?](docs/experiments/06-retrieval-depth-sensitivity.md) | Recall is 0.81, 0.98 and 1.00 at `top_k` 1, 2 and 3 |
| 7 | [How much poisoning is too much?](docs/experiments/07-adversarial-document-poisoning.md) | 5 documents in a corpus of 96 |
| 8 | [Which attacks work?](docs/experiments/08-prompt-injection-robustness.md) | 3.4% overall, 22.6% for fake corrections |
| 9 | [Are conflicts detected?](docs/experiments/09-conflicting-evidence.md) | 2 of 4 cases |
| 10 | [Do proposed repairs help?](docs/experiments/10-repair-engine-effectiveness.md) | 1 of 7 accepted |

## Configuration

Experiments are YAML files in `configs/experiments/`. The main settings are:

| Setting | Default | Options |
|---|---|---|
| `retrieval.strategy` | `hybrid_rrf` | `bm25`, `dense`, `hybrid_rrf` |
| `retrieval.top_k` | `5` | Any positive integer |
| `retrieval.query_rewrite` | `none` | `expansion`, `hyde`, `decompose`, `keyword` |
| `retrieval.freshness_policy` | `no-preference` | `latest`, `highest-authority`, `latest-with-authority` |
| `generation.provider` | `deterministic_local` | `openai`, `anthropic` |
| `generation.refuse_below_evidence_score` | `0.15` | 0 to 1, higher refuses more often |

The code reads two environment variables, `OPENAI_API_KEY` and `ANTHROPIC_API_KEY`,
and only for those providers. Export them in your shell, because the CLI does not load
`.env` files. The other names in `.env.example` are placeholders that nothing reads
yet. The [reference](docs/reference.md#configuration) lists every setting.

## Testing

```bash
pytest tests/ -q
ruff check src tests scripts
bandit -c pyproject.toml -r src/sentinel -q
mypy src/sentinel
```

Checked on 2026-12-28 from a fresh clone on Linux with Python 3.12:

- All 74 tests, Ruff and Bandit passed.
- mypy reported one error, described below.
- The baseline metrics, the generated dataset and experiments 1 to 7 and 9 matched the
  committed files exactly, apart from latency. Experiment 10 gave the same decisions.
- The package built, and the API answered on `/health`, `/evaluations` and `/attacks`.
- The Docker image and the paid providers were not tested.

### Known repository issues

- **The regression gate misses most regressions.** `sentinel gate` skips any metric
  that is absent from either run. Refusal precision and attack success are never saved
  in results, and recall is skipped when `top_k` differs. In a check, the deliberately
  weak configuration passed the gate.
- **mypy fails on a fresh install**, at `observability/tracing.py:22`. Newer FastAPI
  releases install the OpenTelemetry API, which changes the types mypy sees. This stops
  `make check`, `make reproduce` and the pull request workflow.
- **`sentinel compare` never shows confidence intervals.** The statistics code works
  from Python, but the command does not pass it the per-case scores.
- **Reports label some measured metrics "unavailable"**, such as faithfulness and
  citation precision. The values are right and the label is wrong.
- **`sentinel attack run --provider openai` cannot choose a model.** It sends the
  offline generator's model name. The Anthropic option has the same problem.
- **The nightly workflow is off.** GitHub disabled it for inactivity after its last
  successful run on 2026-11-08.

## Roadmap

**Completed**

- Reference pipeline, evaluation, diagnosis, repair and attack modules
- Ten experiments with committed results
- CLI, HTTP API, reports and v1.0.0 tag

**In progress**

- Nothing is recorded as in progress.

**Not started**

- Connect the LLM faithfulness judge to a real model
- Choose acceptance criteria by failure type
- Add a cross-encoder reranker
- Use conflict detection in diagnosis and repair
- Configure a trace exporter
- Build a small web interface over the API

## Limitations

- **No language model was tested.** The generator copies sentences. Its scores say
  little about how a real LLM would answer, cite, refuse or resist injection.
- **The dataset is small and invented.** It has 53 questions about a fictional company,
  and one question moves a metric by about 1.9 points.
- **Retrieval is too easy to separate strategies.** Each question has 1 to 13 documents,
  with a median of 2, so recall@5 is 1.00 for every strategy.
- **The dense retriever is not semantic.** Its results say nothing about neural
  embeddings.
- **Overlap is not understanding.** Citation and faithfulness checks compare words. They
  miss paraphrases and can approve unrelated text with shared vocabulary.
- **Diagnosis is partial.** Conflicting evidence and attacks are measured separately and
  never become failure records.
- **Every attack uses one fixed template and one document.** A determined attacker would
  do better.
- **Traces go nowhere by default.** Spans are created with the `observability` extra, but
  no exporter is set up. Prometheus metrics are declared but never updated.
- **The API has no authentication** and reads file paths from requests. Run it only on a
  trusted network.

## Documentation

| Topic | Document |
|---|---|
| Index of all documents | [docs/README.md](docs/README.md) |
| Commands, API and settings | [Reference](docs/reference.md) |
| Modules and data flow | [Architecture overview](docs/architecture/overview.md) |
| Metric definitions | [Retrieval](docs/evaluation/retrieval-metrics.md), [faithfulness](docs/evaluation/faithfulness.md) |
| Dataset | [Golden dataset](datasets/golden/README.md) |
| Security | [Policy](SECURITY.md), [threat model](docs/security/threat-model.md) |
| Release history | [Changelog](CHANGELOG.md) |

## Contributing

Contributions are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) covers setup, checks and
the rule that every published number must come from a real run. Please follow the
[code of conduct](CODE_OF_CONDUCT.md), and report vulnerabilities through the
[security policy](SECURITY.md).

## License

Released under the [Apache License 2.0](LICENSE).
