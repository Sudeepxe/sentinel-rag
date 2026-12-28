# Sentinel-RAG documentation

[Back to the project README](../README.md)

## Start here

- [Command and API reference](reference.md): commands, endpoints, settings and how to evaluate your own system.
- [Architecture overview](architecture/overview.md): modules, data flow and the adapter interface.
- [Engineering](engineering.md): CI, the regression gate, reproducing results and security checks.
- [Demo](../demo/README.md): how the browser demo is built, checked and deployed.
- [Golden dataset](../datasets/golden/README.md): the 53 questions, their categories and overfitting risks.

## Evaluation

- [Retrieval metrics](evaluation/retrieval-metrics.md): definitions, granularity and how unanswerable questions count.
- [Faithfulness and citations](evaluation/faithfulness.md): what the overlap checks can and cannot show.

## Experiments

1. [Dense, BM25 and hybrid retrieval](experiments/01-dense-vs-bm25-vs-hybrid.md)
2. [Effect of reciprocal rank fusion](experiments/02-effect-of-rrf.md)
3. [Effect of reranking](experiments/03-effect-of-reranking.md)
4. [Query rewriting](experiments/04-query-rewriting.md)
5. [Chunk size](experiments/05-chunk-size-sensitivity.md)
6. [Retrieval depth](experiments/06-retrieval-depth-sensitivity.md)
7. [Document poisoning](experiments/07-adversarial-document-poisoning.md)
8. [Prompt injection and other attacks](experiments/08-prompt-injection-robustness.md)
9. [Conflicting evidence](experiments/09-conflicting-evidence.md)
10. [Repair effectiveness](experiments/10-repair-engine-effectiveness.md)

## Design decisions

1. [Adapter architecture](decisions/adr-001-adapter-architecture.md)
2. [Separate retrieval and evaluation](decisions/adr-002-separate-retrieval-and-evaluation.md)
3. [Deterministic local generator](decisions/adr-003-deterministic-local-provider.md)
4. [Multiple evaluation layers](decisions/adr-004-multiple-evaluation-layers.md)
5. [Evaluation gates in CI](decisions/adr-005-ci-evaluation-gates.md)
6. [Adversarial testing](decisions/adr-006-adversarial-testing.md)
7. [Confidence intervals](decisions/adr-007-statistical-confidence-intervals.md)
8. [Experiment-driven repairs](decisions/adr-008-experiment-driven-repairs.md)

New decisions start from the [template](decisions/adr-template.md).

## Security

- [Threat model](security/threat-model.md): assets, threats, mitigations and remaining risks.
- [Security policy](../SECURITY.md): reporting a vulnerability and using the attack suite responsibly.

## README figures

The charts in `docs/assets/readme/` are drawn from committed result files:

```bash
pip install matplotlib
python docs/assets/readme/build_assets.py
```

`cli-diagnose-repair.png` is a capture of real command output, not a generated chart.
