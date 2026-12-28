# Engineering

How the code, the published results and the dependencies are checked.
[Documentation index](README.md)

## What runs, and when

```mermaid
flowchart LR
    PR["Pull request<br/>or push to main"] --> CI["pr.yml<br/>lint, types, tests,<br/>gate, experiments, Docker"]
    PR --> SEC["security.yml<br/>CodeQL, package audit"]
    W["Every Monday"] --> SEC
    N["Every night"] --> NI["nightly.yml<br/>same checks on the<br/>newest dependencies"]
    D["Demo change<br/>on main"] --> H["deploy-demo.yml<br/>upload, then test<br/>the public page"]
    T["Version tag"] --> R["release.yml<br/>everything, locked"]
```

| Workflow | Job | What it proves |
|---|---|---|
| [`pr.yml`](../.github/workflows/pr.yml) | Lint, types and package | Ruff, mypy and Bandit pass, and the package builds |
| | Tests | The suite passes on Python 3.12 and 3.14 with at least 80% coverage |
| | Regression gate and published results | The baseline has not regressed, and all ten experiments still give the published numbers |
| | Docker image | The gate passes inside the image, and its API can evaluate and return a result |
| | Demo | The page shows the committed data, its pipeline gives the Python answers, and it works in a browser |
| [`security.yml`](../.github/workflows/security.yml) | CodeQL | Scans the Python code, the demo's JavaScript and the workflow files |
| | Known vulnerabilities | No public advisory affects a package in `uv.lock` |
| [`nightly.yml`](../.github/workflows/nightly.yml) | Newest dependencies | A new release of a dependency has not broken the code or moved a number |
| [`deploy-demo.yml`](../.github/workflows/deploy-demo.yml) | Upload, then test | The public demo serves the files on `main` and works without an account |
| [`release.yml`](../.github/workflows/release.yml) | Everything | A tagged version passes every check above except CodeQL and the demo |

Pull requests install exactly what `uv.lock` pins. No workflow uses an API key.

GitHub switches off scheduled workflows after 60 days without a commit. The gate and
the experiments therefore also run on every pull request. Nightly can be switched back
on from the repository's Actions tab.

## The regression gate

```bash
make gate
```

This evaluates the baseline configuration, attacks all 53 questions, and compares the
result with [`baseline_v2.json`](../experiments/results/baseline_v2.json). To check your
own change:

```bash
sentinel evaluate --config my_config.yaml --with-attacks --out /tmp/candidate.json
sentinel gate --baseline experiments/results/baseline_v2.json --candidate /tmp/candidate.json
```

The gate **fails closed**. A rule it cannot check counts as a failure:

| Situation | Outcome |
|---|---|
| A metric moves past its limit in [`regression_gate.yaml`](../configs/experiments/regression_gate.yaml) | Fails |
| A metric is missing from either result | Fails, and says which |
| Some cases crashed, so the averages leave them out | Fails |
| The results use different datasets | Fails |
| The thresholds file has no rules or a misspelled section | Fails |
| `top_k` differs, so one run has `recall_at_5` and the other `recall_at_1` | Compares each run at its own depth |

A test runs the deliberately weak configuration through the gate and requires a
rejection. It fails on recall, which drops from 1.00 to 0.79.

What the gate does not see:

- The generator copies its evidence, so citation precision is always 1.00 offline.
- It watches how many refusals were right, not how many unanswerable questions were
  answered. `unsafe_answer_rate` is saved in every result, but has no limit yet.

### Updating the baseline

Do this only when a change to the results is intended, and say why in the commit:

```bash
sentinel evaluate --config configs/experiments/baseline.yaml --with-attacks \
  --no-save --out experiments/results/baseline_v3.json
```

Then point the `Makefile`, `scripts/check_docker_image.sh` and
`tests/integration/test_regression_gate.py` at the new file. Keep the old one.
`baseline_v1.json` is the originally published result. `baseline_v2.json` has the same
metric values, apart from latency, plus refusal rates, attack success and per-case scores.

## Reproducing the published results

```bash
make verify
```

This takes seconds. It reruns all ten experiments and the baseline in a temporary
directory, then compares every number with the committed files. Two things may differ:

- **Latency** is not compared, because it belongs to the machine. That includes the
  latency check in experiment 10.
- **Attack counts** may move a little, because canaries are random and change how a
  planted document ranks. Successful attacks and every per-class count may differ by 3, and
  the totals of safe and partial outcomes by 12 of 795. In 200 runs on 2026-12-28 the
  largest differences were 2 and 8.

`make experiments` is different: it overwrites the committed summary.

## Comparing two runs

`sentinel compare` pairs the two runs question by question and shows a 95% bootstrap
interval for each difference. Results saved before this was added have no per-case
scores, so the command says so and shows no interval. Run-level rates, such as refusal
precision and attack success, have no per-case value and never get one.

## Test layers

| Layer | Folder | What it covers |
|---|---|---|
| Unit | `tests/unit` | Metrics, chunking, ranking, rewriting, schemas and the reproduction check |
| Property | `tests/property` | Metric bounds and citation rules on generated inputs |
| Evaluation | `tests/evaluation` | Faithfulness and refusal scoring |
| Integration | `tests/integration` | The gate, the CLI, the HTTP API, repairs and the paid providers |
| Adversarial | `tests/adversarial` | Attack generation and classification |

The OpenAI and Anthropic generators run through each vendor's real SDK against a stub
server on the same machine. That checks the request and how the reply is read. It says
nothing about how a real model answers.

## Security

- **Packages:** `make audit` checks every locked package, with all extras.
- **Code:** CodeQL and Bandit.
- **Workflows:** actions are pinned to full commit hashes. Tokens are read-only, apart
  from uploading CodeQL findings.
- **Secrets:** there is one, `HF_TOKEN`. Only `deploy-demo.yml` reads it, only on `main`, and
  only in the step that uploads the demo.
- **Image:** runs as a non-root user and contains only the locked packages, code,
  configurations and dataset.
- **Compose:** publishes ports on your own machine only, because the API has no
  authentication.
- **Updates:** Dependabot proposes one grouped update a month, after a seven-day wait.

## Changing things safely

- **Update a package:** `uv lock --upgrade-package NAME`, then `make check gate verify audit`.
- **Change retrieval, generation or scoring:** `make gate verify`. If a published number
  moves, the documentation that quotes it must change too. The demo repeats this code in
  JavaScript, so run `python demo/build_data.py` and its [tests](../demo/README.md#check-it) as well.
- **Add a gate rule:** add it to `regression_gate.yaml`. The metric must be in the
  baseline, or the gate will fail.
