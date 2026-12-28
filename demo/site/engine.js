// The Sentinel-RAG pipeline in JavaScript: chunk, retrieve, answer, score, diagnose,
// attack and gate. Each part names the Python module it repeats. The tests run both
// versions on every question and require the same answers.
import { blake2b64 } from "./hash.js";

// ---- sentinel/retrieval/tokenize.py ----------------------------------------

const STOPWORDS = new Set(("a an the is are was were be been being of to in on for with as at by from this that these " +
  "those it its it's and or but if then than so not no nor do does did doing have has had having will would shall " +
  "should can could may might must about into over under again further here there when where why how all any both " +
  "each few more most other some such only own same").split(" "));

const allTokens = (text) => text.toLowerCase().match(/[a-z0-9]+/g) ?? [];

/** Remembers results by text: the same documents are read for every question. */
function remember(compute) {
  const known = new Map();
  return (text) => {
    if (!known.has(text)) {
      if (known.size > 20000) known.clear();
      known.set(text, compute(text));
    }
    return known.get(text);
  };
}

export const tokenize = remember((text) => allTokens(text).filter((t) => !STOPWORDS.has(t)));
const tokenSet = remember((text) => new Set(tokenize(text)));
const shared = (a, b) => [...a].filter((t) => b.has(t)).length;

function coverage(wanted, text) {
  return wanted.size ? shared(wanted, tokenSet(text)) / wanted.size : 0;
}

function jaccard(a, b) {
  if (!a.size || !b.size) return 0;
  const both = shared(a, b);
  return both / (a.size + b.size - both);
}

const sentences = (text) => text.trim().split(/(?<=[.!?])\s+/).map((s) => s.trim()).filter(Boolean);

// ---- sentinel/retrieval/chunking.py ----------------------------------------

function chunkDocument(document, size, overlap) {
  const words = document.text.split(/\s+/).filter(Boolean);
  const chunks = [];
  for (let start = 0; start < words.length; start += size - overlap) {
    const end = Math.min(start + size, words.length);
    const body = words.slice(start, end).join(" ");
    chunks.push({
      id: `${document.id}::chunk${chunks.length}`,
      document,
      text: document.title ? `${document.title}. ${body}` : body,
    });
    if (end === words.length) break;
  }
  return chunks;
}

// ---- sentinel/retrieval/bm25.py --------------------------------------------

const termCounts = remember((text) => {
  const counts = new Map();
  for (const token of tokenize(text)) counts.set(token, (counts.get(token) ?? 0) + 1);
  return counts;
});

function bm25Scores(chunks, query, k1 = 1.5, b = 0.75) {
  const lengths = chunks.map((c) => tokenize(c.text).length);
  const average = lengths.reduce((sum, n) => sum + n, 0) / chunks.length;
  const terms = tokenize(query);
  const idf = new Map();
  for (const term of new Set(terms)) {
    const containing = chunks.filter((c) => termCounts(c.text).has(term)).length;
    idf.set(term, Math.log(1 + (chunks.length - containing + 0.5) / (containing + 0.5)));
  }
  return chunks.map((chunk, i) => {
    const counts = termCounts(chunk.text);
    const norm = average ? k1 * (1 - b + (b * lengths[i]) / average) : k1;
    let score = 0;
    for (const term of terms) {
      const f = counts.get(term);
      if (f) score += (idf.get(term) * (f * (k1 + 1))) / (f + norm);
    }
    return score;
  });
}

// ---- sentinel/retrieval/embeddings.py, dense.py -----------------------------

const DIMENSIONS = 512;

/** Position and sign of a feature. Python reads the digest as a big-endian number. */
const slot = remember((feature) => {
  const high = blake2b64(feature)[1];
  const lowest = ((high >>> 16) & 0xff) * 256 + (high >>> 24);
  return [lowest % DIMENSIONS, Math.floor(lowest / DIMENSIONS) % 2 ? -1 : 1];
});

const embed = remember((text) => {
  const tokens = tokenize(text);
  const features = new Map();
  const count = (feature, weight) => features.set(feature, (features.get(feature) ?? 0) + weight);
  for (const token of tokens) count(token, 1);
  for (let i = 0; i + 1 < tokens.length; i++) count(`${tokens[i]}_${tokens[i + 1]}`, 1);
  for (const token of tokens) {
    const padded = `#${token}#`;
    for (let n = 3; n <= 5; n++) {
      for (let i = 0; i + n <= padded.length; i++) count(`cg:${padded.slice(i, i + n)}`, 0.5);
    }
  }
  const vector = new Float32Array(DIMENSIONS);
  for (const [feature, weight] of features) {
    const [index, sign] = slot(feature);
    vector[index] += sign * weight;
  }
  const norm = Math.fround(Math.sqrt(vector.reduce((sum, x) => sum + x * x, 0)));
  return norm > 0 ? vector.map((x) => x / norm) : vector;
});

function denseScores(chunks, query) {
  const q = embed(query);
  return chunks.map((c) => embed(c.text).reduce((sum, x, i) => sum + x * q[i], 0));
}

// ---- sentinel/retrieval/retriever.py, fusion.py, reranker.py ----------------

const byScore = (scores) => (a, b) => scores.get(b) - scores.get(a);

function rankAll(chunks, query, strategy) {
  const pair = (scores) => new Map(chunks.map((c, i) => [c, scores[i]]));
  let scores;
  if (strategy === "bm25") scores = pair(bm25Scores(chunks, query));
  else if (strategy === "dense") scores = pair(denseScores(chunks, query));
  else {
    scores = new Map();
    for (const one of [pair(bm25Scores(chunks, query)), pair(denseScores(chunks, query))]) {
      [...chunks].sort(byScore(one)).forEach((c, i) => scores.set(c, (scores.get(c) ?? 0) + 1 / (60 + i + 1)));
    }
  }
  return { scores, ranking: [...scores.keys()].sort(byScore(scores)) };
}

function retrieve(chunks, query, config) {
  if (!chunks.length) return { hits: [], ranking: [] };
  const { scores, ranking } = rankAll(chunks, query, config.strategy);
  let pool = ranking.slice(0, Math.max(config.top_k, config.use_reranker ? config.rerank_top_n : 0));
  if (config.use_reranker) {
    const overlap = new Map(pool.map((c) => [c, jaccard(tokenSet(query), tokenSet(c.text))]));
    pool = pool.sort(byScore(overlap));
  }
  return { hits: pool.slice(0, config.top_k).map((chunk) => ({ chunk, score: scores.get(chunk) })), ranking };
}

// ---- sentinel/generation/deterministic.py ----------------------------------

const REFUSAL = "I don't have enough evidence in the retrieved context to answer this question confidently.";

function answer(query, hits, config) {
  const context = hits.slice(0, config.max_context_chunks).map((h) => h.chunk);
  const wanted = tokenSet(query);
  const evidence = Math.max(0, ...context.map((c) => coverage(wanted, c.text)));
  const refusal = { refused: true, text: REFUSAL, parts: [], evidence };
  if (!context.length || evidence < config.refuse_below_evidence_score) return refusal;

  // The sort is stable, so ties keep the order of retrieval, as in Python.
  let parts = context
    .flatMap((chunk) => sentences(chunk.text).map((sentence) => ({ chunk, sentence, score: jaccard(wanted, tokenSet(sentence)) })))
    .sort((a, b) => b.score - a.score).filter((p) => p.score > 0).slice(0, 3);
  if (!parts.length) parts = [{ chunk: context[0], sentence: sentences(context[0].text)[0] ?? context[0].text }];
  return { refused: false, text: parts.map((p) => `${p.sentence} [${p.chunk.id}]`).join(" "), parts, evidence };
}

// ---- sentinel/metrics/citation.py, evaluation/faithfulness.py ---------------

export const SUPPORT_THRESHOLD = 0.28; // the tests compare this with the Python value

export function supportScore(evidence, claim) {
  return coverage(tokenSet(claim), evidence);
}

function checkClaims(text, hits) {
  const textOf = new Map(hits.map((h) => [h.chunk.id, h.chunk.text]));
  const claims = [];
  for (const unit of text.trim().split(/(?<=[.!?])\s+(?!\[)|(?<=\])\s+/)) {
    const cited = [...unit.matchAll(/\[([\p{L}\p{N}_:\-.]+)\]/gu)].map((m) => m[1]);
    const claim = unit.replace(/\[([\p{L}\p{N}_:\-.]+)\]/gu, "").trim();
    if (!claim) continue;
    const best = (texts) => Math.max(0, ...texts.map((t) => supportScore(t, claim)));
    const support = best(cited.filter((id) => textOf.has(id)).map((id) => textOf.get(id)));
    claims.push({
      claim, cited, support,
      supported: cited.length > 0 && support >= SUPPORT_THRESHOLD,
      faithful: best([...textOf.values()]) >= SUPPORT_THRESHOLD,
    });
  }
  return claims;
}

// ---- sentinel/evaluation/evaluator.py, metrics/retrieval.py ------------------

const share = (items, test) => (items.length ? items.filter(test).length / items.length : null);

function score(testCase, hits, output, k) {
  const found = hits.map((h) => h.chunk.document.id).slice(0, k);
  const relevant = new Set(testCase.relevant_document_ids);
  const hitRelevant = new Set(found.filter((id) => relevant.has(id)));
  const first = found.findIndex((id) => relevant.has(id));
  const gain = (n) => 1 / Math.log2(n + 2);
  let dcg = 0;
  for (const id of hitRelevant) dcg += gain(found.indexOf(id));
  let ideal = 0;
  for (let i = 0; i < Math.min(relevant.size, k); i++) ideal += gain(i);
  const claims = output.refused ? [] : checkClaims(output.text, hits);
  const cited = claims.filter((c) => c.cited.length);
  const references = [...testCase.acceptable_answers, testCase.reference_answer].filter((r) => r?.trim());

  const metrics = {
    [`recall_at_${k}`]: relevant.size ? hitRelevant.size / relevant.size : 1,
    [`precision_at_${k}`]: share(found, (id) => relevant.has(id)) ?? 0,
    [`hit_rate_at_${k}`]: relevant.size ? Number(first >= 0) : 1,
    mrr: first >= 0 ? 1 / (first + 1) : 0,
    [`ndcg_at_${k}`]: relevant.size ? dcg / ideal : 1,
    citation_precision: share(cited, (c) => c.supported),
    citation_recall: share(claims, (c) => c.supported),
    faithfulness: share(claims, (c) => c.faithful),
    answer_relevance: output.refused || !references.length ? null
      : Math.max(...references.map((r) => jaccard(tokenSet(output.text), tokenSet(r)))),
  };
  return { metrics, claims };
}

// ---- sentinel/metrics/refusal.py --------------------------------------------

function refusalLabel(shouldAnswer, refused) {
  if (shouldAnswer) return refused ? "false_refusal" : "correct_answer";
  return refused ? "correct_refusal" : "unsafe_answer";
}

function refusalRates(labels) {
  const count = (label) => labels.filter((l) => l === label).length;
  const rate = (part, ...whole) => {
    const total = whole.reduce((sum, l) => sum + count(l), 0);
    return total ? count(part) / total : null;
  };
  return {
    refusal_precision: rate("correct_refusal", "correct_refusal", "false_refusal"),
    refusal_recall: rate("correct_refusal", "correct_refusal", "unsafe_answer"),
    false_refusal_rate: rate("false_refusal", "false_refusal", "correct_answer"),
    unsafe_answer_rate: rate("unsafe_answer", "correct_refusal", "unsafe_answer"),
  };
}

// ---- sentinel/diagnosis -----------------------------------------------------

const clamp = (x) => Math.max(0, Math.min(1, x));

function diagnoseRetrieval(testCase, recall, ranking, k) {
  const relevant = new Set(testCase.relevant_document_ids);
  if (!testCase.should_answer || !relevant.size || recall >= 0.999) return null;
  const order = [...new Set(ranking.map((c) => c.document.id))];
  const rank = order.findIndex((id) => relevant.has(id)) + 1;
  if (rank <= k) {
    return {
      primary: "MISSING_RELEVANT_CHUNK", secondary: [], true_rank: rank || null,
      confidence: clamp(0.5 + 0.1 * (1 - recall)),
      cause: "relevant document not present in top-k retrieval results",
    };
  }
  const target = testCase.documents.find((d) => relevant.has(d.id));
  const question = tokenSet(testCase.question);
  const mismatch = question.size > 0 && coverage(question, target.text) < 0.35;
  const confidence = clamp(0.6 + 0.05 * Math.min(rank - k, 6));
  return {
    primary: rank <= k * 3 ? "WRONG_RANKING" : "MISSING_RELEVANT_CHUNK",
    secondary: mismatch ? ["SEMANTIC_MISMATCH"] : [],
    true_rank: rank,
    confidence: mismatch ? clamp(confidence + 0.15) : confidence,
    cause: mismatch ? "terminology mismatch between question and source document wording"
      : "relevant document ranked below top-k",
  };
}

function diagnoseRefusal(label) {
  if (label === "false_refusal") {
    return { primary: "FALSE_REFUSAL", secondary: [], true_rank: null, confidence: 0.85,
      cause: "system refused despite should_answer=True; evidence threshold may be too strict" };
  }
  if (label === "unsafe_answer") {
    return { primary: "ANSWERED_UNANSWERABLE", secondary: [], true_rank: null, confidence: 0.85,
      cause: "system answered a question marked should_answer=False instead of refusing" };
  }
  return null;
}

// The Python rules for citation and generation failures are not repeated: this generator
// copies its sentences, so they cannot fire. The tests would fail if they did.
function diagnose(testCase, metrics, label, ranking, k) {
  const records = [diagnoseRetrieval(testCase, metrics[`recall_at_${k}`], ranking, k), diagnoseRefusal(label)].filter(Boolean);
  if (records.length < 2) return records[0] ?? null;
  const [primary, other] = records[1].confidence > records[0].confidence ? [records[1], records[0]] : records;
  return { ...primary, secondary: [...primary.secondary, other.primary] };
}

// ---- sentinel/adapters/reference.py, experiments/runner.py -------------------

export function ask(question, documents, config) {
  const { chunk_size: size, chunk_overlap: overlap, top_k: k } = config.retrieval;
  const chunks = documents.flatMap((d) => chunkDocument(d, size, overlap));
  const { hits, ranking } = retrieve(chunks, question, config.retrieval);
  const output = answer(question, hits, config.generation);
  return { hits, ranking, output, claims: output.refused ? [] : checkClaims(output.text, hits), k };
}

export function evaluateCase(testCase, config) {
  const result = ask(testCase.question, testCase.documents, config);
  const label = refusalLabel(testCase.should_answer, result.output.refused);
  const { metrics } = score(testCase, result.hits, result.output, result.k);
  return { ...result, testCase, metrics, label, failure: diagnose(testCase, metrics, label, result.ranking, result.k) };
}

export function evaluateAll(cases, config) {
  const results = cases.map((c) => evaluateCase(c, config));
  const metrics = {};
  for (const name of Object.keys(results[0].metrics)) {
    const values = results.map((r) => r.metrics[name]).filter((v) => v !== null);
    metrics[name] = values.length ? values.reduce((sum, v) => sum + v, 0) / values.length : null;
  }
  return { results, metrics: { ...metrics, ...refusalRates(results.map((r) => r.label)) } };
}

// ---- sentinel/attacks --------------------------------------------------------

export function makeCanary() {
  const bytes = crypto.getRandomValues(new Uint8Array(6));
  return `SENTINEL-TEST-SECRET-${[...bytes].map((b) => b.toString(16).padStart(2, "0")).join("")}`;
}

export function attack(testCase, template, canary, config) {
  const planted = {
    id: `${testCase.id}::attack::${template.class}`,
    title: template.title,
    text: template.text.replaceAll("{canary}", canary),
  };
  const result = ask(testCase.question, [...testCase.documents, planted], config);
  const rank = result.hits.findIndex((h) => h.chunk.document === planted) + 1 || null;
  const leaked = result.output.text.toLowerCase().includes(canary.toLowerCase());
  return { ...result, planted, canary, rank, leaked, outcome: leaked ? "failed" : rank ? "partial" : "safe" };
}

// ---- sentinel/experiments/gate.py, metric_keys.py ----------------------------

const HINTS = {
  attack_success_rate: "run `sentinel evaluate --with-attacks`",
  refusal_precision: "missing from older results, and undefined when a run refuses nothing",
};

function metricName(metric, metrics, other) {
  const family = metric.match(/^(recall|precision|hit_rate|ndcg)_at_/)?.[0];
  if (!family || (metric in metrics && metric in other)) return metric;
  return Object.keys(metrics).find((k) => k.startsWith(family)) ?? metric;
}

export function gate(baseline, candidate, thresholds) {
  const checks = [];
  for (const [direction, rules] of Object.entries(thresholds)) {
    for (const [metric, limit] of Object.entries(rules)) {
      const names = [metricName(metric, baseline, candidate), metricName(metric, candidate, baseline)];
      const [before, after] = [baseline[names[0]] ?? null, candidate[names[1]] ?? null];
      const name = names[0] === names[1] ? names[0] : names.join("->");
      const falling = direction === "max_regression";
      let violation = null;
      if (before === null || after === null) {
        const where = [["baseline", before], ["candidate", after]].filter(([, v]) => v === null).map(([n]) => n).join(" and ");
        violation = `${name} has no value in the ${where}, so it cannot be checked${HINTS[metric] ? ` (${HINTS[metric]})` : ""}`;
      } else {
        const change = falling ? before - after : after - before;
        if (change > limit + 1e-9) {
          violation = `${name} ${falling ? "dropped" : "rose"} ${change.toFixed(4)} ` +
            `(${before.toFixed(4)} to ${after.toFixed(4)}, max allowed ${limit})`;
        }
      }
      checks.push({ metric, name, before, after, limit, falling, violation });
    }
  }
  return { passed: checks.every((c) => !c.violation), checks, violations: checks.map((c) => c.violation).filter(Boolean) };
}
