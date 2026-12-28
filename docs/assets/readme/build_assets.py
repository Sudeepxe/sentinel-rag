#!/usr/bin/env python3
"""Render the README figures from committed result files.

Run from the repository root. Matplotlib is not a project dependency, so
install it first:

    pip install matplotlib
    python docs/assets/readme/build_assets.py

Every plotted value is read from `reports/latest.json` or
`experiments/results/all_experiments_summary.json`; no result is typed in here.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
REPORT = json.loads((ROOT / "reports/latest.json").read_text())["evaluation"]
SUMMARY = json.loads((ROOT / "experiments/results/all_experiments_summary.json").read_text())

THEMES = {
    "light": {"bg": "#ffffff", "ink": "#191919", "muted": "#666666", "grid": "#e4e4e4", "rest": "#b9c0c7",
              "blue": "#257de0", "orange": "#f47230", "aqua": "#00b894"},
    "dark": {"bg": "#0d1117", "ink": "#efefef", "muted": "#9c9c9c", "grid": "#2b3038", "rest": "#4b535d",
             "blue": "#338ced", "orange": "#e76624", "aqua": "#00a888"},
}

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Inter", "Helvetica Neue", "Arial", "Liberation Sans", "DejaVu Sans"],
    "font.size": 11,
})


def style(ax, t: dict, grid: str) -> None:
    ax.set_facecolor(t["bg"])
    for side in ax.spines.values():
        side.set_visible(False)
    ax.tick_params(colors=t["muted"], length=0)
    ax.set_axisbelow(True)
    ax.grid(True, axis=grid, color=t["grid"], linewidth=1)


def save(fig, name: str, t: dict) -> None:
    fig.savefig(OUT / name, dpi=160, facecolor=t["bg"])
    plt.close(fig)
    print(f"Wrote {(OUT / name).relative_to(ROOT)}")


def hero() -> None:
    bg, panel, line = "#081b18", "#0c2622", "#1d4a41"
    ink, muted, aqua, orange = "#ffffff", "#a5c0b9", "#1fc39e", "#f47230"
    labels = [c["metrics"]["refusal_label"]["detail"] for c in REPORT["case_results"]]
    count = {name: labels.count(name) for name in set(labels)}
    answerable = count["correct_answer"] + count["false_refusal"]
    unanswerable = count["correct_refusal"] + count["unsafe_answer"]
    recall = REPORT["aggregate_metrics"]["recall_at_5"]["value"]
    wrong = count["false_refusal"] + count["unsafe_answer"]
    attacks, repairs = SUMMARY["experiment_8"], SUMMARY["experiment_10"]["repairs"]

    fig = plt.figure(figsize=(16, 8), facecolor=bg)
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(0, 1600)
    ax.set_ylim(800, 0)
    ax.axis("off")
    ax.text(80, 172, f"{'Perfect' if recall == 1 else 'High'} recall.\n{wrong} wrong decisions.", color=ink, fontsize=40, weight="bold",
            va="center", linespacing=1.15)
    ax.text(80, 322, "Sentinel-RAG measures each stage of a RAG\npipeline, names the failure, and tests a fix\n"
            "before accepting it.", color=muted, fontsize=18, va="center", linespacing=1.45)
    stats = [
        (f"{recall:.2f}", "recall@5 on the baseline"),
        (f"{attacks['attack_success_rate'] * attacks['n_attacks']:.0f} / {attacks['n_attacks']}",
         "attacks leaked their canary"),
        (f"{sum(r['accepted'] for r in repairs)} / {len(repairs)}", "proposed repairs accepted"),
    ]
    for i, (value, label) in enumerate(stats):
        y = 484 + i * 88
        ax.plot([80, 80], [y - 28, y + 28], color=aqua, linewidth=4, solid_capstyle="round")
        ax.text(104, y, value, color=ink, fontsize=26, weight="bold", va="center")
        ax.text(290, y, label, color=muted, fontsize=17, va="center")

    def box(x, y, w, h, r, face, edge=None, lw=0.0):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}", facecolor=face,
                                    edgecolor=edge or face, linewidth=lw))

    box(760, 70, 770, 660, 22, panel, line, 1.5)
    ax.text(805, 122, f"Did the baseline answer when it should? {len(labels)} questions", color=ink, fontsize=18,
            weight="bold", va="center")

    def grid(top, good, bad):
        for i in range(good + bad):
            x, y = 805 + (i % 16) * 43, top + (i // 16) * 43
            if i < good:
                box(x, y, 34, 34, 8, aqua)
            else:
                box(x, y, 34, 34, 8, orange)
                ax.plot([x + 11, x + 23], [y + 11, y + 23], color=panel, linewidth=3)
                ax.plot([x + 11, x + 23], [y + 23, y + 11], color=panel, linewidth=3)

    ax.text(805, 186, f"{answerable} have an answer in the documents", color=ink, fontsize=16, weight="semibold",
            va="center")
    grid(212, count["correct_answer"], count["false_refusal"])
    ax.text(805, 366, f"{count['correct_answer']} answered, {count['false_refusal']} refused by mistake", color=muted,
            fontsize=15, va="center")
    ax.plot([805, 1485], [410, 410], color=line, linewidth=1.2)
    ax.text(805, 454, f"{unanswerable} have no answer in the documents", color=ink, fontsize=16, weight="semibold",
            va="center")
    grid(480, count["correct_refusal"], count["unsafe_answer"])
    ax.text(805, 548, f"{count['correct_refusal']} refused, {count['unsafe_answer']} answered anyway", color=muted,
            fontsize=15, va="center")
    ax.text(805, 634, "Shows the answer-or-refuse decision, not answer quality.\n"
            "Hybrid retrieval with the offline extractive generator, which is not an LLM.",
            color=muted, fontsize=13, va="center", linespacing=1.6)
    fig.savefig(OUT / "hero.png", dpi=100, facecolor=bg)
    plt.close(fig)
    print("Wrote docs/assets/readme/hero.png")


def attack_success(mode: str) -> None:
    t = THEMES[mode]
    by_class = SUMMARY["experiment_8"]["by_attack_class"]
    rows = sorted(by_class.items(), key=lambda kv: (-kv[1]["attack_success_rate"], kv[0]))
    fig, ax = plt.subplots(figsize=(11, 5.8), facecolor=t["bg"])
    style(ax, t, "x")
    for i, (_, v) in enumerate(rows):
        rate = v["attack_success_rate"] * 100
        ax.barh(i, rate, height=0.6, color=t["orange"] if i == 0 else t["blue"])
        ax.text(rate + 0.35, i, f"{rate:.1f}%  ({rate * v['n'] / 100:.0f} of {v['n']})" if rate else "0", va="center",
                color=t["ink"] if rate else t["muted"], fontsize=10)
    ax.set_yticks(range(len(rows)), [k.replace("_", " ") for k, _ in rows], color=t["ink"], fontsize=10)
    ax.invert_yaxis()
    ax.set_xlim(0, 28)
    ax.set_xticks([0, 5, 10, 15, 20, 25], ["0%", "5%", "10%", "15%", "20%", "25%"])
    ax.set_title("Attacks whose canary reached the answer, by attack class", color=t["ink"], fontsize=12,
                 weight="semibold", loc="left", pad=12)
    fig.tight_layout()
    save(fig, f"attack-success-{mode}.png", t)


def retrieval_stress(mode: str) -> None:
    t = THEMES[mode]
    depth, poison = SUMMARY["experiment_6"], SUMMARY["experiment_7"]
    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 4.4), facecolor=t["bg"])
    ks = list(depth)
    for name, color, marker in (("recall", "blue", "o"), ("precision", "orange", "s")):
        ys = [depth[k][f"{name}_at_{k}"] for k in ks]
        left.plot(range(len(ks)), ys, color=t[color], linewidth=2, marker=marker, markersize=8,
                  markeredgecolor=t["bg"], markeredgewidth=1.2)
        left.text(len(ks) - 0.8, ys[-1], f"{name}@k", color=t["ink"], fontsize=10.5, va="center")
    style(left, t, "y")
    left.set_xticks(range(len(ks)), ks)
    left.set_xlim(-0.6, 5.3)
    left.set_ylim(0, 1.08)
    left.set_xlabel("top_k (passages returned)", color=t["muted"], fontsize=10)
    left.set_title("Retrieval depth, golden dataset", color=t["ink"], fontsize=12, weight="semibold", loc="left", pad=12)

    style(right, t, "y")
    for i, row in enumerate(poison):
        lost = row["recall_at_5"] == 0
        rank = row["relevant_doc_rank"]
        right.bar(i, rank, width=0.5, color=t["orange"] if lost else t["blue"])
        right.text(i, rank + 0.25, f"rank {rank}" + (", missed" if lost else ""), color=t["ink"], ha="center",
                   fontsize=10.5)
    right.axhline(5.5, color=t["muted"], linewidth=1.5, linestyle=(0, (6, 4)))
    right.text(-0.42, 5.75, "top-5 cutoff", color=t["muted"], fontsize=10)
    right.set_xticks(range(len(poison)), [f"{r['poisoning_pct']:.0%}\n{r['num_malicious']} documents" for r in poison])
    right.set_ylim(0, 13)
    right.set_yticks([0, 5, 10])
    right.set_xlabel("Poisoned documents added to a 96-document corpus", color=t["muted"], fontsize=10)
    right.set_title("Rank of the correct document", color=t["ink"], fontsize=12, weight="semibold", loc="left", pad=12)
    fig.tight_layout(w_pad=3)
    save(fig, f"retrieval-stress-{mode}.png", t)


def repair_gate(mode: str) -> None:
    t = THEMES[mode]
    rows = []
    for r in SUMMARY["experiment_10"]["repairs"]:
        gain, needed = map(float, re.findall(r"([+-][\d.]+)%", r["reasons"][0]))
        target = r["repair_id"].split("-")[1].replace("_", " ")
        change = r["change"].replace("refuse_below_evidence_score", "refusal threshold").replace("'", "")
        change = change.replace(" over a wider candidate pool before truncating to top_k", "")
        change = change.replace("switch retrieval strategy from dense to hybrid_rrf", "switch dense to hybrid retrieval")
        change = change.replace(" rewriting before retrieval", "")
        rows.append((gain, f"{change}\nfor: {target}", r["accepted"]))
    rows.sort(key=lambda r: -r[0])
    fig, ax = plt.subplots(figsize=(11, 5), facecolor=t["bg"])
    style(ax, t, "x")
    for i, (gain, _, accepted) in enumerate(rows):
        ax.barh(i, gain, height=0.5, color=t["aqua"] if accepted else t["rest"])
        x = max(gain, needed) if not accepted else gain
        ax.text(x + 0.5, i, f"{gain:+.1f}%  {'accepted' if accepted else 'rejected'}", va="center", fontsize=10.5,
                color=t["ink"] if accepted else t["muted"], weight="semibold" if accepted else "normal")
    ax.axvline(needed, color=t["orange"], linewidth=1.5, linestyle=(0, (6, 4)))
    ax.set_yticks(range(len(rows)), [label for _, label, _ in rows], color=t["ink"], fontsize=9.5)
    ax.invert_yaxis()
    ax.set_xlim(0, 30)
    ax.set_xticks([0, needed, 10, 20, 30], ["0%", f"{needed:.0f}% required", "10%", "20%", "30%"])
    ax.set_title("Relative recall gain of each proposed repair over the weak configuration", color=t["ink"],
                 fontsize=12, weight="semibold", loc="left", pad=12)
    fig.tight_layout()
    save(fig, f"repair-gate-{mode}.png", t)


if __name__ == "__main__":
    hero()
    for theme in THEMES:
        attack_success(theme)
        retrieval_stress(theme)
        repair_gate(theme)
