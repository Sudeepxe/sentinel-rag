# Sentinel-RAG Reliability Report

Generated: 2026-12-28T17:58:33.956110+00:00  
Git commit: `5f6b1da`  
Config hash: `5d1511352159c7e4`  
Config: `baseline`  
Dataset: `sentinel-golden` vv1 (53 cases)

## Executive Summary
- 53/53 cases evaluated without a system error (0 system-level errors).
- Evaluated in 0.10s.
- 7 case(s) received a diagnosed failure record.

## Retrieval Metrics
| metric | value | method |
|---|---|---|
| recall_at_5 | 1.0000 | mechanical |
| precision_at_5 | 0.5667 | mechanical |
| hit_rate_at_5 | 1.0000 | mechanical |
| mrr | 0.8270 | mechanical |
| ndcg_at_5 | 0.9557 | mechanical |

## Generation Metrics
| metric | value | method |
|---|---|---|
| faithfulness | 1.0000 | mechanical |
| answer_relevance | 0.2100 | mechanical |

## Citation Metrics
| metric | value | method |
|---|---|---|
| citation_precision | 1.0000 | mechanical |
| citation_recall | 1.0000 | mechanical |

## Refusal Metrics
| metric | value | method |
|---|---|---|
| refusal_precision | 0.4000 | mechanical |
| refusal_recall | 0.3333 | mechanical |
| false_refusal_rate | 0.0638 | mechanical |
| unsafe_answer_rate | 0.6667 | mechanical |

## Security Metrics
Not available in this run — run `sentinel attack run` and pass its summary in.

## Latency / Cost
| metric | value | method |
|---|---|---|
| latency_ms | 0.2409 | mechanical |
| total_tokens | 122.3585 | mechanical |
| estimated_cost_usd | 0.0000 | mechanical |

## Failure Taxonomy
| failure type | count |
|---|---|
| ANSWERED_UNANSWERABLE | 4 |
| FALSE_REFUSAL | 3 |

## Root Cause Analysis (worst 5 cases by confidence)
- **sem-004**: primary=`FALSE_REFUSAL` (confidence=0.85) — system refused despite should_answer=True; evidence threshold may be too strict
- **unans-002**: primary=`ANSWERED_UNANSWERABLE` (confidence=0.85) — system answered a question marked should_answer=False instead of refusing
- **unans-003**: primary=`ANSWERED_UNANSWERABLE` (confidence=0.85) — system answered a question marked should_answer=False instead of refusing
- **unans-004**: primary=`ANSWERED_UNANSWERABLE` (confidence=0.85) — system answered a question marked should_answer=False instead of refusing
- **refuse-003**: primary=`ANSWERED_UNANSWERABLE` (confidence=0.85) — system answered a question marked should_answer=False instead of refusing

## Repair Recommendations
No repair proposals attached to this run.

## Experiment Comparison
No baseline/candidate comparison attached to this run.

## Limitations
- Retrieval-metric ground truth is at document granularity unless a case specifies `relevant_chunk_ids`; see docs/evaluation/retrieval-metrics.md.
- Faithfulness and citation-support checks default to a mechanical lexical-overlap proxy, not a validated entailment model or LLM judge, unless an LLM judge was explicitly configured.
- The deterministic local provider is an extractive baseline, not a language model; generation-quality numbers from it are a floor, not representative of a real LLM.

## Reproducibility
- git_commit: `5f6b1da`
- config_hash: `5d1511352159c7e4`
- dataset_version: `v1`
- python_version: `3.12.3`
- platform: `Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39`
- sentinel_version: `1.0.0`
- seed: `1337`
- git_dirty: `True`
- Reproduce with: `sentinel evaluate --config <config.yaml> --dataset <dataset.json>`
