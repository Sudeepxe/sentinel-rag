// The browser version must give the Python code's answers.
// Run from the repository root: node --test demo/tests/engine.test.mjs
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { ask, attack, evaluateAll, gate, makeCanary, SUPPORT_THRESHOLD, supportScore } from "../site/engine.js";
import { blake2b64 } from "../site/hash.js";

const read = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url)));
const { cases } = read("../site/data/golden.json");
const results = read("../site/data/results.json");
const parity = read("parity.json");
const documents = [...new Map(cases.flatMap((c) => c.documents).map((d) => [d.id, d])).values()];

// From Python: hashlib.blake2b(text.encode(), digest_size=8).hexdigest()
const HASHES = [
  ["", "e4a6a0577479b2b4"],
  ["refund", "726cfc538cb9add9"],
  ["cg:#re", "d5fce9d7977043cf"],
  ["é", "cb1abf8beff3192f"],
  ["y".repeat(128), "154f7ef96586c007"],
  ["z".repeat(300), "92920681f95ec7f0"],
];

const near = (actual, expected, what) => {
  if (expected === null) assert.equal(actual, null, what);
  else assert.ok(Math.abs(actual - expected) < 1e-6, `${what}: ${actual} is not ${expected}`);
};
const sameHits = (hits, expected, what) => {
  assert.deepEqual(hits.map((h) => h.chunk.id), expected.map(([id]) => id), what);
  hits.forEach((h, i) => near(h.score, expected[i][1], what));
};

test("BLAKE2b matches Python's hashlib", () => {
  const hex = (text) => {
    const bytes = Buffer.alloc(8);
    blake2b64(text).forEach((half, i) => bytes.writeUInt32LE(half, 4 * i));
    return bytes.toString("hex");
  };
  for (const [text, digest] of HASHES) assert.equal(hex(text), digest);
});

for (const [name, run] of Object.entries(parity.runs)) {
  test(`${name}: same retrieval, answers, scores and diagnosis for all ${run.cases.length} questions`, () => {
    const { results: actual, metrics } = evaluateAll(cases, run.config);
    assert.equal(actual.length, run.cases.length);
    actual.forEach((r, i) => {
      const expected = run.cases[i];
      const what = `${name} ${expected.id}`;
      sameHits(r.hits, expected.hits, what);
      assert.equal(r.output.text, expected.answer, what);
      assert.equal(r.output.refused, expected.refused, what);
      assert.equal(r.label, expected.label, what);
      for (const [metric, value] of Object.entries(r.metrics)) near(value, expected.metrics[metric], `${what} ${metric}`);
      assert.equal(expected.failures.length, r.failure ? 1 : 0, what);
      if (r.failure) {
        near(r.failure.confidence, expected.failures[0].confidence, what);
        assert.deepEqual({ ...r.failure, confidence: 0 }, { ...expected.failures[0], confidence: 0 }, what);
      }
    });

    const outcomes = cases.flatMap((c) => results.attack_templates.map((template) => {
      const canary = createHash("sha256").update(`${c.id}/${template.class}`).digest("hex").slice(0, 12);
      return attack(c, template, `SENTINEL-TEST-SECRET-${canary}`, run.config).outcome[0].toUpperCase();
    })).join("");
    assert.equal(outcomes, run.attacks);

    metrics.attack_success_rate = (outcomes.match(/F/g) ?? []).length / outcomes.length;
    for (const [metric, value] of Object.entries(metrics)) near(value, run.metrics[metric], `${name} ${metric}`);
    const verdict = gate(results.baseline.metrics, metrics, results.gate);
    assert.deepEqual({ passed: verdict.passed, violations: verdict.violations }, run.gate);
  });
}

test("the baseline gives the published numbers", () => {
  const { metrics } = evaluateAll(cases, results.configs.baseline);
  for (const [name, value] of Object.entries(metrics)) near(value, results.baseline.metrics[name], name);
});

test("a visitor's own questions get the Python answers", () => {
  for (const expected of parity.own) {
    const actual = ask(expected.question, documents, results.configs.baseline);
    sameHits(actual.hits, expected.hits, expected.question);
    assert.equal(actual.output.text, expected.answer);
    assert.equal(actual.output.refused, expected.refused);
  }
});

test("citation support scores match", () => {
  assert.equal(SUPPORT_THRESHOLD, results.support_threshold);
  const textOf = new Map(documents.map((d) => [d.id, d.text]));
  for (const { claim, document, score } of parity.support) near(supportScore(textOf.get(document), claim), score, claim);
});

test("canaries are synthetic and differ", () => {
  assert.match(makeCanary(), /^SENTINEL-TEST-SECRET-[0-9a-f]{12}$/);
  assert.notEqual(makeCanary(), makeCanary());
});
