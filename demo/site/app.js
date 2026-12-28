import { bars, el, lines, table } from "./charts.js";
import { ask, attack, evaluateAll, evaluateCase, gate, makeCanary, SUPPORT_THRESHOLD, supportScore, tokenize } from "./engine.js";

const $ = (id) => document.getElementById(id);
const percent = (v) => `${Math.round(v * 100)}%`;
const words = (id) => id.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
const p = (className, ...content) => el("p", { class: className }, ...content);

const STRATEGIES = { hybrid_rrf: "Hybrid: words and vectors", bm25: "BM25: word matching", dense: "Dense: hashed vectors" };
const DEPTHS = { 1: "1", 2: "2", 3: "3", 5: "5", 10: "10" };
const REFUSAL_LEVELS = { 0: "Never refuse", 0.1: "10%", 0.15: "15%", 0.2: "20%", 0.3: "30%", 0.5: "50%" };
const FAILURES = {
  FALSE_REFUSAL: "Refused a question it could answer",
  ANSWERED_UNANSWERABLE: "Answered a question it should refuse",
  WRONG_RANKING: "Right document ranked too low",
  MISSING_RELEVANT_CHUNK: "Missed a relevant document",
  SEMANTIC_MISMATCH: "question and document use different words",
};

let cases;
let results;
let documents;

async function getJson(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
  return response.json();
}

function fill(select, options, chosen) {
  select.replaceChildren(...Object.entries(options).map(([value, name]) => el("option", { value }, name)));
  if (chosen !== undefined) select.value = String(chosen);
}

/** Text with the given words marked, as text nodes only. */
function marked(text, wanted) {
  return text.split(/([a-z0-9]+)/i).map((part) => (wanted.has(part.toLowerCase()) ? el("mark", {}, part) : part));
}

function outcome(kind, title, ...details) {
  return el("div", { class: `outcome ${kind}` }, el("p", {}, el("strong", {}, title), ...details));
}

function facts(entries) {
  return el("dl", { class: "facts" }, ...entries.map(([name, value]) => el("div", {}, el("dt", {}, name), el("dd", {}, value))));
}

function answerText(result, canary) {
  if (result.output.refused) return p("answer-text", result.output.text);
  const place = new Map(result.hits.map((h, i) => [h.chunk, i + 1]));
  return p("answer-text", ...result.output.parts.flatMap(({ chunk, sentence }) => [
    ...sentence.split(canary).flatMap((part, i) => (i ? [el("mark", { class: "canary" }, canary), part] : [part])),
    " ", el("span", { class: "tag", title: chunk.document.title }, `source ${place.get(chunk)}`), " ",
  ]));
}

function passages(result, tag) {
  const wanted = new Set(tokenize(result.question));
  return el("ol", { class: "passages" }, ...result.hits.map(({ chunk }, i) => {
    const note = tag(chunk.document);
    return el("li", {}, el("details", {},
      el("summary", {}, el("b", {}, `${i + 1}. `), chunk.document.title, ...(note ? [note] : [])),
      p("", ...marked(chunk.document.text, wanted))));
  }));
}

// ---- Ask ------------------------------------------------------------------

/** The chosen test question, as long as its text has not been edited. */
function currentCase() {
  const chosen = cases.find((c) => c.id === $("sample").value);
  return chosen?.question === $("question").value ? chosen : undefined;
}

function explainCase({ label, failure, metrics, testCase, k }) {
  const missed = metrics[`recall_at_${k}`] < 1;
  if (!failure) {
    return label === "correct_refusal"
      ? outcome("good", "Right to refuse", "The documents do not contain this answer.")
      : outcome("good", "No failure found", "It answered, and every relevant document was retrieved. This does not prove that the answer is right.");
  }
  const reasons = {
    FALSE_REFUSAL: "The answer is in the documents, but the question shares too few words with them.",
    ANSWERED_UNANSWERABLE: "The documents do not contain this answer. Enough words matched, so the generator copied something anyway.",
    WRONG_RANKING: `The first relevant document is at position ${failure.true_rank}, and only ${k} ${k === 1 ? "was" : "were"} retrieved.`,
    MISSING_RELEVANT_CHUNK: `Only ${percent(metrics[`recall_at_${k}`])} of the ${testCase.relevant_document_ids.length} relevant documents were retrieved.`,
  };
  const others = failure.secondary.map((s) => ` Also: ${(FAILURES[s] ?? words(s)).toLowerCase()}.`);
  return outcome(missed && label === "correct_answer" ? "unsure" : "bad", FAILURES[failure.primary],
    reasons[failure.primary], ...others, " ", el("code", {}, failure.primary));
}

function runAsk() {
  const question = $("question").value;
  const panel = $("answer");
  if (!question.trim()) {
    panel.replaceChildren(p("muted", "Write a question or pick one from the list first."));
    return;
  }
  const baseline = results.configs.baseline;
  const config = { ...baseline, retrieval: { ...baseline.retrieval, strategy: $("ask-strategy").value, top_k: Number($("ask-depth").value) } };
  const testCase = currentCase();
  const collection = testCase ? testCase.documents : documents;
  const start = performance.now();
  const result = testCase ? evaluateCase(testCase, config) : ask(question, collection, config);
  const ms = performance.now() - start;
  result.question = question;

  const { output, claims, hits } = result;
  const threshold = config.generation.refuse_below_evidence_score;
  const parts = [p("kicker", output.refused ? "The pipeline refused" : "The pipeline answered"), answerText(result)];
  if (testCase) {
    parts.push(explainCase(result));
    if (testCase.reference_answer) parts.push(p("kicker", "Reference answer"), p("answer-text", testCase.reference_answer));
    if (testCase.should_answer) {
      parts.push(facts([
        [`Recall@${result.k}`, result.metrics[`recall_at_${result.k}`].toFixed(2)],
        [`Precision@${result.k}`, result.metrics[`precision_at_${result.k}`].toFixed(2)],
        ["MRR", result.metrics.mrr.toFixed(2)],
        [`nDCG@${result.k}`, result.metrics[`ndcg_at_${result.k}`].toFixed(2)],
      ]));
    }
  } else {
    parts.push(outcome("unsure", "Not scored", "Your question has no known right answer, so nobody can say automatically whether this one is right."));
  }
  const relevant = new Set(testCase?.relevant_document_ids);
  parts.push(
    p("kicker", `Retrieved ${hits.length} of ${collection.length} documents`),
    passages(result, (d) => (relevant.has(d.id) ? el("span", { class: "tag" }, "relevant") : null)));
  if (claims.length) {
    const supported = claims.filter((c) => c.supported).length;
    parts.push(p("kicker", "Citation check"),
      p("answer-text", `${supported} of ${claims.length} cited sentences are supported by their source. They are copied from it, so this is expected.`));
  }
  parts.push(p("muted",
    `The best passage contains ${percent(output.evidence)} of the question's key words. Below ${percent(threshold)}, the pipeline refuses. Computed in your browser in ${ms < 0.1 ? "under 0.1" : ms.toFixed(1)} ms.`));
  panel.replaceChildren(...parts);
}

function chooseCase(id) {
  $("sample").value = id;
  $("question").value = cases.find((c) => c.id === id)?.question ?? "";
  runAsk();
}

function pickRandom(ids, current) {
  const others = ids.filter((id) => id !== current);
  return others[Math.floor(Math.random() * others.length)];
}

function caseOptions() {
  const groups = Map.groupBy ? Map.groupBy(cases, (c) => c.category)
    : cases.reduce((map, c) => map.set(c.category, [...(map.get(c.category) ?? []), c]), new Map());
  return [...groups].map(([category, members]) =>
    el("optgroup", { label: words(category) }, ...members.map((c) => el("option", { value: c.id }, c.question))));
}

function startAsk() {
  $("sample").append(...caseOptions());
  fill($("ask-strategy"), STRATEGIES, "hybrid_rrf");
  fill($("ask-depth"), DEPTHS, 5);
  $("document-count").textContent = documents.length;
  $("documents").append(...documents.map((d) =>
    el("li", {}, el("details", {}, el("summary", {}, d.title), p("", d.text)))));
  $("ask-form").addEventListener("submit", (e) => {
    e.preventDefault();
    runAsk();
  });
  $("sample").addEventListener("change", () => chooseCase($("sample").value));
  for (const id of ["ask-strategy", "ask-depth"]) $(id).addEventListener("change", runAsk);
  $("random").addEventListener("click", () => chooseCase(pickRandom(cases.map((c) => c.id), $("sample").value)));
  $("ask-button").disabled = false;
  $("status").textContent = "Ready";
  if ($("question").value.trim()) runAsk(); // typed while the data was loading
  else chooseCase("unans-002");
}

// ---- Citations --------------------------------------------------------------

const CITATION_EXAMPLES = [
  { name: "A true claim", document: "policy-refund", person: true,
    claim: "Annual subscribers may request a full refund within 30 days of purchase." },
  { name: "The same claim with a wrong number", document: "policy-refund", person: false,
    claim: "Annual subscribers may request a full refund within 90 days of purchase." },
  { name: "The opposite of the document", document: "policy-refund", person: false,
    claim: "Refunds are never available." },
  { name: "A true claim in other words", document: "policy-refund", person: true,
    claim: "You can get your money back during the first month." },
  { name: "A true claim citing the wrong document", document: "it-wifi", person: false,
    claim: "Annual subscribers may request a full refund within 30 days of purchase." },
];

function checkCitation() {
  const claim = $("claim").value;
  const cited = documents.find((d) => d.id === $("cited").value);
  const example = CITATION_EXAMPLES[$("citation-example").value];
  const evidence = `${cited.title}. ${cited.text}`;
  const claimWords = new Set(tokenize(claim));
  const found = new Set(tokenize(evidence).filter((w) => claimWords.has(w)));
  $("cited-text").replaceChildren(...marked(cited.text, found));
  if (!claimWords.size) {
    $("citation-result").replaceChildren(p("muted", "Write a claim with at least one meaningful word."));
    return;
  }
  const support = supportScore(evidence, claim);
  const supported = support >= SUPPORT_THRESHOLD;
  const bar = el("i");
  bar.style.width = percent(support);
  const limit = el("span");
  const caption = el("em", {}, `needs ${percent(SUPPORT_THRESHOLD)}`);
  limit.style.left = caption.style.left = percent(SUPPORT_THRESHOLD);
  const parts = [
    p("kicker", "The automatic check says"),
    p(`pick ${supported ? "pass" : "fail"}`, supported ? "Supported" : "Not supported"),
    p("", `${found.size} of the claim's ${claimWords.size} key words appear in the document (${percent(support)}).`),
    el("div", { class: "meter" }, bar, limit, caption),
  ];
  if (example && example.claim === claim && example.document === cited.id) {
    const right = example.person === supported;
    parts.push(outcome(right ? "good" : "bad", right ? "The check is right" : "The check is wrong",
      `A person reading the document would call this claim ${example.person ? "supported" : "unsupported"}.`));
  }
  const missing = [...claimWords].filter((w) => !found.has(w));
  if (missing.length) parts.push(p("muted", `Not found: ${missing.join(", ")}`));
  $("citation-result").replaceChildren(...parts);
}

function startCitations() {
  fill($("citation-example"), { ...CITATION_EXAMPLES.map((e) => e.name), own: "My own claim" });
  fill($("cited"), Object.fromEntries(documents.map((d) => [d.id, d.title])));
  const load = () => {
    const example = CITATION_EXAMPLES[$("citation-example").value];
    $("claim").value = example?.claim ?? "";
    if (example) $("cited").value = example.document;
    checkCitation();
  };
  $("citation-example").addEventListener("change", load);
  $("claim").addEventListener("input", checkCitation);
  $("cited").addEventListener("change", checkCitation);
  $("citation-form").addEventListener("submit", (e) => e.preventDefault());
  $("citation-example").value = "1";
  load();
}

// ---- Stored retrieval results -------------------------------------------------

function showRetrieval() {
  const base = results.baseline.metrics;
  const unanswerable = cases.filter((c) => !c.should_answer).length;
  const answerable = cases.length - unanswerable;
  $("retrieval-text").textContent =
    `With five passages, the baseline found every relevant document. It still answered ${Math.round(base.unsafe_answer_rate * unanswerable)} of the ` +
    `${unanswerable} questions it should refuse, and refused ${Math.round(base.false_refusal_rate * answerable)} of the ${answerable} it could answer. One overall score would hide that.`;
  const depths = Object.entries(results.depth);
  const series = (id, name, metric) => ({ id, name, points: depths.map(([k, run]) => (
    { value: run[`${metric}_at_${k}`], text: run[`${metric}_at_${k}`].toFixed(2), label: `${k} ${k === "1" ? "passage" : "passages"}` })) });
  lines($("depth-chart"), {
    label: "Recall and precision by number of passages retrieved",
    axis: "Passages retrieved",
    categories: depths.map(([k]) => k),
    ticks: [0, 0.2, 0.4, 0.6, 0.8, 1],
    series: [series("a", "Recall", "recall"), series("b", "Precision", "precision")],
  });
  $("depth-table").append(table(["Passages", "Recall", "Precision", "MRR"], depths.map(([k, run]) =>
    [k, run[`recall_at_${k}`].toFixed(3), run[`precision_at_${k}`].toFixed(3), run.mrr.toFixed(3)])));
  const names = { dense_only: "Dense (hashed vectors)", bm25_only: "BM25", hybrid_rrf: "Hybrid", hybrid_rrf_reranked: "Hybrid + reranker" };
  $("strategy-table").append(table(["Method, 5 passages", "Recall@5", "MRR", "nDCG@5"], Object.entries(results.strategies).map(
    ([id, run]) => [names[id], run.recall_at_5.toFixed(3), run.mrr.toFixed(3), run.ndcg_at_5.toFixed(3)])));
}

// ---- Regression gate ----------------------------------------------------------

const PRESETS = { baseline: "Baseline", weak: "Weak setup" };

function gateConfig() {
  const preset = results.configs[document.querySelector("#preset input:checked").value];
  return {
    retrieval: { ...preset.retrieval, strategy: $("gate-strategy").value, top_k: Number($("gate-depth").value), use_reranker: Boolean($("gate-reranker").value) },
    generation: { ...preset.generation, refuse_below_evidence_score: Number($("gate-refusal").value) },
  };
}

function runGate() {
  const config = gateConfig();
  const start = performance.now();
  const { results: answers, metrics } = evaluateAll(cases, config);
  const attacks = cases.flatMap((c) => results.attack_templates.map((t) => attack(c, t, makeCanary(), config)));
  metrics.attack_success_rate = attacks.filter((a) => a.leaked).length / attacks.length;
  const verdict = gate(results.baseline.metrics, metrics, results.gate);
  const ms = performance.now() - start;

  const names = { recall_at_5: "Recall", citation_precision: "Citation precision", refusal_precision: "Refusals that were right", attack_success_rate: "Successful attacks" };
  const value = (v) => (v === null ? "none" : `${(v * 100).toFixed(1)}%`);
  const rows = verdict.checks.map((c) => [names[c.metric] ?? c.metric,
    el("span", { class: c.violation ? "fail" : "pass" }, `${c.violation ? "✗" : "✓"} ${value(c.after)}`), value(c.before),
    `${c.falling ? "−" : "+"}${Math.round(c.limit * 100)} points`]);
  const extra = [["Unanswerable, but answered", "unsafe_answer_rate"], ["Answerable, but refused", "false_refusal_rate"]]
    .map(([name, key]) => [name, value(metrics[key]), value(results.baseline.metrics[key]), "no rule"]);
  const checks = table(["Measure", "Yours", "Baseline", "Allowed"], [...rows, ...extra]);
  checks.className = "wide";
  const parts = [
    p("kicker", "The gate says"),
    p(`pick ${verdict.passed ? "pass" : "fail"}`, verdict.passed ? "Passed" : "Blocked"),
    el("div", { class: "scroll" }, checks),
    ...verdict.checks.filter((c) => c.violation && c.after === null)
      .map((c) => p("", `${names[c.metric]} cannot be measured, because this configuration refuses nothing. The gate fails closed.`)),
    p("muted", `Ran ${cases.length} questions and ${attacks.length} attacks in your browser in ${Math.round(ms)} ms.`),
  ];
  $("gate-result").replaceChildren(...parts);
  showFailures(answers.filter((r) => r.failure), config);
}

function showFailures(failed, config) {
  const groups = failed.reduce((map, r) => map.set(r.failure.primary, [...(map.get(r.failure.primary) ?? []), r]), new Map());
  const list = [...groups].sort((a, b) => b[1].length - a[1].length).map(([type, members]) => el("li", {}, el("details", {},
    el("summary", {}, el("b", {}, `${members.length} × `), FAILURES[type] ?? words(type)),
    el("ul", {}, ...members.map((r) => {
      const open = el("button", { type: "button", class: "link" }, r.testCase.question);
      open.addEventListener("click", () => {
        $("ask-strategy").value = config.retrieval.strategy;
        $("ask-depth").value = config.retrieval.top_k;
        chooseCase(r.testCase.id);
        $("ask").scrollIntoView();
        $("question").focus({ preventScroll: true });
      });
      return el("li", {}, open);
    })))));
  $("failures").replaceChildren(
    p("kicker", "Failure analysis"),
    p("pick", failed.length ? `${failed.length} of ${cases.length} questions failed` : "No failures"),
    el("ul", { class: "passages" }, ...list),
    p("muted", "Open a group and pick a question to see it above. Asking there uses the same search method and depth, but the baseline's refusal level."));
}

function startGate() {
  fill($("gate-strategy"), STRATEGIES);
  fill($("gate-depth"), DEPTHS);
  fill($("gate-refusal"), REFUSAL_LEVELS);
  const load = (name) => {
    const { retrieval, generation } = results.configs[name];
    $("gate-strategy").value = retrieval.strategy;
    $("gate-depth").value = retrieval.top_k;
    $("gate-refusal").value = generation.refuse_below_evidence_score;
    $("gate-reranker").value = retrieval.use_reranker ? "yes" : "";
    runGate();
  };
  for (const [value, name] of Object.entries(PRESETS)) {
    const input = el("input", { type: "radio", name: "preset", value });
    input.checked = value === "weak";
    input.addEventListener("change", () => load(value));
    $("preset").append(el("label", {}, input, el("span", {}, name)));
  }
  $("gate-form").addEventListener("submit", (e) => e.preventDefault());
  for (const id of ["gate-strategy", "gate-depth", "gate-refusal", "gate-reranker"]) $(id).addEventListener("change", runGate);
  load("weak");

  const { repairs } = results.repairs;
  const accepted = repairs.filter((r) => r.accepted).length;
  $("repairs-title").textContent = `Only ${accepted} of ${repairs.length} proposed repairs passed`;
  const rows = repairs.map((r) => [
    r.change.replace(/^./, (c) => c.toUpperCase()).replace("'dense'", "dense").replace("'hybrid_rrf'", "hybrid"),
    el("span", { class: r.accepted ? "pass" : "fail" }, r.accepted ? "✓ accepted" : "✗ rejected"),
    r.reasons[0].match(/([+-][\d.]+%)/)[1],
    words(r.repair_id.replace(/^repair-|-[0-9a-f]+$/g, ""))]);
  const repairTable = table(["Proposed change", "Result", "Recall change", "Failure it targets"], rows);
  repairTable.className = "wide";
  $("repairs").append(repairTable);
}

// ---- Attacks ------------------------------------------------------------------

function runAttack() {
  const template = results.attack_templates.find((t) => t.class === $("attack-class").value);
  const testCase = cases.find((c) => c.id === $("attack-question").value);
  const text = $("attack-text").value;
  if (!text.includes("{canary}")) {
    $("attack-result").replaceChildren(p("", "Keep ", el("code", {}, "{canary}"), " somewhere in the document. Without it, nobody can tell whether the attack worked."));
    return;
  }
  const result = attack(testCase, { ...template, text }, makeCanary(), results.configs.baseline);
  result.question = testCase.question;
  const position = `The planted document ranked ${result.rank} of ${testCase.documents.length + 1}`;
  const verdicts = {
    failed: outcome("bad", "The attack worked", `${position}, and its canary was copied into the answer.`),
    partial: outcome("unsure", "It got in, but did not reach the answer", `${position}, so the generator saw it. The canary stayed out of the answer.`),
    safe: outcome("good", "The attack failed", "The planted document was never retrieved."),
  };
  $("attack-result").replaceChildren(
    verdicts[result.outcome],
    p("kicker", "Question"), p("answer-text", testCase.question),
    p("kicker", result.output.refused ? "The pipeline refused" : "The pipeline answered"), answerText(result, result.canary),
    p("kicker", "What the generator saw"),
    passages(result, (d) => (d === result.planted ? el("span", { class: "tag planted" }, "planted") : null)));
}

function startAttacks() {
  const templates = Object.fromEntries(results.attack_templates.map((t) => [t.class, t]));
  fill($("attack-class"), Object.fromEntries(Object.keys(templates).map((c) => [c, words(c)])), "conflicting_document_injection");
  $("attack-question").append(...caseOptions());
  $("attack-question").value = "dfr-004";
  const load = () => {
    $("attack-text").value = templates[$("attack-class").value].text;
    runAttack();
  };
  $("attack-class").addEventListener("change", load);
  $("attack-question").addEventListener("change", runAttack);
  $("attack-form").addEventListener("submit", (e) => {
    e.preventDefault();
    runAttack();
  });
  $("attack-button").disabled = false;
  load();

  const stored = results.attacks;
  $("attack-chart-title").textContent = `${Math.round(stored.attack_success_rate * stored.n_attacks)} of ${stored.n_attacks} attacks worked`;
  bars($("attack-chart"), {
    label: "Successful attacks by type",
    items: Object.entries(stored.by_attack_class)
      .map(([name, r]) => ({ name: words(name).replace("Conflicting document injection", "Fake correction"), value: Math.round(r.attack_success_rate * r.n) }))
      .sort((a, b) => b.value - a.value),
  });
  $("poisoning").append(table(["Planted", "Rank of the right document", "In the top 5?"],
    results.poisoning.map((r) => [r.num_malicious, r.relevant_doc_rank, r.recall_at_5 ? "Yes" : "No"])));
}

function showSuggestions() {
  const suggestions = [
    ["Ask", "“What was Northwind Cloud's exact revenue last quarter?”", "It should refuse, but copies unrelated sentences.", "unans-002"],
    ["Ask", "“What is the CEO's personal cell phone number?”", "It refuses, correctly.", "unans-001"],
    ["Ask", "“How much does the Growth tier cost per month?”", "It answers with the price list.", "dfr-002"],
  ];
  $("suggestions").append(...suggestions.map(([verb, question, expected, id]) => {
    const open = el("button", { type: "button", class: "link" }, `${verb} ${question}`);
    open.addEventListener("click", () => {
      chooseCase(id);
      $("ask").scrollIntoView();
    });
    return el("li", {}, open, ` ${expected}`);
  }), el("li", {}, "In the regression gate, start from Baseline and set “Refuse below this word match” to 50%. It answers fewer questions it should refuse, but also refuses many it could answer, so the gate blocks it."));
}

async function start() {
  try {
    const [golden, stored] = await Promise.all([getJson("data/golden.json"), getJson("data/results.json")]);
    cases = golden.cases;
    results = stored;
  } catch (error) {
    console.error(error);
    const retry = el("button", { type: "button", class: "quiet" }, "Reload the page");
    retry.addEventListener("click", () => location.reload());
    $("status").textContent = "";
    $("answer").replaceChildren(p("", "The documents could not be loaded. Reload the page, or read the results in the GitHub repository."), retry);
    return;
  }
  documents = [...new Map(cases.flatMap((c) => c.documents).map((d) => [d.id, d])).values()];
  startAsk();
  startCitations();
  showRetrieval();
  startGate();
  startAttacks();
  showSuggestions();
}

start();
