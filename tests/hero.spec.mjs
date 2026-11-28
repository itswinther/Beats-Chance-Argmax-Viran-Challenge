// Hero test (brief section 8 and 13 "Hero check", "CRM push" in CSV mode).
// Starts site/serve.py --no-key on a spare port, opens the built page in Edge (Playwright channel msedge,
// no browser download), types the hero seed, checks the timeline and the lead sentence within 1 s, then
// opens the Stara flag and clicks the CRM button in CSV mode: two CSV files download, with the deal fields
// and no e-mail or phone number. Exit 0 = PASS.
// Run: node tests/hero.spec.mjs   (needs site/index.html built by site/build.py, mock or real data)
import { chromium } from "playwright";
import { spawn } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const PORT = Number(process.env.HERO_PORT || 8799);
const BASE = `http://127.0.0.1:${PORT}`;
const SEED = "267626-2026";
const FLAG = "retender-title:546591-2026";
const PY = [".venv/Scripts/python.exe", ".venv/bin/python"].map((p) => path.join(ROOT, p)).find(existsSync);

const results = [];
const ok = (name, cond, detail = "") => {
  results.push([cond, name, detail]);
  console.log(`${cond ? "ok  " : "FAIL"}  ${name}${detail ? `: ${detail}` : ""}`);
};

async function waitHealth(ms) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    try {
      const r = await fetch(`${BASE}/api/health`);
      if (r.ok) return await r.json();
    } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 150));
  }
  return null;
}

const srv = spawn(PY, ["-I", path.join(ROOT, "site/serve.py"), "--no-key", "--port", String(PORT)],
  { cwd: ROOT, stdio: ["ignore", "ignore", "pipe"] });
let browser;
try {
  if (!existsSync(path.join(ROOT, "site/index.html"))) throw new Error("site/index.html missing: run site/build.py first");
  const h = await waitHealth(10000);
  ok("serve.py up, CRM in CSV mode", h && h.crm === "no key", JSON.stringify(h));

  browser = await chromium.launch({ channel: "msedge", headless: true });
  const ctx = await browser.newContext({ viewport: { width: 1536, height: 730 }, acceptDownloads: true });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(`${BASE}/site/index.html#proof`);
  await page.waitForSelector("#check-input");
  ok("panel closed at start", await page.locator("#panel").isHidden());

  // 0:05 type the seed and press Enter; 0:06 the panel shows the filled timeline within 1 s
  await page.fill("#check-input", SEED);
  const t0 = Date.now();
  await page.press("#check-input", "Enter");
  const lead = page.locator("#panel-body .lead-sentence").first();
  await lead.waitFor({ state: "visible", timeout: 3000 });
  const dt = Date.now() - t0;
  ok("panel opens within 1 s", dt < 1000, `${dt} ms`);
  const leadText = (await lead.innerText()).replace(/\s+/g, " ").trim();
  ok("lead sentence", leadText.startsWith("Public 249 days before the tender"), leadText);
  const tl = (await page.locator("#panel-body .timeline").first().innerText()).replace(/\s+/g, " ");
  ok("timeline: signal 14.8.2025 (award 533050-2025)", tl.includes("14.8.2025") && /533050-2025/.test(await page.locator("#panel-body .timeline").first().innerHTML()));
  ok("timeline: call 20.4.2026", tl.includes("20.4.2026"));
  ok("timeline: signal before call", tl.indexOf("14.8.2025") < tl.indexOf("20.4.2026"));

  // 0:25 open the Stara flag. Its CRM cell shows the state the CRM log implies (the page merges
  // data/derived/crm_log.json at build time): none -> "Add to CRM CSV", pushed -> "In HubSpot · Signal" with the
  // deal link, failed -> "Retry". The CSV download is checked on the Stara flag when it has a button, else on the
  // first flag with no CRM state (the owner's real log is never reset by this test).
  const pageFlags = await page.evaluate(() => JSON.parse(document.getElementById("data").textContent).flags
    .map((f) => ({ id: f.flag_id, crm: f.crm || { status: "none" } })));
  const stara = pageFlags.find((f) => f.id === FLAG);
  ok("Stara flag on the page", !!stara);
  const st = stara ? stara.crm.status : "none";
  await page.goto(`${BASE}/site/index.html#flag/${encodeURIComponent(FLAG)}`);
  await page.locator("#panel-body").waitFor({ state: "visible", timeout: 5000 });
  let csvFlag = FLAG;
  if (st === "pushed") {
    const link = page.locator('#panel a[href*="hubspot.com"]').first();
    await link.waitFor({ state: "visible", timeout: 5000 });
    const href = await link.getAttribute("href");
    ok("CRM cell reads 'In HubSpot · Signal' with the deal link", (await link.innerText()).includes("In HubSpot · Signal")
      && /^https:\/\/app\.hubspot\.com\/contacts\/\d+\/record\/0-3\/\d+$/.test(href || ""), href);
    csvFlag = (pageFlags.find((f) => f.crm.status === "none") || {}).id;
    ok("a flag with no CRM state for the CSV step", !!csvFlag, csvFlag);
    await page.goto(`${BASE}/site/index.html#flag/${encodeURIComponent(csvFlag)}`);
  }
  const btn = page.locator(`#panel [data-crm="${csvFlag}"]`).first();
  await btn.waitFor({ state: "visible", timeout: 5000 });
  const want = st === "failed" && csvFlag === FLAG ? /Retry/ : /Add to CRM CSV/;
  await page.waitForFunction(([sel, re]) => new RegExp(re).test(document.querySelector(sel)?.textContent || ""),
    [`#panel [data-crm="${csvFlag}"]`, want.source], { timeout: 5000 });
  ok(`CRM button reads '${want.source}' (${csvFlag})`, want.test(await btn.innerText()));
  const downloads = [];
  page.on("download", (d) => downloads.push(d));
  await btn.click();
  const t1 = Date.now();
  while (downloads.length < 2 && Date.now() - t1 < 5000) await page.waitForTimeout(100);
  ok("two CSV files downloaded", downloads.length === 2, downloads.map((d) => d.suggestedFilename()).join(", "));
  for (const d of downloads) {
    const text = readFileSync(await d.path(), "utf-8");
    const name = d.suggestedFilename();
    if (name.startsWith("hubspot_import")) {
      ok("HubSpot CSV has the deal and signal_id", text.includes("signal_id") && text.includes(csvFlag) && text.includes("Signal"));
    } else {
      const header = text.replace(/^﻿/, "").split(/\r?\n/)[0].replace(/"/g, "");
      ok("Salesforce CSV is Data Loader shape", header === "Name,StageName,CloseDate,Amount,NextStep,Description"
        && text.includes("Prospecting"), header);
    }
    ok(`no e-mail or phone in ${name}`, !/@|puh\.|tel:/i.test(text));
  }
  ok("no page errors", errors.length === 0, errors.join(" | "));
} catch (e) {
  ok("hero test ran", false, String(e && e.message || e));
} finally {
  if (browser) await browser.close();
  srv.kill();
}
const failed = results.filter((r) => !r[0]).length;
console.log(failed ? `FAIL (${failed} of ${results.length})` : `PASS (${results.length} checks)`);
process.exit(failed ? 1 : 0);
