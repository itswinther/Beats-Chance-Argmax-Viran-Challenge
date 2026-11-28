// Hero test (brief section 8 and 13 "Hero check", "CRM push" in CSV mode). Depends on no particular flag.
// Starts site/serve.py --no-key on a spare port, opens the built page in Edge (Playwright channel msedge,
// no browser download), types summary.hero_seed (Kauniainen 385220-2026 on real data), checks the timeline and the
// lead sentence against that tender's checks.json entry within 1 s, then the CRM step:
//   - a flag with a CRM state from data/derived/crm_log.json (if any) must show it: pushed -> "In HubSpot · Signal"
//     with a hubspot.com deal link, failed -> "Retry", queued -> "Queued";
//   - the CSV download runs on summary.hero_crm_flag (null -> the first proven flag) if it has no CRM state, else on
//     the first proven flag without one: two CSV files with the deal fields and no e-mail or phone number.
// The owner's crm_log.json is never reset by this test. Exit 0 = PASS.
// Run: node tests/hero.spec.mjs   (needs site/index.html built by site/build.py, mock or real data)
import { chromium } from "playwright";
import { spawn } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";
import net from "node:net";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
// A free port by default, so a second run (another lane's verify) never talks to this run's server.
const PORT = Number(process.env.HERO_PORT) || await new Promise((res) => {
  const sv = net.createServer();
  sv.listen(0, "127.0.0.1", () => { const { port } = sv.address(); sv.close(() => res(port)); });
});
const BASE = `http://127.0.0.1:${PORT}`;
const PY = [".venv/Scripts/python.exe", ".venv/bin/python"].map((p) => path.join(ROOT, p)).find(existsSync);
const fmt = (iso) => { const [y, m, d] = iso.split("-").map(Number); return `${d}.${m}.${y}`; };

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

  const D = await page.evaluate(() => {
    const d = JSON.parse(document.getElementById("data").textContent);
    return { summary: d.summary, checks: d.checks, rules: d.rules,
      flags: d.flags.map((f) => ({ id: f.flag_id, rule: f.rule_id, tier: f.tier, crm: f.crm || { status: "none" } })) };
  });
  const seed = D.summary.hero_seed;
  const chk = D.checks.find((k) => k.ref === seed || (k.aliases || []).includes(seed));
  ok(`hero seed ${seed} is a covered check`, !!(chk && chk.covered && chk.signals.length));
  const sig = chk.signals.reduce((a, b) => (a.date <= b.date ? a : b));

  // 0:05 type the seed and press Enter; 0:06 the panel shows the filled timeline within 1 s
  await page.fill("#check-input", seed);
  const t0 = Date.now();
  await page.press("#check-input", "Enter");
  const lead = page.locator("#panel-body .lead-sentence").first();
  await lead.waitFor({ state: "visible", timeout: 3000 });
  const dt = Date.now() - t0;
  ok("panel opens within 1 s", dt < 1000, `${dt} ms`);
  const leadText = (await lead.innerText()).replace(/\s+/g, " ").trim();
  ok("lead sentence", leadText.startsWith(`Public ${sig.lead_days} days before the tender`), leadText);
  const tlBox = page.locator("#panel-body .timeline").first();
  const tl = (await tlBox.innerText()).replace(/\s+/g, " ");
  ok(`timeline: signal ${fmt(sig.date)}`, tl.includes(fmt(sig.date)) && (await tlBox.innerHTML()).includes(sig.source_url));
  ok(`timeline: call ${fmt(chk.tender_date)}`, tl.includes(fmt(chk.tender_date)));
  ok("timeline: signal before call", tl.indexOf(fmt(sig.date)) < tl.lastIndexOf(fmt(chk.tender_date)));

  // 2:15 summary.hero_vs_viran (Velora on real data: cancellation 17.12.2025, restart call 4.4.2026, the first notice
  // of this procedure Viran could see; owner decision Sat 20:40): the lead sentence also says how much earlier than the
  // first notice in Viran's data; the number comes from that tender's checks.json entry.
  const vsRef = D.summary.hero_vs_viran;
  if (vsRef) {
    const vk = D.checks.find((k) => k.ref === vsRef || (k.aliases || []).includes(vsRef));
    ok(`hero_vs_viran ${vsRef} has a Viran notice no later than the call`, !!(vk && vk.viran_first
      && vk.viran_first.date <= vk.tender_date && vk.lead_vs_viran_days > 0));
    await page.goto(`${BASE}/site/index.html#proof`);
    await page.fill("#check-input", vsRef);
    await page.press("#check-input", "Enter");
    const vl = page.locator("#panel-body .lead-sentence").first();
    await vl.waitFor({ state: "visible", timeout: 3000 });
    const vText = (await vl.innerText()).replace(/\s+/g, " ").trim();
    ok("vs-Viran lead sentence", vText.includes(`${vk.lead_vs_viran_days} days before the first notice in Viran's data`), vText);
  }

  // 0:25 CRM. A flag with a logged CRM state shows that state.
  const logged = D.flags.find((f) => f.crm.status !== "none");
  if (logged) {
    await page.goto(`${BASE}/site/index.html#flag/${encodeURIComponent(logged.id)}`);
    await page.locator("#panel-body").waitFor({ state: "visible", timeout: 5000 });
    if (logged.crm.status === "pushed") {
      const link = page.locator('#panel a[href*="hubspot.com"]').first();
      await link.waitFor({ state: "visible", timeout: 5000 });
      const href = await link.getAttribute("href");
      ok(`${logged.id}: 'In HubSpot · Signal' with the deal link`, (await link.innerText()).includes("In HubSpot · Signal")
        && /^https:\/\/app\.hubspot\.com\/contacts\/\d+\/record\/0-3\/\d+$/.test(href || ""), href);
    } else {
      const want = logged.crm.status === "failed" ? "Retry" : "Queued";
      await page.waitForFunction((w) => (document.querySelector("#panel")?.textContent || "").includes(w), want, { timeout: 5000 });
      ok(`${logged.id}: CRM cell shows '${want}'`, true);
    }
  }
  const proven = D.flags.filter((f) => f.tier === "proven" && f.crm.status === "none");
  const pick = D.flags.find((f) => f.id === D.summary.hero_crm_flag && f.crm.status === "none") || proven[0];
  ok("a flag for the CSV step (hero_crm_flag or the first proven flag)", !!pick, pick && pick.id);
  const csvFlag = pick.id;
  await page.goto(`${BASE}/site/index.html#flag/${encodeURIComponent(csvFlag)}`);
  const btn = page.locator(`#panel [data-crm="${csvFlag}"]`).first();
  await btn.waitFor({ state: "visible", timeout: 5000 });
  await page.waitForFunction((sel) => /Add to CRM CSV/.test(document.querySelector(sel)?.textContent || ""),
    `#panel [data-crm="${csvFlag}"]`, { timeout: 5000 });
  ok(`CRM button reads 'Add to CRM CSV' (${csvFlag})`, (await btn.innerText()).includes("Add to CRM CSV"));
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
