# Sentinel-RAG demo

A static page where a visitor asks the reference pipeline a question, sees which stage
failed, tests a setting against the regression gate and attacks the pipeline with a
planted document. No server, account or API key.
[Open the demo](https://sudeepxe12-sentinel-rag.static.hf.space) · [Back to the project README](../README.md)

## What is real

| Part of the page | Source |
|---|---|
| Answers, retrieval, citation checks, diagnosis | Computed live in the browser |
| Regression gate | 53 questions and 795 attacks run live, compared with `baseline_v2.json` |
| Attacks | Run live, with a new random canary each time |
| Depth chart, search methods, repairs, attack totals, poisoning table | Copied from `experiments/results/` by `build_data.py` |
| Company, documents and secrets | Invented, from the [golden dataset](../datasets/golden/README.md) |

**No language model is used.** The generator is the project's offline extractive one, so
the page says nothing about how a real LLM would behave.

## How it works

```mermaid
flowchart LR
    G["datasets/golden<br/>experiments/results<br/>configs"] --> B["build_data.py"]
    P["Python pipeline"] --> B
    B --> J["site/data/"]
    B --> T["tests/parity.json<br/>Python's answers"]
    J --> S["Static page<br/>engine.js"]
    T -->|"engine.test.mjs"| S
    S -->|"deploy-demo.yml"| H["Hugging Face<br/>static Space"]
```

`site/engine.js` repeats the pipeline in JavaScript: chunking, BM25, hashed vectors, rank
fusion, the reranker, the generator, the metrics, the diagnosis rules, the attacks and the
gate. `site/hash.js` is the BLAKE2b hash that the vectors need.

Tests compare it with Python on every question under 11 configurations. Rankings, answers,
refusals, diagnoses, attack outcomes and gate messages must be identical, and scores must
agree to six decimals.

Left out of the browser version: MMR, query rewriting, freshness rules, metadata filters
and conflict detection. The two diagnosis rules for bad citations and unsupported claims
are also left out, because a generator that copies its evidence never triggers them.

## Run it locally

```bash
python3 -m http.server 8000 --directory demo/site
```

Then open <http://localhost:8000>. Opening `index.html` as a file does not work,
because browsers block module and data loading from `file://`.

## Check it

```bash
python demo/build_data.py --check          # data and Python answers are current
node --test demo/tests/engine.test.mjs     # JavaScript gives the Python answers
node demo/tests/browser_check.mjs http://localhost:8000/    # needs Playwright
```

CI runs all three on every pull request.

## Change it

- **The pipeline, dataset, configurations or results changed:** run
  `python demo/build_data.py`, then the tests. If they fail, `engine.js` needs the same change.
- **Deploy:** merge to `main`. `deploy-demo.yml` uploads `demo/site` and tests the public page.
  It needs a repository secret named `HF_TOKEN`.

## Hosting

The page runs on a Hugging Face static Space. These are free for every account, use no
compute and do not sleep. Creating Docker and CPU Gradio Spaces requires a paid plan
([documentation](https://huggingface.co/docs/hub/spaces-overview), checked 2026-12-28).
The project's HTTP API is not hosted: it has no authentication and opens file paths from
requests.

## Privacy and safety

- What a visitor types is never sent anywhere. The page's content security policy allows
  requests to its own address only.
- Input is limited to 300 characters for a question, 500 for a claim and 2,000 for a planted
  document, and is always shown as plain text.
- Canaries are random strings that begin with `SENTINEL-TEST-SECRET-`. They protect nothing.
