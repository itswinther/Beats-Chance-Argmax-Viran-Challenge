// Pre-tender signals page. Brief docs/parallax/brief.md sections 6 and 8. Data: inlined JSON (site/build.py).
"use strict";
(() => {
  const D = JSON.parse(document.getElementById("data").textContent);
  const S = D.summary || {};
  const EV = (D.config && D.config.evidence_base) || "../";
  const TODAY = S.today || new Date().toISOString().slice(0, 10);
  const RULES = D.rules || [];
  const CASES = D.cases || [];
  const FLAGS = D.flags || [];
  // build.py sends each playbook step's text and legal basis once (page size); expand to PlaybookStep.
  const PB = D.playbook_steps || [];
  for (const f of FLAGS) {
    f.playbook = (f.playbook || []).map((p) => (Array.isArray(p) ? { step: PB[p[0]][0], due: p[1], legal_basis: PB[p[0]][1] } : p));
  }
  const DRAWS = D.control_draws || {};
  const CHECKS = D.checks || [];
  const ruleById = new Map(RULES.map((r) => [r.rule_id, r]));
  const caseById = new Map(CASES.map((c) => [c.case_id, c]));
  const flagById = new Map(FLAGS.map((f) => [f.flag_id, f]));
  const casesByRule = new Map();
  for (const c of CASES) {
    if (!casesByRule.has(c.rule_id)) casesByRule.set(c.rule_id, []);
    casesByRule.get(c.rule_id).push(c);
  }
  // Typical-hit cases the logic lane may send only inside summary.case_samples (full Case objects).
  for (const [rid, v] of Object.entries((D.summary || {}).case_samples || {})) {
    const xs = Array.isArray(v) ? v : [...((v && (v.median || v.typical)) || [])];
    for (const c of xs) {
      if (!c || typeof c !== "object" || !c.case_id || caseById.has(c.case_id) || !c.signal || !c.tender) continue;
      const cc = { rule_id: rid, ...c, sample: c.sample || "median" };
      CASES.push(cc);
      caseById.set(cc.case_id, cc);
      if (!casesByRule.has(cc.rule_id)) casesByRule.set(cc.rule_id, []);
      casesByRule.get(cc.rule_id).push(cc);
    }
  }
  const checkIndex = new Map(); // lowercased ref or alias -> TenderCheck
  CHECKS.forEach((k) => {
    for (const a of [k.ref, ...(k.aliases || [])]) if (a) checkIndex.set(String(a).toLowerCase(), k);
  });
  // TED-only calls no rule covers come as compact rows (site/data.py split_checks); expand on lookup.
  const CI = D.checks_index || { rows: [], buyers: [], reasons: [] };
  const compactRow = new Map(CI.rows.map((r, i) => [String(r[0]).toLowerCase(), i]));
  const lookup = (key) => {
    key = String(key).toLowerCase();
    if (checkIndex.has(key)) return checkIndex.get(key);
    const i = compactRow.get(key);
    if (i == null) return null;
    const [ref, date, bi, title, ri] = CI.rows[i];
    const [buyer, buyerId] = CI.buyers[bi] || ["", null];
    return { ref, aliases: [], tender_date: date, buyer, buyer_id: buyerId, title,
      url: `https://ted.europa.eu/en/notice/-/detail/${ref}`, in_viran_set: false, viran_first: null,
      signals: [], covered: false, reason_if_not: CI.reasons[ri] || "", lead_vs_viran_days: null };
  };

  // ------------------------------------------------------------------ helpers
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmtDate = (iso) => {
    if (!iso) return "";
    const [y, m, d] = String(iso).slice(0, 10).split("-");
    return `${Number(d)}.${Number(m)}.${y}`;
  };
  const dayNum = (iso) => Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10)) / 864e5;
  const daysFrom = (a, b) => dayNum(b) - dayNum(a); // b - a
  const addDays = (iso, n) => new Date((dayNum(iso) + n) * 864e5).toISOString().slice(0, 10);
  const int = (n) => String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  const ext = (url, text, cls = "") => url && /^https?:\/\//i.test(url) ? `<a class="${cls}" href="${esc(url)}" target="_blank" rel="noopener">${text}</a>` : cls ? `<span class="${cls}">${text}</span>` : text;
  const evLink = (path, text, cls = "") => path ? `<a class="${cls}" href="${esc(EV + path)}" target="_blank" rel="noopener">${text}</a>` : cls ? `<span class="${cls}">${text}</span>` : text;
  const mono = (s) => `<span class="mono">${esc(s)}</span>`;
  // Free text from the data: ISO dates become d.m.yyyy and "1,000,000" becomes "1 000 000" (finding 12).
  const dmy = (text) => String(text == null ? "" : text)
    .replace(/\b(\d{4})-(\d{2})-(\d{2})\b/g, (m, y, mo, d) => `${+d}.${+mo}.${y}`)
    .replace(/(\d),(?=\d{3}\b)/g, "$1\u00a0");
  const tx = (text) => esc(dmy(text));
  const tedUrl = (ref) => {
    const m = String(ref || "").match(/(\d{1,8}-\d{4})$/);
    return m ? `https://ted.europa.eu/en/notice/-/detail/${m[1]}` : null;
  };
  const nowIso = () => {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  };
  const isStale = (iso) => iso && daysFrom(String(iso).slice(0, 10), nowIso()) > 7;

  const SOURCE_LABEL = {
    ted_award_notice: "Award notice",
    inhouse_register: "In-house register",
    court_or_authority: "Court ruling",
    funding_decision: "Funding decision",
    tender_document: "Tender document",
    law_or_regulation: "Law",
    council_or_board: "Council decision",
    other_public: "Other public source",
    // PARALLAX-QUESTION: the brief's label list has no entry for these three contract source types.
    ted_prior_information: "Prior information notice",
    ted_call_or_cancellation: "Call or cancellation notice",
    national_notice: "Hilma notice",
  };
  const ruleName = (id) => (ruleById.get(id) || {}).name || id;

  // ------------------------------------------------------------------ rule labels
  function chanceLabel(r) {
    const b = r.backtest;
    if (!b) return `<span class="small muted">not backtested</span>`;
    if (r.beats_chance === true) return `<span class="small beats">beats chance</span>`;
    // PARALLAX-QUESTION: the brief says "no better than chance" for lift < 1; finding 14 asks to say
    // "below chance" when the rule did worse than the random dates.
    if (b.lift < 1) return `<span class="small muted">below chance</span>`;
    return `<span class="small muted">weak</span>`;
  }
  // Findings-2 #2: the rule's strength next to every lead sentence. tier: beats | watch | candidate.
  function ruleStrength(r, flagTier) {
    const b = r && r.backtest;
    if (!b) return { tier: "candidate", text: "candidate rule, untested" };
    if (r.beats_chance === true && flagTier !== "watch") return { tier: "beats", text: `rule beats chance: ${b.lift.toFixed(1)}×` };
    return { tier: "watch", text: `watch list: no proven timing · ${b.lift.toFixed(2)}× vs chance` };
  }
  const strengthTag = (r, flagTier) => {
    const s = ruleStrength(r, flagTier);
    return `<span class="strength ${s.tier === "beats" ? "beats" : "muted"}">${esc(s.text)}</span>`;
  };
  // Findings-2 #10: re-tender (an existing contract comes back) vs new demand. summary.rule_demand wins;
  // PARALLAX-QUESTION: the prefix fallback for miner-* rules not named by MAIN (stated-expiry = re-tender,
  // reorg / pin / new-building = new demand) is my reading of the rule names.
  function demandOf(id) {
    const m = S.rule_demand || {};
    if (m[id]) return m[id];
    if (/^(rerun|retender|miner-rerun|cycle|miner-stated-expiry)/.test(id)) return "re-tender";
    if (/^(inhouse|pin|search-pin|fitout|miner-reorg|miner-pin|miner-new-building)/.test(id)) return "new demand";
    return "";
  }
  function hitsCell(r) {
    const b = r.backtest;
    // PARALLAX-QUESTION: the brief says status "candidate" shows "not backtested", but some candidates
    // carry a backtest in the data; the data wins, so any rule with a backtest shows its figures.
    if (!b) return chanceLabel(r);
    return `${evLink(b.evidence_path, `${b.hits} / ${b.n} vs ${b.control_mean.toFixed(1)}`, "num-strong n nowrap")}
      ${chanceStrip(r)}
      <div class="nowrap"><span class="mono">${b.lift.toFixed(2)}×</span> ${chanceLabel(r)}</div>`;
  }

  // Chance strip (owner's request via MAIN, third graphic): the random-date control draws as thin
  // ticks, this rule's hit count as one bold mark, on one scale per row 0 .. max(hits, control_max) × 1.1.
  // A rule that doesn't beat chance has its mark among the ticks. Without the draws: a band from the
  // control mean to the control max, with a tick at the mean.
  function chanceStrip(r) {
    const b = r.backtest;
    const draws = DRAWS[r.rule_id];
    const top = Math.max(b.hits, b.control_max != null ? b.control_max : b.control_mean, ...(draws || [])) * 1.1 || 1;
    const W = 140, H = 16;
    const x = (v) => (2 + (v / top) * (W - 4)).toFixed(1);
    let ctl, desc;
    if (draws && draws.length) {
      ctl = draws.map((v) => `<line class="cs-tick" x1="${x(v)}" x2="${x(v)}" y1="4" y2="12"/>`).join("");
      desc = `${draws.length} random-date draws: ${Math.min(...draws)} to ${Math.max(...draws)} hits; this rule: ${b.hits} hits`;
    } else {
      const hi = b.control_max != null ? b.control_max : b.control_mean;
      ctl = `<rect class="cs-band" x="${x(b.control_mean)}" y="5" width="${Math.max(1, x(hi) - x(b.control_mean)).toFixed(1)}" height="6"/>` +
        `<line class="cs-tick" x1="${x(b.control_mean)}" x2="${x(b.control_mean)}" y1="3" y2="13"/>`;
      desc = `Random-date control: mean ${b.control_mean.toFixed(1)}${b.control_max != null ? `, highest ${b.control_max}` : ""} hits; this rule: ${b.hits} hits`;
    }
    return `<svg class="chance-strip" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(desc)}"><title>${esc(desc)}</title>
      <line class="cs-base" x1="0" x2="${W}" y1="8" y2="8"/>${ctl}
      <rect class="cs-hit" x="${(x(b.hits) - 1.5).toFixed(1)}" y="1" width="3" height="14"/></svg>`;
  }

  // Upstream source as a label: the first phrase of the source text, cut only at a word boundary.
  // The full text stays in the title attribute.
  function sourceLabel(u) {
    let s = String(u || "").split(/\s*[(:;,]\s*|\s+-\s+/)[0].trim() || String(u || "");
    if (s.length > 48) s = s.slice(0, 48).replace(/\s+\S*$/, "") + "…";
    return s;
  }
  const ruleSortKey = (r) => {
    const b = r.backtest;
    const group = r.beats_chance === true ? 0 : !b ? 2 : b.lift < 1 ? 3 : 1;
    return [group, b ? -b.lift : 0, r.rule_id];
  };
  const cmp = (a, b) => {
    for (let i = 0; i < a.length; i++) {
      if (a[i] < b[i]) return -1;
      if (a[i] > b[i]) return 1;
    }
    return 0;
  };
  const SORTED_RULES = [...RULES].sort((a, b) => cmp(ruleSortKey(a), ruleSortKey(b)));

  // ------------------------------------------------------------------ state
  const state = {
    tab: "proof",
    rule: SORTED_RULES.length ? SORTED_RULES[0].rule_id : null,
    caseSort: { key: "lead", dir: -1 },
    flagSort: { key: "expected", dir: 1 }, // findings-2 #7: soonest expected tender first
    flagLimit: 50, // phone: cards shown before "Show more"
    tier: "proven", // finding 3: default "Proven rules" (the headline's flags)
    seg: "", // supplier lens: "" = all suppliers
    window: 365,
    search: "",
    ruleFilter: "",
    panel: null, // {kind, id}
    actNowDays: (D.config && D.config.act_now_days) || 14,
    crm: { mode: "csv", reason: location.protocol === "file:" ? "serve.py not running" : "checking serve.py" },
    crmLocal: new Map(), // flag_id -> CrmState from this session
  };

  // ------------------------------------------------------------------ top bar
  function renderStamp() {
    const parts = [];
    if (S.ted_as_of) parts.push(`TED snapshot ${fmtDate(S.ted_as_of)}`);
    if (S.viran_as_of) parts.push(`Viran set ${fmtDate(S.viran_as_of)}`);
    const stale = isStale(S.ted_as_of) || isStale(S.viran_as_of);
    const el = $("asof");
    el.innerHTML = (stale ? "stale · " : "") + parts.map((p) => esc(p).replace(/(\d{1,2}\.\d{1,2}\.\d{4})/, '<span class="mono small">$1</span>')).join(" · ");
    el.classList.toggle("is-stale", !!stale);
  }

  // ------------------------------------------------------------------ 6.1 Proof
  function renderRules() {
    const t = $("rules");
    if (!SORTED_RULES.length) {
      t.innerHTML = "";
      $("cases-heading").textContent = "";
      $("cases").innerHTML = "";
      const e = $("cases-empty");
      e.hidden = false;
      e.innerHTML = `<p>No rules built yet. Run <code>python -I pipeline/merge_lanes.py</code>, then <code>python -I site/build.py</code>.</p>`;
      return;
    }
    const rows = SORTED_RULES.map((r) => {
      const b = r.backtest;
      const n = (casesByRule.get(r.rule_id) || []).length;
      return `<tr data-rule="${esc(r.rule_id)}" class="${r.rule_id === state.rule ? "selected" : ""}">
        <td class="flex col-name"><div class="rule-name">${esc(r.name)}${demandOf(r.rule_id) ? ` <span class="small demand nowrap">${esc(demandOf(r.rule_id))}</span>` : ""}</div>
          ${r.found_by ? `<div class="small foundby-inline clamp2" title="${esc(r.found_by)}">${esc(foundByText(r))}</div>` : ""}
          <div class="small muted clamp2" title="${esc(r.logic)}">${esc(r.logic)}</div></td>
        <td class="flex col-upstream"><div class="small source-label" title="${esc(r.upstream_source)}">${esc(sourceLabel(r.upstream_source))}</div></td>
        <td class="flex col-foundby"><div class="small clamp2" title="${esc(r.found_by)}">${esc(r.found_by || "—")}</div></td>
        <td class="fit col-hits">${hitsCell(r)}</td>
        <td class="fit col-lead">${b && b.median_lead_days != null ? evLink(b.evidence_path, `${int(b.median_lead_days)} d`, "mono n") : `<span class="small muted">${b ? "not measured" : "—"}</span>`}</td>
        <td class="fit col-cases"><span class="mono">${n}</span>${b && b.evidence_path ? `<div class="small">${evLink(b.evidence_path, "Evidence")}</div>` : ""}</td>
      </tr>`;
    }).join("");
    t.innerHTML = `<thead><tr>
        <th class="col-name">Rule</th><th class="col-upstream">Upstream source</th><th class="col-foundby">Found by</th>
        <th class="fit col-hits">Hits vs chance</th><th class="fit col-lead">Median lead</th><th class="fit col-cases">Cases</th>
      </tr></thead><tbody>${rows}</tbody>`;
  }

  function caseRow(c, showVs) {
    const s = c.signal, t = c.tender;
    const w = Math.min(120, Math.max(1, Math.round((c.lead_days / 900) * 120)));
    return `<tr data-case="${esc(c.case_id)}">
      <td class="flex"><div class="line1"><span class="mono">${fmtDate(s.date)}</span>
          <span class="small">${ext(s.source_url, esc(SOURCE_LABEL[s.source_type] || "Other public source"))}</span></div>
        <div class="ell" title="${esc(s.title)}">${esc(s.title)}</div></td>
      <td class="flex col-tender"><div class="line1"><span class="mono">${fmtDate(t.date)}</span>
          ${ext(t.url, esc(t.notice_ref), "mono")}</div>
        <div class="ell" title="${esc(t.buyer)}">${esc(t.buyer)}</div></td>
      <td class="fit"><span class="num-strong">${int(c.lead_days)} d</span><div class="bar" style="width:${w}px"></div></td>
      ${showVs ? `<td class="fit">${vsViranKnown(c) ? `<span class="mono">${int(c.lead_vs_viran_days)} d earlier</span>` : '<span class="small muted">no earlier notice</span>'}</td>` : ""}
    </tr>`;
  }

  const foundByText = (r) => (/^found by/i.test(r.found_by) ? r.found_by : `Found by: ${r.found_by}`);
  // Finding 10: the full IF/THEN of the selected rule, never clamped.
  const ruleLogicLine = (r) => (r.logic ? `<span class="rule-logic">${tx(r.logic)}</span>` : "");
  // Finding 2: Viran's earliest notice counts as "earlier" only when it came before the call.
  const vsViranKnown = (c) => c.lead_vs_viran_days != null && c.lead_vs_viran_days !== c.lead_days;

  function renderCases() {
    const r = ruleById.get(state.rule);
    if (!r) return;
    inhouseStrip($("inhouse-proof"), r.rule_id === INHOUSE_RULE);
    const ruleCases = casesByRule.get(r.rule_id) || [];
    const list = ruleCases.filter(inSegCase);
    const segNote = state.seg && segById.get(state.seg)
      ? ` <span class="muted"> · ${list.length} of ${ruleCases.length} in ${esc(segById.get(state.seg).name || state.seg)}</span>` : "";
    const empty = $("cases-empty");
    const t = $("cases");
    if (!list.length) {
      const b = r.backtest;
      $("cases-heading").innerHTML = `0 dated cases · ${esc(r.name)}` + segNote + ruleLogicLine(r);
      t.innerHTML = "";
      empty.hidden = false;
      empty.innerHTML = `<p>No dated cases yet for this rule. ${b ? `Its backtest: <span class="mono">${b.hits}</span> hits in <span class="mono">${b.n}</span>.` : "It has not been backtested yet."}</p>
        ${b && b.evidence_path ? `<p>${evLink(b.evidence_path, "Evidence")}</p>` : ""}`;
      return;
    }
    empty.hidden = true;
    const known = list.filter(vsViranKnown).length;
    const showVs = known / list.length >= 0.2;
    const { key, dir } = state.caseSort;
    const val = (c) => (key === "signal" ? c.signal.date : key === "tender" ? c.tender.date : c.lead_days);
    const order = (xs) => xs.sort((a, b) => (val(a) < val(b) ? -dir : val(a) > val(b) ? dir : a.case_id < b.case_id ? -1 : 1));
    // Findings-2 #1: say which cases these are. Typical hits (near the rule's median) come from the logic
    // lane: case.sample = "median"|"typical", or summary.case_samples[rule_id] (ids, or {median: ids}).
    const typSet = typicalIds(r.rule_id);
    const typical = order(list.filter((c) => typSet.has(c.case_id) || c.sample === "median" || c.sample === "typical"));
    const main = order(list.filter((c) => !typical.includes(c)));
    const b = r.backtest;
    const med = b && b.median_lead_days != null ? b.median_lead_days : null;
    let what;
    if (!b) what = `${main.length} dated ${main.length === 1 ? "case" : "cases"}`;
    else if (main.length >= b.hits) what = `all ${int(b.hits)} ${b.hits === 1 ? "hit" : "hits"}`;
    else {
      // "longest-lead" only when it is true of every row shown: each lead above the rule's median.
      const longest = med != null && main.every((c) => c.lead_days > med);
      what = `${main.length} ${longest ? "longest-lead" : "dated"} of ${int(b.hits)} hits`;
    }
    const st = ruleStrength(r);
    const weak = st.tier === "beats" ? "" : `<span class="muted"> · </span><span class="weak-label nowrap">${st.tier === "candidate" ? "rule: untested" : "rule: no better than chance"}</span>`;
    $("cases-heading").innerHTML = `${what} · ${esc(r.name)}${weak}` +
      (med != null ? ` <span class="muted nowrap"> · rule median ${int(med)} d</span>` : "") +
      (showVs ? "" : ` <span class="muted nowrap"> · first notice before the call known for ${known} of ${list.length} cases</span>`) + segNote + ruleLogicLine(r);
    const arrow = (k) => (key === k ? (dir > 0 ? " ↑" : " ↓") : "");
    const cols = showVs ? 4 : 3;
    t.innerHTML = `<thead><tr>
        <th class="sortable col-signal" data-sort="signal">Signal (X)${arrow("signal")}</th>
        <th class="sortable col-tender" data-sort="tender">Tender (Y)${arrow("tender")}</th>
        <th class="sortable fit" data-sort="lead">Lead${arrow("lead")}</th>
        ${showVs ? '<th class="fit">vs Viran</th>' : ""}
      </tr></thead><tbody>${main.map((c) => caseRow(c, showVs)).join("")}</tbody>` +
      (typical.length ? `<tbody class="typical"><tr class="sub-head"><th colspan="${cols}">Typical hits: ${typical.length} near the median${med != null ? ` of ${int(med)} d` : ""}</th></tr>
        ${typical.map((c) => caseRow(c, showVs)).join("")}</tbody>` : "");
  }
  function typicalIds(ruleId) {
    const cs = (S.case_samples || {})[ruleId];
    if (!cs) return new Set();
    if (Array.isArray(cs)) return new Set(cs.map((x) => (typeof x === "string" ? x : x && x.case_id)));
    return new Set([...(cs.median || cs.typical || [])].map((x) => (typeof x === "string" ? x : x && x.case_id)));
  }

  // ------------------------------------------------------------------ 6.2 Upcoming
  const crmOf = (f) => state.crmLocal.get(f.flag_id) || f.crm || { status: "none" };
  // Findings-2 #7: a step is ahead only when it is due after today; steps due today or earlier count as passed
  // (their dates were computed back from the expected tender, so "due in 0 d" said nothing).
  const isAhead = (s) => s.due > TODAY;
  const nextStep = (f) => [...(f.playbook || [])].sort((a, b) => (a.due < b.due ? -1 : 1)).find(isAhead) || null;
  const passedCount = (f) => (f.playbook || []).filter((s) => !isAhead(s)).length;
  // Flag.tier from the data; until the logic lane writes it, a flag is proven when its rule counts in the
  // headline (summary.headline_rules), else when the rule beats chance.
  const tierOf = (f) => f.tier || "proven"; // Flag.tier (contract default "proven")
  const showWindowOnly = (f) => tierOf(f) === "watch" || (ruleById.get(f.rule_id) || {}).status === "candidate";
  const strengthText = (f) => ruleStrength(ruleById.get(f.rule_id), tierOf(f)).text;
  const TIER_NAME = { proven: "Proven rules", watch: "Watch list", all: "All" };

  // ---- Supplier lens (owner's request via MAIN): summary.segments from the logic lane.
  // Membership: flag.segments / case.segments (lists of segment ids) if present, else the segment's
  // own flag_ids / case_ids lists. A segment without membership data matches nothing (never everything).
  const SEGS = (Array.isArray(S.segments) ? S.segments
    : Object.entries(S.segments || {}).map(([id, v]) => ({ id, ...v }))).filter((g) => g && g.id);
  const segById = new Map(SEGS.map((g) => [String(g.id), { ...g, flagSet: new Set(g.flag_ids || []), caseSet: new Set(g.case_ids || []) }]));
  const inSegFlag = (f) => {
    if (!state.seg) return true;
    const g = segById.get(state.seg);
    return !!g && (Array.isArray(f.segments) ? f.segments.includes(g.id) : g.flagSet.has(f.flag_id));
  };
  const inSegCase = (c) => {
    if (!state.seg) return true;
    const g = segById.get(state.seg);
    return !!g && (Array.isArray(c.segments) ? c.segments.includes(g.id) : g.caseSet.has(c.case_id));
  };
  const withSeg = (h) => (state.seg && !/[?&]seg=/.test(h) ? `${h}?seg=${encodeURIComponent(state.seg)}` : h);
  const go = (h) => { location.hash = withSeg(h); };
  const eurText = (v) => (v >= 1e9 ? `EUR ${(v / 1e9).toFixed(1)} billion` : v >= 1e6 ? `EUR ${(v / 1e6).toFixed(1)} million` : `EUR ${int(v)}`);

  function renderSegment() {
    const sel = $("segment");
    sel.hidden = !SEGS.length;
    if (!SEGS.length) return;
    if (!sel.options.length) {
      sel.innerHTML = `<option value="">All suppliers</option>` + SEGS.map((g) => `<option value="${esc(g.id)}">${esc(g.name || g.id)}</option>`).join("");
    }
    sel.value = state.seg;
    const g = segById.get(state.seg);
    $("figures").hidden = !!g;
    $("seg-line").hidden = !g;
    if (!g) return;
    // Counts come from the same flags and cases the tables show, so the line and the tables agree.
    const proven = FLAGS.filter((f) => tierOf(f) === "proven" && inWindow(f, 365) && inSegFlag(f)).length;
    const nCases = CASES.filter(inSegCase).length;
    const ev = g.evidence_path;
    const n = (v, path = ev) => evLink(path, int(v), "n");
    const parts = [`${n(proven)} proven ${proven === 1 ? "flag" : "flags"} in 12 months`];
    // Findings-2 #4: the register's nearest target date is a buyer's plan, not the legal deadline.
    const reg = g.inhouse_register || {};
    const regEv = g.inhouse_evidence || reg.source || ev;
    const planned = g.inhouse_planned_tender != null ? g.inhouse_planned_tender : reg.planned_tender;
    const nearest = g.inhouse_nearest_target || reg.nearest_target_date || reg.nearest_deadline || g.inhouse_deadline;
    const contracts = g.inhouse_contracts != null ? g.inhouse_contracts : reg.contracts;
    if (planned != null || contracts) {
      const value = g.inhouse_value_eur || reg.value_eur;
      const rows = planned != null
        ? `${n(planned, regEv)} register rows plan a tender${contracts ? ` <span class="muted nowrap">(of ${int(contracts)}${value ? `, ${esc(eurText(value))} in all` : ""})</span>` : ""}`
        : `${n(contracts, regEv)} in-house contracts in the register`;
      parts.push(rows +
        (nearest ? `<span class="sep"> · </span>nearest target date <span class="mono">${fmtDate(nearest)}</span>` : "") +
        `<span class="sep"> · </span>law: by <span class="mono">30.6.2027</span> (exceptions <span class="mono">30.6.2030</span>)`);
    }
    parts.push(`${n(nCases)} dated ${nCases === 1 ? "case" : "cases"}`);
    $("seg-line").innerHTML = `${esc(g.name || g.id)}: ` + parts.join('<span class="sep"> · </span>');
  }
  const inWindow = (f, days) => f.window_end >= TODAY && f.expected_date <= addDays(TODAY, days);
  const WINDOW_NAME = { 90: "90 days", 182: "6 months", 365: "12 months" };

  const inTier = (f) => (state.tier === "all" || tierOf(f) === state.tier) && inSegFlag(f);
  // Search matches at the start of a word ("Stara" finds Stara, not "alustara"; finding 14).
  const matcher = (q) => {
    if (!q) return () => true;
    const re = new RegExp(`(^|[^\\p{L}\\p{N}])${q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`, "iu");
    return (v) => v != null && re.test(String(v));
  };
  function visibleFlags(windowDays = state.window) {
    const m = matcher(state.search.trim());
    return FLAGS.filter((f) => inWindow(f, windowDays) && inTier(f))
      .filter((f) => !state.ruleFilter || f.rule_id === state.ruleFilter)
      .filter((f) => [f.buyer, f.buyer_id, f.what].some(m));
  }

  function crmCell(f) {
    const c = crmOf(f);
    const id = esc(f.flag_id);
    if (c.status === "pushed") return ext(c.deal_url, `In HubSpot · ${esc(c.stage || "Signal")}`);
    if (c.status === "queued") return `<span class="muted">Queued (offline)</span>`;
    if (c.status === "adding") return `<button class="btn" type="button" disabled>Adding…</button>`;
    if (c.status === "failed") return `<span class="error">Failed: ${esc(c.error || "unknown")}</span> <button class="btn" type="button" data-crm="${id}">Retry</button>`;
    return `<button class="btn" type="button" data-crm="${id}">${state.crm.mode === "hubspot" ? "Add to HubSpot" : "Add to CRM CSV"}</button>`;
  }

  function dueText(due) {
    const n = daysFrom(TODAY, due);
    return n <= state.actNowDays ? `<span class="act-now nowrap"><span class="num-strong">${fmtDate(due)}</span> due in ${n} d</span>` : `<span class="nowrap">due <span class="num-strong">${fmtDate(due)}</span></span>`;
  }
  // Act-now threshold (brief 12, project addition 1): the largest of 14 / 7 / 3 / 1 / 0 days that colours
  // at most a quarter of the rows of the active tier (finding 4: the brief's 14 -> 7 alone still
  // coloured more than a quarter).
  function actNowThreshold(rows) {
    const dues = rows.map((f) => { const s = nextStep(f); return s ? daysFrom(TODAY, s.due) : Infinity; });
    for (const d of [14, 7, 3, 1, 0]) if (!rows.length || dues.filter((n) => n <= d).length / rows.length <= 0.25) return d;
    return -1;
  }

  // In-house deadline strip (owner's pick, COORD Sat 15:33): today .. 2030 with the law's two deadlines and
  // the proven flags of the in-house rule as ticks at their expected date; ink = buyer has no TED notice
  // yet (signal from the in-house register), lighter = already on TED. A tick opens its flag.
  const INHOUSE_RULE = "inhouse-law-transition";
  const LAW_DATES = [["2027-06-30", "30.6.2027 deadline", "start"], ["2030-06-30", "30.6.2030 exceptions", "end"]];
  function inhouseStrip(el, show) {
    const flags = show ? FLAGS.filter((f) => f.rule_id === INHOUSE_RULE && tierOf(f) === "proven" && inSegFlag(f)) : [];
    el.hidden = !flags.length;
    if (!flags.length) { el.innerHTML = ""; return; }
    const lo = dayNum(TODAY), hi = dayNum("2030-12-31");
    const x = (d) => (((Math.min(Math.max(dayNum(d), lo), hi) - lo) / (hi - lo)) * 100).toFixed(2);
    const fresh = flags.filter((f) => f.signal.source_type === "inhouse_register").length;
    // Flags on the same date sit side by side, 5 px apart, so each one stays visible and clickable.
    const byDate = new Map();
    for (const f of [...flags].sort((a, b) => (a.flag_id < b.flag_id ? -1 : 1))) {
      if (!byDate.has(f.expected_date)) byDate.set(f.expected_date, []);
      byDate.get(f.expected_date).push(f);
    }
    const placed = [...byDate.values()].flatMap((g) => g.map((f, i) => [f, Math.round((i - (g.length - 1) / 2) * 5)]));
    const years = ["2027", "2028", "2029", "2030"];
    el.innerHTML = `<p class="small">In-house deadlines, Act 519/2026: <span class="mono">${flags.length}</span> proven flags at their expected date ·
        dark ticks: no notice on TED yet (<span class="mono">${fresh}</span>) · light ticks: already on TED (<span class="mono">${flags.length - fresh}</span>)</p>
      <div class="ih-labels">${LAW_DATES.map(([d, t, a]) => `<span class="ih-law-label ${a} mono small" style="left:${x(d)}%">${t}</span>`).join("")}</div>
      <div class="ih-axis">
        <span class="ih-line"></span>
        ${LAW_DATES.map(([d]) => `<span class="ih-law" style="left:${x(d)}%"></span>`).join("")}
        ${placed.map(([f, dx]) => `<a class="ih-tick${f.signal.source_type === "inhouse_register" ? " fresh" : ""}" style="left:calc(${x(f.expected_date)}% + ${dx}px)" href="#flag/${encodeURIComponent(f.flag_id)}" title="${esc(`${f.buyer} · ${f.what} · ≈ ${fmtDate(f.expected_date)}`)}" aria-label="${esc(`${f.buyer}, expected ${fmtDate(f.expected_date)}`)}"></a>`).join("")}
      </div>
      <div class="ih-years">${years.map((y) => `<span class="mono small" style="left:${x(`${y}-01-01`)}%">${y}</span>`).join("")}</div>`;
  }

  // ---- Method funnel (owner's demo flow, beat 0:20).
  function renderFunnel() {
    // summary.funnel (logic lane): {steps: [{id, label, n, evidence: [paths]}], notable_failures: [{what, lift, evidence}]}.
    const el = $("funnel");
    const F = S.funnel || {};
    const steps = new Map((F.steps || []).map((st) => [st.id, st]));
    // A step without its own evidence (beat_chance lists per-rule evidence) links to the headline's file for that count.
    const pathOf = (st) => (st && (Array.isArray(st.evidence) ? st.evidence[0] : st.evidence || st.evidence_path))
      || (st && st.id === "beat_chance" && (S.evidence || {}).n_beats) || "";
    const num = (st) => (st && st.n != null ? evLink(pathOf(st), int(st.n), "n") : "");
    const parts = [];
    if (steps.has("mined")) parts.push(`${num(steps.get("mined"))} tenders mined`);
    if (steps.has("stated_reason")) parts.push(`${num(steps.get("stated_reason"))} state their reason`);
    if (steps.has("search") || steps.has("miner_rules")) {
      parts.push([steps.get("search"), steps.get("miner_rules")].filter(Boolean).map(num).join("+") + " rules proposed");
    }
    if (steps.has("backtested")) parts.push(`${num(steps.get("backtested"))} catalogue rules tested against random dates`);
    if (steps.has("beat_chance")) parts.push(`${num(steps.get("beat_chance"))} beat chance`);
    // Steps with other ids: shown with their own label, so nothing the logic lane adds is dropped silently.
    for (const st of F.steps || []) {
      if (!["mined", "stated_reason", "clusters", "search", "miner_rules", "backtested", "beat_chance"].includes(st.id) && st.n != null) {
        parts.push(`${num(st)} ${esc(st.label || st.id)}`);
      }
    }
    el.hidden = !parts.length;
    if (!parts.length) return;
    const fail = (F.notable_failures || [])[0];
    el.innerHTML = parts.map((p) => `<span class="nowrap">${p}</span>`).join(' <span class="muted">→</span> ') +
      (fail ? `<span class="sep"> · </span><span class="nowrap">failed: ${esc(fail.what || fail.rule_id)} ${evLink(fail.evidence || fail.evidence_path, `${Number(fail.lift).toFixed(2)}×`, "mono n")}</span>` : "");
  }

  // ---- Live agent tab (owner's demo flow, last beat): summary.watcher, the logic lane's snapshot of the
  // Maritime agent (scripts/watcher_pull.py -> data/derived/watcher_status.json).
  function renderLive() {
    const W = S.watcher;
    const el = $("live-body");
    if (!W) {
      el.innerHTML = `<h2 class="live-head">Live agent on Maritime</h2>
        <p>This build has no record from the Maritime agent (summary.watcher is missing). Run <code>python -I scripts/watcher_pull.py</code>, then <code>python -I site/build.py</code>.</p>`;
      return;
    }
    const ev = W.evidence_path || "data/derived/watcher_status.json";
    const o = W.outcomes || {};
    const scan = W.last_scan || {};
    const hits = W.hits || [];
    const top = (W.top_flags || []).slice(0, 12);
    const nRules = W.n_rules != null ? W.n_rules : (S.beats_chance_rules || []).length;
    const when = (iso) => (iso ? `${fmtDate(iso)}${String(iso).length > 10 ? ` ${String(iso).slice(11, 16)}` : ""}` : "");
    const n = (v) => evLink(ev, int(v || 0), "num-strong n");
    el.innerHTML = `<h2 class="live-head">Running on Maritime: scans new Finnish TED notices every morning with the
        ${evLink(ev, int(nRules), "n")} rules that beat chance, and grades itself</h2>
      <p class="small muted meta-line">${[
        W.agent ? `Agent ${mono(W.agent)}` : "",
        scan.time ? `last scan <span class="mono">${esc(when(scan.time))}</span>` : "",
        scan.notices != null ? `<span class="mono">${int(scan.notices)}</span> notices scanned` : "",
        W.record_since ? `record since <span class="mono">${esc(when(W.record_since))}</span>` : "",
        W.pulled_at ? `snapshot <span class="mono">${esc(when(W.pulled_at))}</span>` : "",
      ].filter(Boolean).map((t) => `<span class="nowrap">${t}</span>`).join('<span aria-hidden="true">·</span>')}</p>
      <p class="live-board meta-line"><span class="nowrap">Its predictions: ${n(o.open)} open</span>
        <span class="nowrap">· ${n(o.call_arrived)} arrived</span>
        <span class="nowrap">· ${n(o.window_closed)} missed</span>
        ${o.call_published ? `<span class="nowrap muted">· ${int(o.call_published)} already called when flagged</span>` : ""}</p>
      <h3 class="psec-title">Predictions that arrived</h3>
      ${hits.length ? `<table class="tbl live-tbl"><thead><tr><th class="fit">Signal (X)</th><th class="fit">Call (Y)</th><th class="fit">Lead</th><th>Buyer</th><th>Rule</th></tr></thead><tbody>
        ${hits.map((h) => `<tr>
          <td class="fit"><span class="mono">${fmtDate(h.signal_date)}</span> ${ext(h.signal_url, esc(h.signal_notice || "notice"), "mono")}</td>
          <td class="fit"><span class="mono">${fmtDate(h.call_date)}</span> ${ext(h.call_url, esc(h.call_notice || "notice"), "mono")}</td>
          <td class="fit"><span class="num-strong">${h.lead_days != null ? `${int(h.lead_days)} d` : "—"}</span></td>
          <td class="flex"><div class="ell" title="${esc(h.buyer)}">${esc(h.buyer)}</div></td>
          <td class="flex"><div class="ell" title="${esc(ruleName(h.rule_id))}">${esc(ruleName(h.rule_id))}</div></td></tr>`).join("")}
        </tbody></table>` : `<p class="muted">None yet: an open prediction becomes "arrived" when the call shows up on TED, or "missed" when its window ends.</p>`}
      <h3 class="psec-title">Latest scan: top flags</h3>
      ${top.length ? `<table class="tbl live-tbl"><thead><tr><th>Buyer</th><th>Rule</th><th>Why</th><th class="fit">Signal</th></tr></thead><tbody>
        ${top.map((f) => `<tr>
          <td class="flex"><div class="ell" title="${esc(f.buyer)}">${esc(f.buyer)}</div><div class="small muted ell" title="${esc(f.what)}">${esc(f.what)}</div></td>
          <td class="flex"><div class="ell" title="${esc(f.rule || "")}">${esc(ruleName(f.rule_id))}</div></td>
          <td class="flex"><div class="clamp2" title="${esc(dmy(f.why))}">${tx(f.why)}</div>${f.next_step ? `<div class="small muted ell" title="${esc(f.next_step)}">Next: ${tx(f.next_step)}</div>` : ""}</td>
          <td class="fit"><span class="mono">${fmtDate(f.signal_date)}</span> ${ext(f.signal_url, "notice", "small")}</td></tr>`).join("")}
        </tbody></table>` : `<p class="muted">No flags in the latest scan.</p>`}
      ${replaySection(W.replay)}`;
  }

  // Replay track record (MAIN, Sat 16:28): summary.watcher.replay = the agent's "replay json" (or its
  // "summary" part): per rule flags / hits / missed / open, matured share vs the backtest, overlap label.
  function replaySection(raw) {
    if (!raw) return "";
    const R = raw.summary || raw;
    const ev = raw.evidence_path || R.evidence_path || "evidence/watcher-replay-2026-11-28.json";
    const n = (v, cls = "n") => evLink(ev, int(v || 0), cls);
    const pct = (x) => (x == null ? "\u2014" : `${(x * 100).toFixed(1)}\u00a0%`);
    // Findings-2 #5: dates live under period (or summary.period); rules is a list with rule_id (or a map).
    const P = R.period || raw.period || R;
    const from = P.from || R.from, to = P.to || R.to;
    const rules = (Array.isArray(R.rules) ? R.rules.map((r) => [r.rule_id, r]) : Object.entries(R.rules || {}))
      .sort((a, b) => (b[1].flags || 0) - (a[1].flags || 0));
    const best = (R.best_hits || raw.best_hits || []).slice(0, 3);
    const notice = (u) => String(u || "").split("/").pop();
    return `<h3 class="psec-title">Track record: replay of every morning since ${fmtDate(from)}</h3>
      <p>A replay runs the agent once for each publication day from <span class="mono">${fmtDate(from)}</span> to
        <span class="mono">${fmtDate(to)}</span>; each day it saw only the notices public that day, then calls that came later
        grade its flags. ${n(R.publication_days)} publication days, ${n(R.notices)} notices, ${n(R.flags)} flags.</p>
      ${rules.length ? `<table class="tbl live-tbl replay-tbl"><thead><tr><th class="w-rrule">Rule</th><th class="fit">Flags</th><th class="fit">Came true</th>
        <th class="fit">Missed</th><th class="fit">Still open</th><th class="fit">Median lead</th><th class="w-rmat">Matured flags vs the backtest</th></tr></thead><tbody>
        ${rules.map(([id, r]) => `<tr>
          <td class="flex"><div class="ell" title="${esc(r.name || ruleName(id))}">${esc(r.name || ruleName(id))}</div>
            <div class="small muted">${tx(r.overlap || "")}</div></td>
          <td class="fit">${n(r.flags, "mono n")}${r.register_calls ? `<div class="small muted">${n(r.register_calls, "mono n")} already called</div>` : ""}</td>
          <td class="fit">${n(r.hits, "mono n")}</td>
          <td class="fit">${n(r.missed, "mono n")}</td>
          <td class="fit">${n(r.open, "mono n")}</td>
          <td class="fit">${r.median_lead_days_of_hits != null ? evLink(ev, `${int(r.median_lead_days_of_hits)} d`, "mono n") : '<span class="muted">—</span>'}</td>
          <td class="flex">${r.matured ? `matured: ${n(r.matured_hits, "mono n")} / ${n(r.matured, "mono n")} = ${evLink(ev, pct(r.hit_share_of_matured), "mono n")}
              · backtest ${evLink(ev, pct(r.backtest_hit_share), "mono n")} vs ${evLink(ev, pct(r.backtest_chance_share), "mono n")} by chance`
            : '<span class="muted">windows still open</span>'}</td></tr>`).join("")}
        </tbody></table>` : ""}
      ${best.length ? `<p class="heading">Best hits in the replay</p><ul class="past">${best.map((h) => `<li>
          <span class="mono">${fmtDate(h.signal_date)}</span> ${ext(h.signal, esc(notice(h.signal)), "mono")} →
          <span class="mono">${fmtDate(h.call_date)}</span> ${ext(h.call, esc(notice(h.call)), "mono")}
          <span class="num-strong">${int(h.lead_days)} d</span>
          <span>${esc(h.buyer)}</span><span class="small muted">${esc(ruleName(h.rule_id))}</span></li>`).join("")}</ul>` : ""}`;
  }

  function renderUpcoming() {
    inhouseStrip($("inhouse-upcoming"), state.ruleFilter === INHOUSE_RULE);
    const all = visibleFlags();
    state.actNowDays = actNowThreshold(FLAGS.filter((f) => inWindow(f, state.window) && inTier(f)));
    const flagRules = [...new Set(FLAGS.map((f) => f.rule_id))];
    const visRules = new Set(all.map((f) => f.rule_id));
    const ruleConstant = flagRules.length === 1 || (visRules.size <= 1 && all.length > 0);
    const notes = [];
    if (flagRules.length === 1) notes.push(`All flags from: ${esc(ruleName(flagRules[0]))}`);
    if (state.actNowDays < 14) notes.push(state.actNowDays < 0 ? "no due-soon highlight (more than a quarter of rows due today)"
      : `highlight: due within ${state.actNowDays} ${state.actNowDays === 1 ? "day" : "days"}`);
    const computed = S.flags_computed_at || (FLAGS[0] && FLAGS[0].computed_at);
    if (computed && isStale(computed)) notes.push(`<span class="stale">Flags computed ${fmtDate(computed)}</span>`);
    notes.push(state.crm.mode === "hubspot" ? "CRM: HubSpot" : `CRM: CSV mode (${esc(state.crm.reason)})`);
    $("filter-note").innerHTML = notes.join(" · ");
    $("flag-count").textContent = `${all.length} ${all.length === 1 ? "flag" : "flags"}`;
    for (const ch of document.querySelectorAll("#filters [data-window]")) {
      const w = +ch.dataset.window;
      ch.setAttribute("aria-pressed", String(w === state.window));
      ch.innerHTML = `${WINDOW_NAME[w]} <span class="mono">${int(visibleFlags(w).length)}</span>`;
    }
    for (const ch of document.querySelectorAll("#filters [data-tier]")) ch.setAttribute("aria-pressed", String(ch.dataset.tier === state.tier));
    const sel = $("rule-filter");
    sel.innerHTML = `<option value="">All rules</option>` + flagRules.map((id) => `<option value="${esc(id)}">${esc(ruleName(id))}</option>`).join("");
    sel.value = state.ruleFilter;
    sel.hidden = flagRules.length <= 1;

    const { key, dir } = state.flagSort;
    const val = (f) => (key === "buyer" ? f.buyer.toLowerCase() : key === "next" ? ((nextStep(f) || {}).due || "9999") + f.expected_date : f.expected_date);
    all.sort((a, b) => (val(a) < val(b) ? -dir : val(a) > val(b) ? dir : a.flag_id < b.flag_id ? -1 : 1));

    const empty = $("flags-empty");
    const t = $("flags");
    if (!all.length) {
      t.innerHTML = "";
      $("flags-more").hidden = true;
      empty.hidden = false;
      const inWin = FLAGS.filter((f) => inWindow(f, state.window)).length;
      // PARALLAX-QUESTION: the brief has no text for "search or rule filter matches nothing"; this one says so plainly.
      empty.innerHTML = !FLAGS.length ? "<p>No live rule has fired yet.</p>" :
        inWin ? `<p>No flags in the next ${WINDOW_NAME[state.window]} match this search, rule or list (${TIER_NAME[state.tier]}).</p>` :
        `<p>No tenders expected in the next ${WINDOW_NAME[state.window]}. Widen the window:</p>
         <p class="chips">${[90, 182, 365].map((w) => `<button class="chip" type="button" data-window="${w}" aria-pressed="${w === state.window}">${WINDOW_NAME[w]}</button>`).join("")}</p>`;
      return;
    }
    empty.hidden = true;
    const arrow = (k) => (key === k ? (dir > 0 ? " ↑" : " ↓") : "");
    // Findings-2 #12: the phone shows cards 50 at a time.
    const phone = matchMedia("(max-width: 640px)").matches;
    const shown = phone ? all.slice(0, state.flagLimit) : all;
    const rows = shown.map((f) => {
      const s = nextStep(f);
      const act = s && daysFrom(TODAY, s.due) <= state.actNowDays;
      const np = passedCount(f);
      const passedNote = np ? `<div class="small muted">${np} earlier ${np === 1 ? "step" : "steps"} passed</div>` : "";
      // Finding 7: proven rules show the expected date and how it was derived; watch-list and candidate
      // rules show the window only (no point date for a rule without proven timing).
      const exp = showWindowOnly(f)
        ? `<span class="mono">${fmtDate(f.window_start)} – ${fmtDate(f.window_end)}</span><div class="small muted">window</div>`
        : `<span class="num-strong">≈ ${fmtDate(f.expected_date)}</span>
          <div class="mono small muted">${fmtDate(f.window_start)} – ${fmtDate(f.window_end)}</div>`;
      return `<tr data-flag="${esc(f.flag_id)}">
        <td class="fit">${exp}${f.expected_basis && !showWindowOnly(f) ? `<div class="small muted basis-line clamp2" title="${esc(f.expected_basis)}">${esc(f.expected_basis)}</div>` : ""}</td>
        <td class="flex w-buyer"><div class="ell" title="${esc(f.buyer)}">${esc(f.buyer)}</div>${f.buyer_id ? `<div class="mono small">${esc(f.buyer_id)}</div>` : ""}</td>
        <td class="flex w-what"><div class="ell" title="${esc(f.what)}">${esc(f.what)}</div>
          <div class="small muted ell rule-inline${ruleConstant ? " always" : ""}" title="${esc(ruleName(f.rule_id))}">${ruleConstant ? "" : `${esc(ruleName(f.rule_id))} · `}${esc(strengthText(f))}</div></td>
        ${ruleConstant ? "" : `<td class="flex col-rule w-rule"><div class="ell" title="${esc(ruleName(f.rule_id))}">${esc(ruleName(f.rule_id))}</div><div class="small muted">${esc(strengthText(f))}</div></td>`}
        <td class="fit"><span class="mono">${fmtDate(f.signal.date)}</span> ${ext(f.signal.source_url, "notice", "small")}</td>
        <td class="flex w-next${act ? " act-now-cell" : ""}">${s ? `<div class="ell" title="${esc(s.step)}">${esc(s.step)}</div><div class="due">${dueText(s.due)}</div>` : '<span class="muted">No step ahead</span>'}${passedNote}</td>
        <td class="fit cell-crm" data-crmcell="${esc(f.flag_id)}">${crmCell(f)}</td>
      </tr>`;
    }).join("");
    t.innerHTML = `<colgroup><col><col class="w-buyer"><col class="w-what">${ruleConstant ? "" : '<col class="col-rule">'}<col><col><col></colgroup>
      <thead><tr>
        <th class="sortable fit" data-fsort="expected">Expected tender${arrow("expected")}</th>
        <th class="sortable w-buyer" data-fsort="buyer">Buyer${arrow("buyer")}</th>
        <th class="w-what">What</th>
        ${ruleConstant ? "" : '<th class="col-rule">Rule</th>'}
        <th class="fit">Signal</th>
        <th class="sortable w-next" data-fsort="next">Next step${arrow("next")}</th>
        <th class="fit">CRM</th>
      </tr></thead><tbody>${rows}</tbody>`;
    const more = $("flags-more");
    const left = all.length - shown.length;
    more.hidden = left <= 0;
    more.textContent = left > 0 ? `Show ${Math.min(50, left)} more (${int(left)} not shown)` : "";
  }

  // ------------------------------------------------------------------ CRM
  const CSV_HUBSPOT = ["Deal name", "Deal stage", "Close date", "Amount", "Description", "Next step",
    "signal_id", "signal_rule", "signal_date", "signal_source_url", "tender_window_start", "tender_window_end",
    "buyer_y_tunnus", "signal_quote", "rule_track_record", "last_tender_url"];
  const CSV_SF = ["Name", "StageName", "CloseDate", "Amount", "NextStep", "Description"];

  function trackRecord(r) {
    const b = r && r.backtest;
    if (!b) return "";
    return `${b.hits} / ${b.n} vs ${b.control_mean.toFixed(1)} by chance (${b.lift.toFixed(2)}×)` +
      (b.median_lead_days != null ? ` · median lead ${Math.round(b.median_lead_days)} d` : "");
  }
  function pastList(label, cs, empty) {
    if (!cs.length) return empty ? `<p>${label}</p><p class="muted">${empty}</p>` : "";
    return `<p>${label}</p><ul class="past">${cs.map((c) => `<li><span class="mono">${fmtDate(c.signal.date)}</span> ${ext(c.signal.source_url, "signal", "small")} → <span class="mono">${fmtDate(c.tender.date)}</span> ${ext(c.tender.url, esc(c.tender.notice_ref), "mono")}</li>`).join("")}</ul>`;
  }
  function lastTenderUrl(f) {
    const past = (f.past_case_ids || []).map((id) => caseById.get(id)).filter(Boolean).sort((a, b) => (a.tender.date < b.tender.date ? 1 : -1));
    const own = past.filter((c) => sameBuyer(c, f));
    return own.length ? own[0].tender.url : "";
  }
  function sameBuyer(c, f) {
    const b = (c.tender && c.tender.buyer_id) || "";
    return !!b && b === (f.buyer_id || "");
  }
  function dealFields(f) {
    const r = ruleById.get(f.rule_id);
    const s = nextStep(f);
    const quote = f.signal.quote && f.signal.quote_verified === true ? f.signal.quote : "";
    return [
      ["dealname", `${f.buyer} · ${f.what}`.slice(0, 120)],
      ["dealstage", "Signal"],
      ["closedate", f.expected_date],
      ["amount", f.value_eur != null ? String(f.value_eur) : ""],
      ["description", `${f.basis} ${r ? r.logic : ""}`.trim()],
      ["hs_next_step", s ? `${s.step} by ${fmtDate(s.due)}` : ""],
      ["signal_id", f.flag_id],
      ["signal_rule", r ? r.name : f.rule_id],
      ["signal_date", f.signal.date],
      ["signal_source_url", f.signal.source_url],
      ["tender_window_start", f.window_start],
      ["tender_window_end", f.window_end],
      ["buyer_y_tunnus", f.buyer_id || ""],
      ["signal_quote", quote],
      ["rule_track_record", trackRecord(r)],
      ["last_tender_url", lastTenderUrl(f)],
    ];
  }
  const csvCell = (v) => `"${String(v == null ? "" : v).replace(/"/g, '""')}"`;
  function download(name, text) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob(["﻿" + text], { type: "text/csv;charset=utf-8" }));
    a.download = name;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  }
  function csvDownload(f) {
    const v = Object.fromEntries(dealFields(f));
    const hub = [v.dealname, v.dealstage, v.closedate, v.amount, v.description, v.hs_next_step,
      v.signal_id, v.signal_rule, v.signal_date, v.signal_source_url, v.tender_window_start, v.tender_window_end,
      v.buyer_y_tunnus, v.signal_quote, v.rule_track_record, v.last_tender_url];
    const desc = [v.description, `Rule: ${v.signal_rule}`, v.signal_quote ? `Quote: ${v.signal_quote}` : "",
      `Signal: ${v.signal_source_url}`, `Window: ${v.tender_window_start} .. ${v.tender_window_end}`,
      v.rule_track_record ? `Track record: ${v.rule_track_record}` : "", v.last_tender_url ? `Last tender: ${v.last_tender_url}` : ""]
      .filter(Boolean).join("\n");
    const sf = [v.dealname, "Prospecting", v.closedate, v.amount, v.hs_next_step.slice(0, 255), desc];
    const safe = f.flag_id.replace(/[^\w-]+/g, "_");
    download(`hubspot_import_${safe}.csv`, CSV_HUBSPOT.map(csvCell).join(",") + "\r\n" + hub.map(csvCell).join(",") + "\r\n");
    download(`salesforce_opportunities_${safe}.csv`, CSV_SF.map(csvCell).join(",") + "\r\n" + sf.map(csvCell).join(",") + "\r\n");
  }
  function refreshCrm(flagId) {
    const f = flagById.get(flagId);
    for (const el of document.querySelectorAll(`[data-crmcell="${CSS.escape(flagId)}"]`)) el.innerHTML = crmCell(f);
  }
  async function crmAction(flagId) {
    const f = flagById.get(flagId);
    if (!f) return;
    if (state.crm.mode !== "hubspot") { csvDownload(f); return; }
    state.crmLocal.set(flagId, { status: "adding" });
    refreshCrm(flagId);
    try {
      const res = await fetch("/api/crm/push", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ flag_id: flagId }) });
      const c = await res.json();
      state.crmLocal.set(flagId, c && c.status ? c : { status: "failed", error: "HubSpot unreachable" });
    } catch (e) {
      state.crmLocal.set(flagId, { status: "failed", error: "HubSpot unreachable" });
    }
    refreshCrm(flagId);
  }
  async function crmHealth() {
    if (location.protocol === "file:") return;
    try {
      const ctl = new AbortController();
      const timer = setTimeout(() => ctl.abort(), 1500);
      const res = await fetch("/api/health", { signal: ctl.signal });
      clearTimeout(timer);
      const h = await res.json();
      if (h && h.crm === "ready") state.crm = { mode: "hubspot", reason: "" };
      else state.crm = { mode: "csv", reason: h && h.crm === "no key" ? "HubSpot key missing" : "HubSpot unreachable" };
    } catch (e) {
      state.crm = { mode: "csv", reason: "serve.py not running" };
    }
    render();
  }

  // ------------------------------------------------------------------ 6.3 panel
  const sec = (n, title, body) => `<section class="psec"><div class="psec-n">${n}</div><div class="psec-body"><h3 class="psec-title">${title}</h3>${body}</div></section>`;
  // Finding 8: split the raw text first and escape each piece, so digits inside "&#39;" are never wrapped.
  const strongNums = (text) => dmy(text).split(/(\d{1,2}\.\d{1,2}\.\d{4}|\d{1,8}-\d{4}|\d+)/)
    .map((p, i) => (i % 2 ? `<span class="num-strong">${esc(p)}</span>` : esc(p))).join("");

  function timeline(events) {
    events.sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : a.order - b.order));
    return `<ol class="timeline">${events.map((e) => `<li><span class="mk ${e.notice ? "notice" : ""}" aria-hidden="true"></span>
      <div class="tl-line"><span class="mono">${fmtDate(e.date)}</span><span>${e.label}</span>${e.link || ""}</div>
      ${e.sub ? `<div class="small muted">${e.sub}</div>` : ""}</li>`).join("")}</ol>`;
  }

  function tenderSection(t) {
    return `<dl class="kv">
      <dt>Ref</dt><dd>${ext(t.url, esc(t.ref), "mono")}</dd>
      <dt>Buyer</dt><dd>${esc(t.buyer)}${t.buyer_id ? ` <span class="mono">${esc(t.buyer_id)}</span>` : ""}</dd>
      <dt>Title</dt><dd>${tx(t.title)}</dd>
      <dt>Published</dt><dd class="mono">${fmtDate(t.date)}</dd>
      ${t.in_viran_set == null ? "" : `<dt>In Viran's Hugging Face set</dt><dd>${t.in_viran_set ? "yes" : "no (found on TED)"}</dd>`}
    </dl>`;
  }

  // Shape used by both Check result and Case.
  // Head-start track (owner's pick, COORD Sat 15:33): one day axis drawn to scale. marks: {date, kind:
  // signal|notice|call|expected|today, name, row: top|bottom, align: start|center|end, prio}; gaps: {from, to,
  // text}; band: {from, to}. Labels that collide after layout are hidden by priority (fitTracks); every
  // date stays in the list below the track.
  function headStart(marks, gaps = [], band = null, aria = "") {
    const dates = [...marks.map((m) => m.date), ...(band ? [band.from, band.to] : [])].filter(Boolean);
    const lo = Math.min(...dates.map(dayNum)), hi = Math.max(...dates.map(dayNum));
    const span = Math.max(1, hi - lo);
    const x = (d) => (((dayNum(d) - lo) / span) * 100).toFixed(2);
    const label = (m) => `<span class="hs-label ${m.align}" data-prio="${m.prio || 1}" style="left:${x(m.date)}%">
      <span class="hs-name">${m.name}</span><span class="mono small">${m.prefix || ""}${fmtDate(m.date)}</span></span>`;
    const row = (r) => marks.filter((m) => m.row === r && m.name);
    const top = row("top"), bottom = row("bottom");
    const lineFrom = Math.min(...marks.filter((m) => m.kind !== "today").map((m) => dayNum(m.date)));
    return `<div class="hs" role="img" aria-label="${esc(aria)}">
      ${top.length ? `<div class="hs-row hs-top">${top.map(label).join("")}</div>` : ""}
      <div class="hs-axis">
        ${gaps.map((g) => `<span class="hs-gap" style="left:${x(g.from)}%;width:${(x(g.to) - x(g.from)).toFixed(2)}%"><span>${g.text}</span></span>`).join("")}
        <span class="hs-line" style="left:${(((lineFrom - lo) / span) * 100).toFixed(2)}%;right:0"></span>
        ${band ? `<span class="hs-band" style="left:${x(band.from)}%;width:${(x(band.to) - x(band.from)).toFixed(2)}%"></span>` : ""}
        ${marks.map((m) => `<span class="hs-mk ${m.kind}" style="left:${x(m.date)}%" title="${esc(`${m.title || m.name || ""} ${fmtDate(m.date)}`)}"></span>`).join("")}
      </div>
      ${bottom.length ? `<div class="hs-row hs-bottom">${bottom.map(label).join("")}</div>` : ""}
    </div>`;
  }
  // After layout: keep labels inside the track, hide the lower-priority one of two that overlap, hide gap
  // texts wider than their gap.
  function fitTracks(root) {
    for (const hs of root.querySelectorAll(".hs")) {
      const box = hs.getBoundingClientRect();
      for (const g of hs.querySelectorAll(".hs-gap")) {
        const t = g.firstElementChild;
        t.hidden = false;
        if (t.scrollWidth + 8 > g.clientWidth) t.hidden = true;
      }
      for (const rowEl of hs.querySelectorAll(".hs-row")) {
        const labels = [...rowEl.querySelectorAll(".hs-label")];
        for (const l of labels) {
          l.hidden = false;
          l.style.transform = "";
          const r = l.getBoundingClientRect();
          if (r.left < box.left) l.style.transform = `translateX(${box.left - r.left}px)`;
          else if (r.right > box.right) l.style.transform = `translateX(${box.right - r.right}px)`;
        }
        const shown = labels.slice().sort((a, b) => b.dataset.prio - a.dataset.prio);
        const kept = [];
        for (const l of shown) {
          const r = l.getBoundingClientRect();
          if (kept.some((k) => r.left < k.right + 8 && r.right + 8 > k.left)) l.hidden = true;
          else kept.push(r);
        }
      }
    }
  }
  window.addEventListener("resize", () => fitTracks(document));

  // Findings-2 #3: where Viran's first notice comes from. hilma: refs are Viran's own set; ted: refs are TED.
  const viranSource = (vf) => {
    const ref = String((vf && vf.notice_ref) || "");
    return /^hilma:/i.test(ref) ? "Viran's set" : /^ted:|^\d{1,8}-\d{4}$/i.test(ref) ? "TED" : "";
  };
  const viranFirstLabel = (vf) => {
    const bits = [vf && vf.kind && vf.kind !== "call" ? esc(vf.kind) : "", viranSource(vf)].filter(Boolean);
    return `First notice Viran could see${bits.length ? ` (${bits.join(", ")})` : ""}`;
  };
  function traceSections(t, signals, viranFirst, leadVsViran) {
    const ev = signals.map((s) => ({
      date: s.date, order: 0, notice: false,
      label: `${esc(ruleName(s.rule_id))}: ${tx(s.title)}`, link: ext(s.source_url, "source", "small"),
    }));
    const viranIsCall = viranFirst && viranFirst.date === t.date && (viranFirst.kind === "call" || !viranFirst.kind);
    if (viranFirst && !viranIsCall) {
      ev.push({ date: viranFirst.date, order: 1, notice: true,
        label: viranFirstLabel(viranFirst),
        link: viranFirst.notice_ref ? ext(tedUrl(viranFirst.notice_ref), esc(viranFirst.notice_ref), "mono") : "" });
    }
    ev.push({ date: t.date, order: 2, notice: true,
      label: `Call for tenders${viranIsCall ? ` (the first notice Viran could see${viranSource(viranFirst) ? `, ${viranSource(viranFirst)}` : ""})` : ""}`, link: ext(t.url, esc(t.ref), "mono") });
    let lead = "", track = "";
    if (signals.length) {
      const first = signals.reduce((a, b) => (a.date <= b.date ? a : b));
      // Viran's first notice is drawn only when it came before the call (lead_vs_viran < lead).
      const vDays = leadVsViran != null && leadVsViran > 0 && leadVsViran < first.lead_days ? leadVsViran : null;
      const vDate = vDays != null ? (viranFirst && viranFirst.date < t.date ? viranFirst.date : addDays(first.date, vDays)) : null;
      const marks = [
        ...signals.filter((s) => s !== first).map((s) => ({ date: s.date, kind: "signal", title: "Signal" })),
        { date: first.date, kind: "signal", name: "Signal public", row: "bottom", align: "start", prio: 3 },
        ...(vDate ? [{ date: vDate, kind: "notice", name: `First notice Viran could see${viranFirst && viranFirst.kind && viranFirst.kind !== "call" ? ` (${esc(viranFirst.kind)})` : ""}`, row: "top", align: "center", prio: 2 }] : []),
        { date: t.date, kind: "call", name: "Call for tenders", row: "bottom", align: "end", prio: 3 },
      ];
      const gaps = vDate
        ? [{ from: first.date, to: vDate, text: `${int(vDays)} d` }, { from: vDate, to: t.date, text: `${int(daysFrom(vDate, t.date))} d` }]
        : [{ from: first.date, to: t.date, text: `${int(first.lead_days)} d` }];
      track = headStart(marks, gaps, null,
        `Signal public ${fmtDate(first.date)}, ${vDate ? `Viran's first notice ${fmtDate(vDate)}, ` : ""}call for tenders ${fmtDate(t.date)}: ${first.lead_days} days`);
      // PARALLAX-QUESTION: tests/hero.spec.mjs pins the words "days before the first notice in Viran's data"
      // in this sentence, so they stay here (with the source named after them); everywhere else the label is
      // "first notice Viran could see". Change both together once MAIN updates the test.
      // MAIN 20:40: also when Viran's first notice IS the call (Velora: 108 d before the restart call Viran saw).
      const vs = viranFirst && viranFirst.date <= t.date && leadVsViran > 0;
      const src = vs ? [viranFirst.kind ? (viranFirst.kind === "call" ? "the call itself" : esc(viranFirst.kind)) : "", viranSource(viranFirst) ? `on ${viranSource(viranFirst)}` : ""].filter(Boolean).join(" ") : "";
      lead = `<p class="lead-sentence">Public <span class="num-strong">${int(first.lead_days)}</span> days before the tender` +
        (vs ? `, <span class="num-strong">${int(leadVsViran)}</span> days before the first notice in Viran's data${src ? ` <span class="src">(${src})</span>` : ""}` : "") +
        `<span class="sep"> · </span>${strengthTag(ruleById.get(first.rule_id))}</p>`;
    }
    return { timeline: timeline(ev), track, lead };
  }
  // The buyer's own words, verified: the tender's quote first, else the signal's. Shown once, at the top.
  function topQuote(signals, t) {
    if (t.quote && t.quote_verified === true) return { text: t.quote, src: ext(t.url, esc(t.ref), "mono"), who: "The buyer's own words in the tender:" };
    const s = signals.find((x) => x.quote && x.quote_verified === true);
    return s ? { text: s.quote, src: ext(s.source_url, "source"), who: "The buyer's own words in the signal:" } : null;
  }
  const quoteBlock = (q) => (q ? `<p>${q.who}</p><blockquote class="quote">${esc(q.text)}</blockquote><p class="small">Quote checked against the source · ${q.src}</p>` : "");

  // Finding 11: the rule's key parameter. No contract field carries it yet, so it is read from the signal's
  // own one-line title (e.g. "contract ends 2026-04-30").
  // PARALLAX-QUESTION: ask MAIN for Signal.key_date + key_label instead of parsing the title.
  function keyParameter(title) {
    const m = String(title || "").match(/(contract ends|ends|end date|deadline|closed with no winner|cancelled|discontinued|register(?:ed)?)\D{0,20}(\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.\d{4})/i);
    if (!m) return "";
    const label = /end/i.test(m[1]) ? "Stated contract end" : /deadline/i.test(m[1]) ? "Deadline" : /register/i.test(m[1]) ? "Register date" : "Procedure failed";
    return `<p>${label}: <span class="num-strong">${esc(dmy(m[2]))}</span></p>`;
  }
  function whySection(signals, t, shown = "") {
    return signals.map((s) => {
      const r = ruleById.get(s.rule_id) || {};
      const q = s.quote && s.quote_verified === true && s.quote !== shown
        ? `<blockquote class="quote">${esc(s.quote)}</blockquote><p class="small">Quote checked against the source · ${ext(s.source_url, "source")}</p>` : "";
      const tq = t.quote && t.quote_verified === true && t.quote !== s.quote && t.quote !== shown
        ? `<p>The buyer's own words in the tender:</p><blockquote class="quote">${esc(t.quote)}</blockquote><p class="small">Quote checked against the source · ${ext(t.url, esc(t.ref), "mono")}</p>` : "";
      return `<div><p class="heading">${esc(r.name || s.rule_id)}</p>
        <p>${tx(r.logic || "")}</p>
        <p>The signal says: ${tx(s.title)}</p>
        ${keyParameter(s.title)}
        <p>Here: signal public <span class="mono">${fmtDate(s.date)}</span>, call for tenders <span class="mono">${fmtDate(t.date)}</span>: <span class="mono">${int(s.lead_days)}</span> days.</p>
        ${q}${tq}</div>`;
    }).join("");
  }

  function liveTodaySection(ruleIds) {
    return [...new Set(ruleIds)].map((id) => {
      const n = FLAGS.filter((f) => f.rule_id === id && inWindow(f, 365)).length;
      return `<p><span class="mono">${n}</span> upcoming ${n === 1 ? "tender" : "tenders"} flagged by ${esc(ruleName(id))}</p>
        <p><a href="#upcoming/rule/${encodeURIComponent(id)}">Show in Upcoming</a></p>`;
    }).join("");
  }

  function coverageLine() {
    return `Rules cover <span class="mono">${int(S.k_covered || 0)}</span> of <span class="mono">${int(S.n_viran_fi || 0)}</span> Finnish tenders in Viran's set.`;
  }

  function panelCheck(input) {
    const res = check(input);
    if (res.error) return null;
    if (res.notFinnish) {
      return { kind: "Tender check", title: esc(res.ref), body: sec(1, "Not in our data", `<p>Rules cover Finnish buyers only. ${ext(tedUrl(res.ref), `Open ${esc(res.ref)} on TED`)}</p>`) };
    }
    if (!res.check) {
      return { kind: "Tender check", title: esc(res.ref), body: sec(1, "Not in our data",
        `<p>We have no notice <span class="mono">${esc(res.ref)}</span> in the TED snapshot (Finnish buyers, 2023-2026) or Viran's set.</p>
         ${tedUrl(res.ref) ? `<p>${ext(tedUrl(res.ref), `Open ${esc(res.ref)} on TED`)}</p>` : ""}`) };
    }
    const k = res.check;
    const kc = (k.signals || []).map((s) => caseById.get(s.case_id)).find((c) => c && c.tender.quote_verified === true);
    const t = { ref: k.ref, url: k.url, buyer: k.buyer, buyer_id: k.buyer_id, title: k.title, date: k.tender_date, in_viran_set: k.in_viran_set,
      quote: kc ? kc.tender.quote : null, quote_verified: kc ? true : null };
    const signals = k.covered ? k.signals : [];
    const tr = traceSections(t, signals, k.viran_first, k.lead_vs_viran_days);
    let body;
    if (signals.length) {
      // Findings-2 #3: the answer first (lead sentence, head-start track, the buyer's words), details after.
      const q = topQuote(signals, t);
      body = sec(1, "Head start", tr.lead + tr.track + quoteBlock(q));
      body += sec(2, "Tender", tenderSection(t));
      body += sec(3, "Timeline", tr.timeline);
      body += sec(4, "Why", whySection(signals, t, q ? q.text : ""));
      body += sec(5, "Same rule, live today", liveTodaySection(signals.map((s) => s.rule_id)));
    } else {
      body = sec(1, "Tender", tenderSection(t));
      body += sec(2, "Timeline", tr.timeline + `<p class="lead-sentence">No rule gave a signal before this tender.</p>
        ${k.reason_if_not ? `<p>${esc(k.reason_if_not)}</p>` : ""}<p>${coverageLine()}</p>`);
    }
    return { kind: "Tender check", title: `${esc(k.ref)} · ${esc(k.buyer)}`, body };
  }

  function panelCase(id) {
    const c = caseById.get(id);
    if (!c) return null;
    const t = { ref: c.tender.notice_ref, url: c.tender.url, buyer: c.tender.buyer, buyer_id: c.tender.buyer_id, title: c.tender.title, date: c.tender.date, in_viran_set: null,
      quote: c.tender.quote, quote_verified: c.tender.quote_verified };
    const sig = { rule_id: c.rule_id, date: c.signal.date, source_url: c.signal.source_url, title: c.signal.title,
      quote: c.signal.quote, quote_verified: c.signal.quote_verified, lead_days: c.lead_days };
    const vf = c.viran_earliest_date ? { date: c.viran_earliest_date, notice_ref: null, kind: null } : null;
    const tr = traceSections(t, [sig], vf, c.lead_vs_viran_days);
    const q = topQuote([sig], t);
    const body = sec(1, "Head start", tr.lead + tr.track + quoteBlock(q)) +
      sec(2, "Tender", tenderSection(t)) +
      sec(3, "Timeline", tr.timeline) +
      sec(4, "Why", whySection([sig], t, q ? q.text : "")) +
      sec(5, "Link", `<p>${tx(c.link_reason || "—")}</p>`) +
      sec(6, "Evidence", `<p>${evLink(c.evidence_path, esc(c.evidence_path), "mono")}</p>`);
    return { kind: "Case", title: `${esc(c.tender.notice_ref)} · ${esc(c.tender.buyer)}`, body };
  }

  function panelFlag(id) {
    const f = flagById.get(id);
    if (!f) return null;
    const r = ruleById.get(f.rule_id) || {};
    const b = r.backtest;
    const proven = !showWindowOnly(f);
    const fMarks = [
      { date: f.signal.date, kind: "signal", name: "Signal public", row: "bottom", align: "start", prio: 3 },
      { date: TODAY, kind: "today", name: "today", row: "bottom", align: "center", prio: 1 },
      ...(proven ? [{ date: f.expected_date, kind: "expected", name: "Expected tender", prefix: "≈ ", row: "top", align: "center", prio: 2 }] : []),
      { date: f.window_end, kind: "end", name: "Window ends", row: "bottom", align: "end", prio: 3 },
    ];
    const goal = proven ? f.expected_date : f.window_end;
    const fGaps = goal > TODAY ? [{ from: TODAY, to: goal, text: `${int(daysFrom(TODAY, goal))} d ${proven ? "head start" : "to window end"}` }] : [];
    const fTrack = headStart(fMarks, fGaps, { from: f.window_start, to: f.window_end },
      `Signal public ${fmtDate(f.signal.date)}; window ${fmtDate(f.window_start)} to ${fmtDate(f.window_end)}${proven ? `; expected ${fmtDate(f.expected_date)}` : ""}; today ${fmtDate(TODAY)}`);
    let body = sec(1, "Why flagged", `<p class="why-flagged">${strongNums(f.basis)}<span class="sep"> · </span>${strengthTag(r, tierOf(f))}</p>${fTrack}
      <p>Rule: ${tx(r.logic || f.rule_id)}</p>
      ${showWindowOnly(f) ? "" : `<p>Expected tender ≈ <span class="num-strong">${fmtDate(f.expected_date)}</span>${f.expected_basis ? `: ${tx(f.expected_basis)}` : ""}</p>`}
      <p>${showWindowOnly(f) ? "Expected window" : "Window"} ${mono(`${fmtDate(f.window_start)} – ${fmtDate(f.window_end)}`)}</p>
      <p class="small muted">${esc(r.name || "")}</p>`);
    const q = f.signal.quote && f.signal.quote_verified === true;
    let n = 2;
    if (q) body += sec(n++, "Quote", `<blockquote class="quote">${esc(f.signal.quote)}</blockquote>
      <p class="small">Quote checked against the source · <span class="mono">${fmtDate(f.signal.date)}</span> · ${ext(f.signal.source_url, "source")}</p>`);
    const past = (f.past_case_ids || []).map((cid) => caseById.get(cid)).filter(Boolean);
    body += sec(n++, "Track record", `<p>${b ? `${evLink(b.evidence_path, `${b.hits} / ${b.n} vs ${b.control_mean.toFixed(1)}`, "mono n")} by chance (<span class="mono">${b.lift.toFixed(2)}×</span>)` +
        (b.median_lead_days != null ? ` · median lead <span class="mono">${int(b.median_lead_days)} d</span>` : "") +
        (b.evidence_path ? ` · ${evLink(b.evidence_path, "Evidence")}` : "") : "Not backtested yet."}</p>
      ${pastList("Same buyer, same need, before:", past.filter((c) => sameBuyer(c, f)), "No earlier cycle for this buyer in our data.")}
      ${pastList("Past cases of this rule (other buyers):", past.filter((c) => !sameBuyer(c, f)), "")}`);
    const steps = [...(f.playbook || [])].sort((a, c) => (a.due < c.due ? -1 : 1));
    const nx = nextStep(f);
    const stepLi = (s) => {
      const st = !isAhead(s) ? "window passed" : s === nx ? "next" : "later";
      const act = s === nx && daysFrom(TODAY, s.due) <= state.actNowDays;
      return `<li><span class="${st === "next" ? "step-next" : st === "window passed" ? "muted" : ""}">${esc(s.step)}</span>
        <span class="nowrap">${act ? `<span class="num-strong act-now">${fmtDate(s.due)}</span> <span class="act-now">due in ${daysFrom(TODAY, s.due)} d</span>` : `<span class="${st === "next" ? "num-strong" : "mono"}">${fmtDate(s.due)}</span>`} · <span class="${st === "next" ? "heading" : "muted small"}">${st}</span></span>
        ${s.legal_basis ? `<span class="small muted basis">${esc(s.legal_basis)}</span>` : ""}</li>`;
    };
    // Finding 12: the next step first; passed steps collapsed under it.
    const ahead = steps.filter(isAhead), passed = steps.filter((s) => !isAhead(s));
    body += sec(n++, "Playbook", `${ahead.length ? `<ol class="playbook">${ahead.map(stepLi).join("")}</ol>` : `<p class="muted">No step ahead: the window for every step has passed.</p>`}
      ${passed.length ? `<details class="passed"><summary class="small">${passed.length} earlier ${passed.length === 1 ? "step" : "steps"}, window passed</summary><ol class="playbook">${passed.map(stepLi).join("")}</ol></details>` : ""}`);
    const fields = dealFields(f);
    body += sec(n++, "CRM", `<div data-crmcell="${esc(f.flag_id)}">${crmCell(f)}</div>
      <p class="label">${state.crm.mode === "hubspot" ? "Will create in HubSpot:" : "Will create in HubSpot (CSV import):"}</p>
      <dl class="kv">${fields.map(([k, v]) => `<dt class="mono">${k}</dt><dd>${/url$/.test(k) && v ? ext(v, esc(v)) : /date|_start|_end|signal_id|tunnus/.test(k) ? `<span class="mono">${esc(v)}</span>` : esc(v) || '<span class="muted">—</span>'}</dd>`).join("")}</dl>`);
    return { kind: "Flag", title: `${esc(f.buyer)} · ${esc(f.what)}`, body, stale: isStale(f.computed_at) ? `Computed ${fmtDate(f.computed_at)}: dates may have moved` : "" };
  }

  function renderPanel() {
    const p = $("panel");
    if (!state.panel) { p.hidden = true; return; }
    const { kind, id } = state.panel;
    const v = kind === "check" ? panelCheck(id) : kind === "case" ? panelCase(id) : panelFlag(id);
    const out = v || { kind: kind === "check" ? "Tender check" : kind === "case" ? "Case" : "Flag", title: esc(id),
      body: `<p>Nothing found for <span class="mono">${esc(id)}</span>.</p><p><button class="btn" type="button" data-close>Close</button></p>` };
    $("panel-kind").textContent = out.kind;
    $("panel-title").innerHTML = out.title;
    $("panel-body").innerHTML = out.body;
    $("panel-body").scrollTop = 0;
    p.hidden = false;
    fitTracks($("panel-body"));
    $("panel-stale").hidden = !out.stale;
    $("panel-stale").textContent = out.stale || "";
    p.hidden = false;
  }

  // ------------------------------------------------------------------ check(ref)
  function check(text) {
    let s = String(text || "").trim();
    if (!s) return { error: true };
    const url = s.match(/ted\.europa\.eu\/.*?(\d{1,8}-\d{4})/i);
    if (url) s = url[1];
    let m = s.match(/^(\d{1,8})-(\d{4})$/);
    if (m) {
      const ref = `${+m[1]}-${m[2]}`;
      return { ref, check: lookup(ref) || lookup(`ted:fi:${ref}`) || lookup(`ted:${ref}`) };
    }
    m = s.match(/^ted:([a-z]{2,3}):(\d{1,8})-(\d{4})$/i);
    if (m) {
      const ref = `${+m[2]}-${m[3]}`;
      if (m[1].toUpperCase() !== "FI") return { ref: s, notFinnish: true };
      return { ref, check: lookup(s) || lookup(ref) };
    }
    if (/^hilma:fi:\S+$/i.test(s)) {
      return { ref: s, check: lookup(s) };
    }
    return { error: true };
  }

  function runCheck(text) {
    const res = check(text);
    const err = $("check-error");
    const input = $("check-input");
    if (res.error) {
      err.hidden = false;
      input.setAttribute("aria-invalid", "true");
      // Findings-2 #12: an unreadable number closes the previous result, so the old panel never looks like its answer.
      if (state.panel) closePanel();
      return;
    }
    err.hidden = true;
    input.removeAttribute("aria-invalid");
    const h = withSeg(`#check/${encodeURIComponent(String(text).trim())}`);
    if (location.hash === h) { parseHash(); render(); } else go(h);
  }

  // ------------------------------------------------------------------ routing
  function parseHash() {
    const [h, query = ""] = decodeURIComponent(location.hash.replace(/^#/, "")).split("?");
    const segParam = new URLSearchParams(query).get("seg");
    if (segParam != null) state.seg = segParam === "all" || !segById.has(segParam) ? "" : segParam;
    const [head, ...rest] = h.split("/");
    const tail = rest.join("/");
    state.panel = null;
    if (head === "live") {
      state.tab = "live";
    } else if (head === "upcoming") {
      state.tab = "upcoming";
      if (rest[0] === "rule" && rest[1]) { state.ruleFilter = rest.slice(1).join("/"); state.tier = "all"; }
    } else if (head === "flag" && tail) {
      state.tab = "upcoming";
      state.panel = { kind: "flag", id: tail };
    } else if (head === "case" && tail) {
      state.tab = "proof";
      const c = caseById.get(tail);
      if (c) state.rule = c.rule_id;
      state.panel = { kind: "case", id: tail };
    } else if (head === "check" && tail) {
      state.panel = { kind: "check", id: tail };
      const inp = $("check-input");
      if (document.activeElement !== inp) inp.value = tail;
    } else {
      state.tab = "proof";
      if (rest[0] === "rule" && rest[1] && ruleById.has(rest.slice(1).join("/"))) {
        state.rule = rest.slice(1).join("/");
        state.scrollRule = true; // findings-2 #9: an opened #proof/rule/<id> brings its row into view
      }
    }
  }
  function baseHash() {
    if (state.tab === "live") return "#live";
    return state.tab === "upcoming" ? (state.ruleFilter ? `#upcoming/rule/${encodeURIComponent(state.ruleFilter)}` : "#upcoming")
      : `#proof/rule/${encodeURIComponent(state.rule || "")}`;
  }
  function closePanel() {
    if (state.panel) go(baseHash());
  }

  function render() {
    for (const t of ["proof", "upcoming", "live"]) {
      $(`view-${t}`).hidden = state.tab !== t;
      $(`tab-${t}`).toggleAttribute("aria-current", false);
    }
    $(`tab-${state.tab}`).setAttribute("aria-current", "page");
    renderSegment();
    if (state.tab === "proof") {
      renderFunnel(); renderRules(); renderCases();
      if (state.scrollRule) {
        state.scrollRule = false;
        const tr = $("rules").querySelector("tr.selected");
        const box = $("rules-scroll");
        if (tr && !matchMedia("(max-width: 640px)").matches) {
          const head = $("rules").tHead ? $("rules").tHead.offsetHeight : 0;
          const top = tr.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop;
          if (top < box.scrollTop + head || top + tr.offsetHeight > box.scrollTop + box.clientHeight) box.scrollTop = Math.max(0, top - head - 8);
        }
      }
    }
    else if (state.tab === "live") renderLive();
    else renderUpcoming();
    renderPanel();
  }

  // ------------------------------------------------------------------ events
  window.addEventListener("hashchange", () => { parseHash(); render(); });

  $("check-form").addEventListener("submit", (e) => { e.preventDefault(); runCheck($("check-input").value); });
  $("random").addEventListener("click", () => {
    // Uniform over every entry in Viran's set, covered or not (brief 6.0; acceptance "Random is unbiased").
    const pool = CHECKS.filter((k) => k.in_viran_set === true);
    if (!pool.length) return;
    const k = pool[Math.floor(Math.random() * pool.length)];
    $("check-input").value = k.ref;
    runCheck(k.ref);
  });

  $("rules").addEventListener("click", (e) => {
    if (e.target.closest("a")) return;
    const tr = e.target.closest("tr[data-rule]");
    if (!tr) return;
    go(`#proof/rule/${encodeURIComponent(tr.dataset.rule)}`);
    if (matchMedia("(max-width: 640px)").matches) setTimeout(() => $("cases-region").scrollIntoView({ block: "start" }), 0);
  });
  $("rules-scroll").addEventListener("keydown", (e) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const i = SORTED_RULES.findIndex((r) => r.rule_id === state.rule);
    const j = Math.max(0, Math.min(SORTED_RULES.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)));
    go(`#proof/rule/${encodeURIComponent(SORTED_RULES[j].rule_id)}`);
    setTimeout(() => { const tr = $("rules").querySelector("tr.selected"); if (tr) tr.scrollIntoView({ block: "nearest" }); }, 0);
  });
  $("cases").addEventListener("click", (e) => {
    const th = e.target.closest("th[data-sort]");
    if (th) {
      const k = th.dataset.sort;
      state.caseSort = state.caseSort.key === k ? { key: k, dir: -state.caseSort.dir } : { key: k, dir: k === "lead" ? -1 : 1 };
      renderCases();
      return;
    }
    if (e.target.closest("a")) return;
    const tr = e.target.closest("tr[data-case]");
    if (tr) go(`#case/${encodeURIComponent(tr.dataset.case)}`);
  });

  $("search").addEventListener("input", (e) => { state.search = e.target.value; state.flagLimit = 50; renderUpcoming(); });
  $("segment").addEventListener("change", (e) => {
    state.seg = e.target.value;
    const [path] = location.hash.split("?");
    location.hash = state.seg ? `${path || "#proof"}?seg=${encodeURIComponent(state.seg)}` : (path || "#proof");
  });
  $("rule-filter").addEventListener("change", (e) => { state.ruleFilter = e.target.value; go(baseHash()); });
  $("view-upcoming").addEventListener("click", (e) => {
    if (e.target.closest("#flags-more")) { state.flagLimit += 50; renderUpcoming(); return; }
    const chip = e.target.closest("[data-window]");
    if (chip) { state.window = +chip.dataset.window; state.flagLimit = 50; renderUpcoming(); return; }
    const tierBtn = e.target.closest("[data-tier]");
    if (tierBtn) { state.tier = tierBtn.dataset.tier; state.flagLimit = 50; renderUpcoming(); return; }
    const th = e.target.closest("th[data-fsort]");
    if (th) {
      const k = th.dataset.fsort;
      state.flagSort = state.flagSort.key === k ? { key: k, dir: -state.flagSort.dir } : { key: k, dir: 1 };
      renderUpcoming();
      return;
    }
    const crm = e.target.closest("[data-crm]");
    if (crm) { crmAction(crm.dataset.crm); return; }
    if (e.target.closest("a, .cell-crm")) return;
    const tr = e.target.closest("tr[data-flag]");
    if (tr) go(`#flag/${encodeURIComponent(tr.dataset.flag)}`);
  });
  $("panel").addEventListener("click", (e) => {
    const crm = e.target.closest("[data-crm]");
    if (crm) { crmAction(crm.dataset.crm); return; }
    if (e.target.closest("[data-close]")) closePanel();
  });
  $("panel-close").addEventListener("click", closePanel);
  $("panel-back").addEventListener("click", closePanel);
  // A click outside the panel closes it, unless it opens another item or uses the band controls.
  document.addEventListener("click", (e) => {
    if (!state.panel) return;
    if (e.target.closest("#panel, #band, .topbar, tr[data-case], tr[data-flag], tr[data-rule], a, button, input, select, th")) return;
    closePanel();
  });
  document.addEventListener("keydown", (e) => {
    const typing = /^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement && document.activeElement.tagName);
    if (e.key === "/" && !typing) { e.preventDefault(); $("check-input").focus(); $("check-input").select(); }
    else if (e.key === "Escape" && state.panel) { closePanel(); }
  });

  // ------------------------------------------------------------------ start
  renderStamp();
  if (!location.hash) history.replaceState(null, "", "#proof");
  parseHash();
  render();
  crmHealth();
})();
