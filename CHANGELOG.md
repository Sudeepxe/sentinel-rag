# Changelog

All notable changes to this project are documented in this file.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Fixed

- `sentinel gate` skipped metrics it could not find, so a deliberately weak configuration passed. It now
  fails on anything it cannot check.
- `sentinel compare` shows bootstrap confidence intervals.
- `sentinel attack run` sent the offline model's name to paid providers. It now has `--model`, reads the
  generation settings in `--config`, and exits with code 2 if attacks could not run.
- The Anthropic generator failed with the current SDK, which no longer accepts `temperature`.
- Reports no longer label measured metrics as unavailable.

### Added

- `evaluate --with-attacks` and `--out`. Refusal rates and per-case scores in saved results.
- `make gate`, `verify`, `audit` and `docker-test`, a `uv.lock`, and CodeQL.
- Regression gate, published experiments and Docker image checked on every pull request.
- A browser demo in `demo/`, tested against the Python pipeline.

### Changed

- A configuration that names `openai` or `anthropic` without a model is refused.
- The Docker image runs as a non-root user, and Compose publishes ports on the local machine only.

## [1.0.0] - 2026-09-08

### Added

- Initial public release of Sentinel-RAG.
- Provider-agnostic RAG adapter interface (`ReferenceRAGAdapter`,
  `DeterministicTestAdapter`) with BM25, hashing-based dense retrieval,
  hybrid fusion (RRF), and MMR diversification.
- Deterministic local embedding and generation providers requiring no
  external API keys, plus pluggable OpenAI/Anthropic provider interfaces.
- Retrieval, citation, faithfulness, and refusal metrics with mechanical
  (non-LLM) and LLM-judge evaluation layers, explicitly labeled.
- Failure taxonomy and evidence-backed root-cause diagnosis engine.
- Rule-based repair engine with experiment-gated acceptance criteria.
- Reproducible experiment framework with bootstrap confidence intervals.
- Adversarial testing framework covering prompt injection, retrieval
  poisoning, context flooding, and citation manipulation, with a
  SAFE/PARTIAL/FAILED/UNKNOWN attack-outcome taxonomy.
- 53-case golden evaluation dataset spanning 16 categories.
- CLI (`sentinel ...`) covering dataset validation, evaluation, attacks,
  diagnosis, repair, experiments, benchmarking, and reporting.
- Optional FastAPI service exposing the same operations over HTTP.
- GitHub Actions CI with PR/nightly/release lanes and a regression gate.
- Architecture docs, ADRs, and a threat model.
- Exact-match metadata filtering on retrieval (`RetrievalConfig.metadata_filter`).
- OpenTelemetry tracing over the dataset-case -> retrieval -> generation ->
  evaluation -> diagnosis -> repair -> experiment chain, no-op when
  `opentelemetry-sdk` isn't installed (verified both ways in CI).

### Known limitations

See `README.md#limitations` and `docs/architecture/overview.md` for the
full, current list (LLM-judge faithfulness is an interface + versioned
prompt with the actual model call left as an explicit extension point,
not wired to a provider; no committed web UI in v1; pgvector is available
via `docker-compose.yml` for a production deployment but the shipped
`ReferenceRAGAdapter`/CLI use local JSON storage and do not require it).
