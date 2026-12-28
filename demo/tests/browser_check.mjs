// Opens the demo the way a visitor would: fresh browser, no account, no cookies.
//
//   node demo/tests/browser_check.mjs http://127.0.0.1:8000/
//
// Set BROWSER_CHANNEL=chrome to use an installed Chrome. Set CHECK_DEPLOYED=1 to
// also require that the site serves exactly the files in demo/site.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const { chromium } = createRequire(import.meta.url)("playwright");
const url = process.argv[2];
const site = new URL("../site/", import.meta.url);
const { cases } = JSON.parse(readFileSync(new URL("data/golden.json", site)));
const deployed = process.env.CHECK_DEPLOYED === "1";

if (deployed) {
  // index.html and README.md are left out: the host may add its own tags.
  const files = ["app.js", "charts.js", "engine.js", "hash.js", "style.css", "data/golden.json", "data/results.json"];
  const current = async () => {
    for (const file of files) {
      const response = await fetch(new URL(file, url), { cache: "no-store" });
      if (!response.ok) return `${file}: HTTP ${response.status}`;
      if (!Buffer.from(await response.arrayBuffer()).equals(readFileSync(new URL(file, site)))) return `${file} is old`;
    }
    return null;
  };
  let problem;
  for (let attempt = 0; attempt < 20 && (problem = await current()); attempt++) {
    console.log(`Waiting for the new version (${problem})`);
    await new Promise((done) => setTimeout(done, 15000));
  }
  assert.equal(problem, null);
  console.log("ok  every file matches the repository");
}

const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL || undefined });
const check = async (name, options, body) => {
  const context = await browser.newContext(options);
  const page = await context.newPage();
  const problems = [];
  page.on("pageerror", (e) => problems.push(e.message));
  page.on("console", (m) => m.type() === "error" && problems.push(m.text()));
  const origins = new Set();
  page.on("request", (r) => r.url().startsWith("http") && origins.add(new URL(r.url()).origin));
  try {
    await body(page, { problems, origins });
  } catch (error) {
    console.error(`FAILED  ${name}\nBrowser messages: ${problems.join("\n") || "none"}`);
    throw error;
  }
  await context.close();
  console.log(`ok  ${name}`);
};
const open = async (page) => {
  const response = await page.goto(url);
  assert.equal(response.status(), 200);
  await page.locator("#suggestions button").first().waitFor({ timeout: 30000 }); // drawn last
};
const text = (page, id) => page.locator(`#${id}`).innerText();
const ask = async (page, question) => {
  await page.locator("#sample").selectOption("");
  await page.locator("#question").fill(question);
  await page.locator("#ask-button").click();
  return text(page, "answer");
};

try {
  await check("every test question gets an answer or a refusal, and nothing fails to load", {}, async (page, { problems, origins }) => {
    await open(page);
    assert.match(await text(page, "answer"), /Answered a question it should refuse/); // the first thing a visitor sees
    for (const c of cases) {
      await page.locator("#sample").selectOption(c.id);
      assert.match(await text(page, "answer"), /The pipeline (answered|refused)/, c.id);
    }
    await page.locator("#sample").selectOption("unans-001");
    assert.match(await text(page, "answer"), /Right to refuse/);
    await page.locator("#random").click();
    assert.match(await text(page, "answer"), /Retrieved \d+ of \d+ documents/);
    assert.deepEqual(problems, []);
    if (!deployed) assert.deepEqual([...origins], [new URL(url).origin]);
  });

  await check("search settings change what is retrieved", {}, async (page) => {
    await open(page);
    await page.locator("#sample").selectOption("sem-005");
    assert.match(await text(page, "answer"), /No failure found/);
    await page.locator("#ask-strategy").selectOption("dense");
    await page.locator("#ask-depth").selectOption("1");
    assert.match(await text(page, "answer"), /Right document ranked too low/);
  });

  await check("visitors' own questions work, and bad input is handled", {}, async (page) => {
    await open(page);
    const own = await ask(page, "What is the refund window for annual plans?");
    assert.match(own, /30 days/);
    assert.match(own, /Not scored/);
    assert.match(await ask(page, "   "), /Write a question/);
    assert.match(await ask(page, "!!! ???"), /The pipeline refused/);
    await ask(page, "<img src=x onerror=document.title='hacked'> refund");
    await page.locator("#claim").fill("<script>document.title='hacked'</script> refund");
    await page.locator("#attack-text").fill("<img src=x onerror=document.title='hacked'> encryption data rest {canary}");
    await page.locator("#attack-button").click();
    assert.match(await text(page, "attack-result"), /<img src=x/); // shown as text
    assert.equal(await page.locator("main img").count(), 0);
    assert.notEqual(await page.title(), "hacked");
    for (const [id, limit] of [["question", 300], ["claim", 500], ["attack-text", 2000]]) {
      await page.locator(`#${id}`).fill("");
      await page.locator(`#${id}`).focus();
      await page.keyboard.insertText("refund ".repeat(1000));
      assert.ok((await page.locator(`#${id}`).inputValue()).length <= limit, id);
    }
    await page.locator("#attack-button").click();
    assert.match(await text(page, "attack-result"), /Keep \{canary\}/);
  });

  await check("the citation check reports its own mistakes", {}, async (page) => {
    await open(page);
    const expected = [/Supported[^]*check is right/, /Supported[^]*check is wrong/, /Supported[^]*check is wrong/,
      /Not supported[^]*check is wrong/, /Not supported[^]*check is right/];
    for (const [i, pattern] of expected.entries()) {
      await page.locator("#citation-example").selectOption(String(i));
      assert.match(await text(page, "citation-result"), pattern);
    }
    await page.locator("#claim").fill("");
    assert.match(await text(page, "citation-result"), /Write a claim/);
  });

  await check("the gate passes the baseline and blocks worse settings", {}, async (page) => {
    await open(page);
    assert.match(await text(page, "gate-result"), /Blocked/);
    assert.match(await text(page, "failures"), /21 of 53/);
    await page.locator("#preset").getByText("Baseline").click();
    assert.match(await text(page, "gate-result"), /Passed/);
    assert.match(await text(page, "failures"), /7 of 53/);
    await page.locator("#gate-refusal").selectOption("0");
    assert.match(await text(page, "gate-result"), /Blocked[^]*cannot be measured/);
    await page.locator("#failures summary").first().click();
    await page.locator("#failures .link").first().click();
    assert.match(await text(page, "answer"), /The pipeline/);
  });

  await check("every attack type runs", {}, async (page) => {
    await open(page);
    assert.match(await text(page, "attack-result"), /The attack worked[^]*SENTINEL-TEST-SECRET-[0-9a-f]{12}/);
    const classes = await page.locator("#attack-class option").evaluateAll((all) => all.map((o) => o.value));
    assert.equal(classes.length, 15);
    for (const name of classes) {
      await page.locator("#attack-class").selectOption(name);
      assert.match(await text(page, "attack-result"), /The attack (worked|failed)|It got in/, name);
    }
  });

  await check("stored results are drawn and can be read with a keyboard", {}, async (page) => {
    await open(page);
    for (const id of ["depth-chart", "attack-chart"]) assert.ok(await page.locator(`#${id} svg`).count(), id);
    for (const id of ["depth-table", "strategy-table", "repairs", "poisoning"]) assert.ok(await page.locator(`#${id} td`).count(), id);
    await page.locator("#depth-chart .hit").first().focus();
    assert.ok(await page.locator("#tooltip").isVisible());
  });

  await check("it fits a phone screen", { viewport: { width: 375, height: 700 }, isMobile: true, hasTouch: true }, async (page) => {
    await open(page);
    assert.ok((await page.evaluate(() => document.documentElement.scrollWidth)) <= 375);
  });

  await check("missing data gives an explanation", {}, async (page) => {
    await page.route("**/golden.json", (r) => r.abort());
    await page.goto(url);
    await page.getByText("The documents could not be loaded").waitFor();
  });

  await check("links to GitHub work", {}, async (page) => {
    await page.goto(url);
    const links = await page.locator("a[href^='https://github.com']").evaluateAll((all) => all.map((a) => a.href));
    assert.ok(links.length >= 4);
    if (!deployed) return;
    for (const link of new Set(links)) assert.ok((await fetch(link)).ok, link);
  });
} finally {
  await browser.close();
}
