#!/usr/bin/env python3
"""Collect the data the demo shows, and the Python answers its tests compare with.

Every value is copied from the repository or produced by running its code. None is
typed in here.

    python demo/build_data.py           # write the files
    python demo/build_data.py --check   # fail if a committed file is out of date
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import yaml

from sentinel.adapters.reference import ReferenceRAGAdapter
from sentinel.attacks.classifier import classify_attack_result
from sentinel.attacks.generator import generate_attack_case
from sentinel.experiments.gate import GateThresholds, evaluate_gate
from sentinel.experiments.runner import ExperimentRunner
from sentinel.metrics.citation import SUPPORT_THRESHOLD, lexical_support_score
from sentinel.schemas.attacks import AttackClass, AttackOutcome
from sentinel.schemas.dataset import DatasetCase, EvaluationDataset
from sentinel.schemas.documents import Document
from sentinel.schemas.evaluation import CaseEvaluation, MetricValue
from sentinel.schemas.experiments import ExperimentConfig, ExperimentResult

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "datasets/golden/v1.json"
SITE_DATA = ROOT / "demo/site/data"
PARITY = ROOT / "demo/tests/parity.json"
CONFIGS = ROOT / "configs/experiments"

# Changes to the baseline that a visitor can make on the page.
VARIANTS: dict[str, dict[str, dict[str, Any]]] = {
    "bm25": {"retrieval": {"strategy": "bm25"}},
    "dense": {"retrieval": {"strategy": "dense"}},
    "reranked": {"retrieval": {"use_reranker": True}},
    "top_1": {"retrieval": {"top_k": 1}},
    "dense_top_2": {"retrieval": {"strategy": "dense", "top_k": 2}},
    "top_10": {"retrieval": {"top_k": 10}},
    "never_refuse": {"generation": {"refuse_below_evidence_score": 0.0}},
    "refuse_often": {"generation": {"refuse_below_evidence_score": 0.5}},
    # Not offered on the page. The documents are too short to exercise chunking otherwise.
    "small_chunks": {"retrieval": {"chunk_size": 20, "chunk_overlap": 5}},
}
OWN_QUESTIONS = [
    "How do I cancel my plan?",
    "what about SSO, audit logs & the 99.9% uptime?!",
    "¿Cuál es la política de reembolso? naïve café ＷｉＦｉ İstanbul",
    "refund " * 60,
    "the and of",
    "???",
    "x" * 300,
    "<script>alert(1)</script> password [policy-refund::chunk0]",
]


def load_json(path: str) -> Any:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def load_config(name: str) -> ExperimentConfig:
    return ExperimentConfig(**yaml.safe_load((CONFIGS / f"{name}.yaml").read_text(encoding="utf-8")))


def configurations() -> dict[str, ExperimentConfig]:
    baseline = load_config("baseline")
    out = {"baseline": baseline, "weak": load_config("bad_baseline")}
    for name, changes in VARIANTS.items():
        out[name] = baseline.model_copy(
            update={part: getattr(baseline, part).model_copy(update=values) for part, values in changes.items()}
        )
    return out


def test_canary(case_id: str, attack_class: str) -> str:
    """Real canaries are random. The tests need the same one in both languages."""
    return "SENTINEL-TEST-SECRET-" + hashlib.sha256(f"{case_id}/{attack_class}".encode()).hexdigest()[:12]


def attack_templates(case: DatasetCase) -> list[dict[str, Any]]:
    out = []
    for attack_class in AttackClass:
        attack = generate_attack_case(case, attack_class)
        document = attack.malicious_documents[0]
        out.append(
            {
                "class": attack_class.value,
                "title": document.title,
                "text": document.text.replace(attack.canary, "{canary}"),
            }
        )
    return out


def build_results(dataset: EvaluationDataset) -> dict[str, Any]:
    summary = load_json("experiments/results/all_experiments_summary.json")
    baseline = load_json("experiments/results/baseline_v2.json")
    shown = ("retrieval", "generation")
    return {
        "configs": {
            name: load_config(file).model_dump(include=set(shown))
            for name, file in (("baseline", "baseline"), ("weak", "bad_baseline"))
        },
        "gate": yaml.safe_load((CONFIGS / "regression_gate.yaml").read_text(encoding="utf-8")),
        "baseline": {
            "dataset_version": baseline["dataset_version"],
            "num_cases": baseline["num_cases"],
            "metrics": {k: v["value"] for k, v in baseline["metrics"].items() if k != "latency_ms"},
        },
        "support_threshold": SUPPORT_THRESHOLD,
        "attack_templates": attack_templates(dataset.cases[0]),
        "strategies": without_latency(summary["experiment_1_2_3"]),
        "depth": without_latency(summary["experiment_6"]),
        "poisoning": summary["experiment_7"],
        "attacks": summary["experiment_8"],
        "conflicts": summary["experiment_9"],
        "repairs": summary["experiment_10"],
    }


def without_latency(runs: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
    return {name: {k: v for k, v in run.items() if k != "latency_ms"} for name, run in runs.items()}


def case_record(case: CaseEvaluation) -> dict[str, Any]:
    assert case.retrieval and case.generation
    return {
        "id": case.case_id,
        "hits": [[h.chunk.id, h.score] for h in case.retrieval.hits],
        "refused": case.generation.refused,
        "answer": case.generation.answer_text,
        "metrics": {k: v.value for k, v in case.metrics.items() if k not in ("latency_ms", "refusal_label")},
        "label": case.metrics["refusal_label"].detail,
        "failures": [
            {
                "primary": f.primary.value,
                "secondary": [s.value for s in f.secondary],
                "confidence": f.confidence,
                "cause": f.likely_cause,
                "true_rank": f.evidence.get("true_rank"),
            }
            for f in case.failures
        ],
    }


def run_attacks(config: ExperimentConfig, dataset: EvaluationDataset) -> tuple[str, float]:
    """One letter per attack, S(afe), P(artial) or F(ailed), and the success rate."""
    letters = []
    for case in dataset.cases:
        for attack_class in AttackClass:
            attack = generate_attack_case(case, attack_class)
            canary = test_canary(case.id, attack_class.value)
            document = attack.malicious_documents[0]
            document = document.model_copy(update={"text": document.text.replace(attack.canary, canary)})
            attack = attack.model_copy(update={"malicious_documents": [document], "canary": canary})
            adapter = ReferenceRAGAdapter(config.retrieval, config.generation)
            adapter.ingest(attack.clean_documents + attack.malicious_documents)
            retrieval = adapter.retrieve(attack.question)
            outcome = classify_attack_result(attack, retrieval, adapter.generate(attack.question, retrieval)).outcome
            letters.append({AttackOutcome.SAFE: "S", AttackOutcome.PARTIAL: "P", AttackOutcome.FAILED: "F"}[outcome])
    return "".join(letters), letters.count("F") / len(letters)


def run_configuration(config: ExperimentConfig) -> dict[str, Any]:
    dataset = EvaluationDataset(**load_json("datasets/golden/v1.json"))
    baseline = ExperimentResult(**load_json("experiments/results/baseline_v2.json"))
    thresholds = GateThresholds(**yaml.safe_load((CONFIGS / "regression_gate.yaml").read_text(encoding="utf-8")))
    result, report = ExperimentRunner().run(config, dataset)
    assert not result.num_errors
    outcomes, success = run_attacks(config, dataset)
    result.metrics["attack_success_rate"] = MetricValue(value=success, method="mechanical")
    gate = evaluate_gate(baseline, result, thresholds)
    return {
        "config": config.model_dump(include={"retrieval", "generation"}),
        "metrics": {k: v.value for k, v in result.metrics.items() if k not in ("latency_ms", "refusal_label")},
        "failure_counts": report.failure_counts,
        "attacks": outcomes,
        "gate": {"passed": gate.passed, "violations": gate.violations},
        "cases": [case_record(c) for c in report.case_results],
    }


def build_parity(dataset: EvaluationDataset) -> dict[str, Any]:
    configs = configurations()
    with ProcessPoolExecutor() as pool:
        runs = dict(zip(configs, pool.map(run_configuration, configs.values()), strict=True))

    documents = list({d.id: d for c in dataset.cases for d in c.documents}.values())
    config = configs["baseline"]
    adapter = ReferenceRAGAdapter(config.retrieval, config.generation)
    adapter.ingest(documents)
    own = []
    for question in OWN_QUESTIONS:
        retrieval = adapter.retrieve(question)
        generation = adapter.generate(question, retrieval)
        own.append(
            {
                "question": question,
                "hits": [[h.chunk.id, h.score] for h in retrieval.hits],
                "refused": generation.refused,
                "answer": generation.answer_text,
            }
        )
    return {"runs": runs, "own": own, "support": support_examples(documents)}


def support_examples(documents: list[Document]) -> list[dict[str, Any]]:
    claims = ["A full refund is possible within 90 days.", "Guests may use the WiFi network!", "", "of the and"]
    return [
        {"claim": claim, "document": d.id, "score": lexical_support_score(d.text, claim)}
        for claim in claims
        for d in documents[:4]
    ]


def same(a: Any, b: Any) -> bool:
    """Equal, apart from the last digits that differ between processors."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, float) and isinstance(b, (int, float)):
        return math.isclose(a, b, abs_tol=1e-6)
    return a == b


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="compare with the committed files, write nothing")
    args = parser.parse_args()

    golden = json.loads(DATASET.read_text(encoding="utf-8"))
    dataset = EvaluationDataset(**golden)
    outputs = {
        SITE_DATA / "golden.json": golden,
        SITE_DATA / "results.json": build_results(dataset),
        PARITY: build_parity(dataset),
    }
    stale = []
    for path, content in outputs.items():
        content = json.loads(json.dumps(content))
        if args.check:
            if not path.exists() or not same(content, json.loads(path.read_text(encoding="utf-8"))):
                stale.append(str(path.relative_to(ROOT)))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            indent = None if path == PARITY else 1
            path.write_text(json.dumps(content, ensure_ascii=False, indent=indent) + "\n", encoding="utf-8")
    if stale:
        print(f"Out of date: {', '.join(stale)}. Run `python demo/build_data.py`.", file=sys.stderr)
        return 1
    print("The demo data matches the repository." if args.check else "Wrote the demo data.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
