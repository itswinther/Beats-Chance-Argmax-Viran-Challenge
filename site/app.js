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
  // "Reach the buyer" (owner Sun 00:50): a link to the contact point the buyer itself published in a public notice.
  // Nothing is stored or shown from it (no names, no addresses): the supplier reads it at the source. Open channels only.
  function reachBuyer(f) {
    const isNotice = (u) => /ted\.europa\.eu\/|hankintailmoitukset\.fi\//.test(u || "");
    const ed = edgeOf(f);
    const u = isNotice(f.signal.source_url) ? f.signal.source_url : (ed && isNotice(ed.url) ? ed.url : "");
    const where = u ? ext(u, "contact point in the public notice ↗") : ext("https://www.hankintailmoitukset.fi/", "the buyer's notices on Hilma ↗");
    return `${where} <span class="small muted">· open channels only: market consultation and RFI (hankintalaki § 65); no private spec previews (§ 81)</span>`;
  }
  // "Your edge" (owner Sat 23:45): Flag.edge, the buyer's last competition for the same need. Null = show nothing.
  const edgeOf = (f) => (f && f.edge && (f.edge.sentence || f.edge.source === "inhouse") ? f.edge : null);
  const edgeTag = (f) => { const e = edgeOf(f); return !e ? "" : e.source === "inhouse" ? "never tendered" : e.single_bid ? "1 bid last time" : ""; };
  const uncontested = (f) => !!edgeTag(f);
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
      .filter((f) => !state.uncontested || uncontested(f))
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
    // Review round 3 #2: the replay record first, then the live record in plain words, then the latest scan.
    const arrived = hits.filter((h) => h.lead_days != null);
    el.innerHTML = `<h2 class="live-head">Running on Maritime: scans new Finnish TED notices every morning with the
        ${evLink(ev, int(nRules), "n")} rules that beat chance</h2>
      ${replaySection(W.replay)}
      <h3 class="psec-title">Live since ${esc(when(W.record_since) || "the first scan")}</h3>
      <p class="small muted meta-line">${[
        W.agent ? `Agent ${mono(W.agent)}` : "",
        scan.time ? `last scan <span class="mono">${esc(when(scan.time))}</span>` : "",
        scan.notices != null ? `<span class="mono">${int(scan.notices)}</span> notices scanned` : "",
        W.record_since ? `record since <span class="mono">${esc(when(W.record_since))}</span>` : "",
        W.pulled_at ? `snapshot <span class="mono">${esc(when(W.pulled_at))}</span>` : "",
      ].filter(Boolean).map((t) => `<span class="nowrap">${t}</span>`).join('<span aria-hidden="true">·</span>')}</p>
      <p class="live-board meta-line"><span class="nowrap">${o.call_arrived ? `${n(o.call_arrived)} ${o.call_arrived === 1 ? "prediction" : "predictions"} already arrived${arrived.length ? ` (${arrived.map((h) => `${int(h.lead_days)} d`).join(", ")})` : ""}` : "No prediction has arrived yet"}</span>
        <span class="nowrap">· ${n(o.open)} still open</span>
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
        </tbody></table>` : `<p class="muted">No flags in the latest scan.</p>`}`;
  }

  // Replay track record (MAIN, Sat 16:28): summary.watcher.replay = the agent's "replay json" (or its
  // "summary" part): per rule flags / hits / missed / open, matured share vs the backtest, overlap label.
  // Matured replay flags across rules (round 3 #2/#4): hits / matured, chance = matured-weighted backtest chance share.
  function replayMatured(raw) {
    if (!raw) return null;
    const R = raw.summary || raw;
    const rs = (Array.isArray(R.rules) ? R.rules : Object.entries(R.rules || {}).map(([rule_id, r]) => ({ rule_id, ...r }))).filter((r) => r.matured > 0);
    const n = rs.reduce((t, r) => t + r.matured, 0);
    if (!n) return null;
    const P = R.period || raw.period || R;
    return { n, hits: rs.reduce((t, r) => t + (r.matured_hits || 0), 0), chance: rs.reduce((t, r) => t + r.matured * (r.backtest_chance_share || 0), 0) / n,
      names: rs.map((r) => nm(ruleById.get(r.rule_id)) || r.name || r.rule_id), from: P.from || R.from, ev: raw.evidence_path || R.evidence_path };
  }
  function replaySection(raw) {
    if (!raw) return "";
    const R = raw.summary || raw;
    const ev = raw.evidence_path || R.evidence_path || "evidence/watcher-replay-2026-11-28.json";
    const n = (v, cls = "n") => evLink(ev, int(v || 0), cls);
    // half-even rounding, as the Python evidence files round (25/80 -> 31.2 %, not 31.3 %)
    const r1 = (v) => { const s = v * 10, f = Math.floor(s); const k = Math.abs(s - f - 0.5) < 1e-9 ? (f % 2 === 0 ? f : f + 1) : Math.round(s); return (k / 10).toFixed(1); };
    const pct = (x) => (x == null ? "\u2014" : `${r1(x * 100)}\u00a0%`);
    // Findings-2 #5: dates live under period (or summary.period); rules is a list with rule_id (or a map).
    const P = R.period || raw.period || R;
    const from = P.from || R.from, to = P.to || R.to;
    const rules = (Array.isArray(R.rules) ? R.rules.map((r) => [r.rule_id, r]) : Object.entries(R.rules || {}))
      .sort((a, b) => (b[1].flags || 0) - (a[1].flags || 0));
    const best = (R.best_hits || raw.best_hits || []).slice(0, 3);
    const notice = (u) => String(u || "").split("/").pop();
    const mat = replayMatured(raw);
    return `<h3 class="psec-title">Track record: replay of every morning since ${fmtDate(from)}</h3>
      ${mat ? `<p class="live-board">${n(mat.hits, "num-strong n")} of ${n(mat.n, "num-strong n")} matured flags were followed by a tender (${pct(mat.hits / mat.n)}), vs ${pct(mat.chance)} by chance${mat.names.length === 1 ? ` <span class="muted">(${esc(mat.names[0])}; the other rules' windows are still open)</span>` : ""}</p>` : ""}
      <p>A replay runs the agent once for each publication day from <span class="mono">${fmtDate(from)}</span> to
        <span class="mono">${fmtDate(to)}</span>; each day it saw only the notices public that day, then calls that came later
        grade its flags. ${n(R.publication_days)} publication days, ${n(R.notices)} notices, ${n(R.flags)} flags.</p>
      ${rules.length ? `<table class="tbl live-tbl replay-tbl"><thead><tr><th class="w-rrule">Rule</th><th class="fit">Flags</th><th class="fit">Followed by a tender</th>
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
    const notes = [];
    if (flagRules.length === 1) notes.push(`All flags from: ${esc(ruleName(flagRules[0]))}`);
    if (state.actNowDays < 14) notes.push(state.actNowDays < 0 ? "no due-soon highlight (more than a quarter of rows due today)"
      : `highlight: due within ${state.actNowDays} ${state.actNowDays === 1 ? "day" : "days"}`);
    const computed = S.flags_computed_at || (FLAGS[0] && FLAGS[0].computed_at);
    if (computed && isStale(computed)) notes.push(`<span class="stale">Flags computed ${fmtDate(computed)}</span>`);
    $("filter-note").innerHTML = notes.join(" · ");
    $("flag-count").textContent = `${all.length} ${all.length === 1 ? "flag" : "flags"}`;
    for (const ch of document.querySelectorAll("#filters [data-window]")) {
      const w = +ch.dataset.window;
      ch.setAttribute("aria-pressed", String(w === state.window));
      ch.innerHTML = `${WINDOW_NAME[w]} <span class="mono">${int(visibleFlags(w).length)}</span>`;
    }
    for (const ch of document.querySelectorAll("#filters [data-tier]")) ch.setAttribute("aria-pressed", String(ch.dataset.tier === state.tier));
    const unc = $("uncontested");
    unc.hidden = !FLAGS.some(uncontested);
    unc.setAttribute("aria-pressed", String(!!state.uncontested));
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
    // Owner decision Sat 21:45: four one-line columns. Rule, strength, signal, window, expected basis, Y-tunnus,
    // passed steps and the CRM button live in the flag panel (row click).
    const rows = shown.map((f) => {
      const s = nextStep(f);
      const act = s && daysFrom(TODAY, s.due) <= state.actNowDays;
      // Finding 7: watch-list and candidate rules give no point date, so When shows their window end.
      const when = showWindowOnly(f)
        ? `<span class="mono" title="${esc(`window ${fmtDate(f.window_start)} – ${fmtDate(f.window_end)}`)}">by ${fmtDate(f.window_end)}</span>`
        : `<span class="num-strong">≈ ${fmtDate(f.expected_date)}</span>`;
      const due = s ? (act ? `<span class="act-now nowrap"><span class="mono">${fmtDate(s.due)}</span> · in ${daysFrom(TODAY, s.due)} d</span>`
        : `<span class="mono nowrap">${fmtDate(s.due)}</span>`) : "";
      return `<tr data-flag="${esc(f.flag_id)}">
        <td class="fit">${when}</td>
        <td class="flex w-buyer"><div class="ell" title="${esc(f.buyer)}">${esc(f.buyer)}</div></td>
        <td class="flex w-what"><div class="ell" title="${esc(f.what)}">${edgeTag(f) ? `<span class="pill edge-pill">${edgeTag(f)}</span> ` : ""}${esc(f.what)}</div></td>
        <td class="flex w-next${act ? " act-now-cell" : ""}">${s ? `<div class="next-line"><span class="ell" title="${esc(s.step)}">${esc(s.step)}</span>${due}</div>` : '<span class="muted">No step ahead</span>'}</td>
      </tr>`;
    }).join("");
    t.innerHTML = `<colgroup><col><col class="w-buyer"><col class="w-what"><col class="w-next"></colgroup>
      <thead><tr>
        <th class="sortable fit" data-fsort="expected">When${arrow("expected")}</th>
        <th class="sortable w-buyer" data-fsort="buyer">Buyer${arrow("buyer")}</th>
        <th class="w-what">What</th>
        <th class="sortable w-next" data-fsort="next">Next step${arrow("next")}</th>
      </tr></thead><tbody>${rows}</tbody>`;
    const more = $("flags-more");
    const left = all.length - shown.length;
    more.hidden = left <= 0;
    more.textContent = left > 0 ? `Show ${Math.min(50, left)} more (${int(left)} not shown)` : "";
  }

  // ------------------------------------------------------------------ Proof, calm layout (owner decision Sat ~22:12)
  // Spec: docs/parallax/mockups/BUILD.md. Layer 1: headline, one dated case, the contrast, the tender check, the
  // proven rules. Layer 2 (side panel): a rule, the rules map, the method, not-proven rules, signal ideas.
  // Layer 3: a case (panelCase). Every number below is read from the page data.
  const XR = D.rule_extras || {};
  const IDEAS = D.signal_ideas || [];
  const HERO = (D.hero || []).map((h) => ({ ...h, c: CASES.find((c) => c.tender && c.tender.notice_ref === h.ref) })).filter((h) => h.c);
  const PROVEN = RULES.filter((r) => r.beats_chance === true).sort((a, b) => b.backtest.lift - a.backtest.lift);
  const PROVEN_IDS = new Set(PROVEN.map((r) => r.rule_id));
  const pct0 = (x) => `${Math.round(x * 100)} %`;
  // Lifts: one decimal for proven rules; two below 1.5 so 1.06× never reads as "1.1×".
  const x1 = (v) => `${Number(v).toFixed(v < 1.5 ? 2 : 1)}×`;
  const nm = (r) => String((r && r.name) || "").replace(/\s*->\s*/g, " → ");
  const commaInt = (n) => String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const about = (v) => (v >= 10 ? `about ${commaInt(v)}` : `about ${Number(v).toFixed(1)}`);
  // Found-by tag (BUILD.md item 5).
  function foundTag(r) {
    if (r.rule_id === "inhouse-law-transition") return { cls: "", text: "hand-built" };
    if (/^mined/i.test(r.found_by || "")) return { cls: "miner", text: "reason miner" };
    if (/rule search/i.test(r.found_by || "") || /^search-/.test(r.rule_id)) return { cls: "rsearch", text: "rule search" };
    return { cls: "", text: "hand-built" };
  }
  const tagHtml = (r) => { const t = foundTag(r); return `<span class="by ${t.cls}">${esc(t.text)}</span>`; };
  const pill = (t) => (t ? `<span class="pill">${esc(t)}</span>` : "");
  // Median lead; the in-house rule has none (dated from the register's publication): "≥ shortest case lead".
  function leadText(r) {
    const b = r.backtest || {};
    if (b.median_lead_days != null) return { text: `${int(b.median_lead_days)} d`, title: "median lead before the call" };
    // Median of the dated cases' leads, as a lower bound (each case is dated from the register's publication).
    const ls = (casesByRule.get(r.rule_id) || []).map((c) => c.lead_days).sort((x, y) => x - y);
    const med = ls.length ? (ls.length % 2 ? ls[(ls.length - 1) / 2] : (ls[ls.length / 2 - 1] + ls[ls.length / 2]) / 2) : null;
    return med != null ? { text: `≥${int(med)} d`, title: `median of ${ls.length} dated cases, dated from the register's publication: the real lead is at least this` } : { text: "—", title: "" };
  }
  const drawsText = (r) => { const e = XR[r.rule_id] || {}; return e.draws_n ? `${commaInt(e.draws_ge)} of ${commaInt(e.draws_n)}` : ""; };
  const isInhouse = (r) => /^inhouse/.test(r.rule_id);
  function controlLine(r) {
    const b = r.backtest;
    if (!b) return "Not backtested yet.";
    if (isInhouse(r) || !(DRAWS[r.rule_id] || []).length) return tx(b.base_rate || `Control mean ${b.control_mean}`);
    const e = XR[r.rule_id] || {};
    return `Control: the same ${commaInt(b.n)} signals with the signal date swapped for a random date${e.draws_n ? `, ${commaInt(e.draws_n)} times` : ""}. ` +
      `Random dates found ${about(b.control_mean)} on average and at most ${commaInt(b.control_max)}; the rule found ${commaInt(b.hits)}.`;
  }
  // A chance strip on a "× chance" scale: grey ticks = random-date draws, one mark = the rule's real hits.
  function liftStrip(r, max, { w = 520, h = 40, labels = true } = {}) {
    const b = r.backtest;
    const draws = (DRAWS[r.rule_id] || []).map((d) => d / b.control_mean);
    const X = (v) => (8 + (Math.min(v, max) / max) * (w - 16)).toFixed(1);
    const beats = r.beats_chance === true;
    const ticks = draws.length ? draws.map((v) => `<line class="ls-tick" x1="${X(v)}" x2="${X(v)}" y1="${h / 2 - 7}" y2="${h / 2 + 7}"/>`).join("")
      : `<rect class="ls-band" x="${X(1)}" y="${h / 2 - 5}" width="${Math.max(2, X(b.control_max / b.control_mean) - X(1))}" height="10"/>`;
    const axis = labels ? Array.from({ length: Math.floor(max) + 1 }, (_, i) => `<text class="ls-ax" x="${X(i)}" y="${h + 10}" text-anchor="middle">${i}×</text>`).join("") : "";
    const desc = `${b.hits} hits vs ${b.control_mean} by chance: ${b.lift.toFixed(2)}× chance`;
    return `<svg class="lstrip" viewBox="0 0 ${w} ${h + (labels ? 14 : 0)}" preserveAspectRatio="none" role="img" aria-label="${esc(desc)}"><title>${esc(desc)}</title>
      <line class="ls-base" x1="8" x2="${w - 8}" y1="${h / 2}" y2="${h / 2}"/>${ticks}
      <rect class="ls-hit ${beats ? "beats" : ""}" x="${(X(b.lift) - 2).toFixed(1)}" y="${h / 2 - 15}" width="4" height="30"/>${axis}</svg>`;
  }

  function renderProof() {
    // Sub-line: kinds of signal among the proven rules, and how early each kind comes.
    const KIND = (r) => (/rerun|cancel/.test(r.rule_id + r.trigger_type) ? "failed or cancelled procedures"
      : /pin/.test(r.rule_id + r.trigger_type) || r.trigger_type === "other" ? "prior information notices"
      : isInhouse(r) ? "the in-house register" : r.trigger_type);
    const kinds = new Map();
    for (const r of PROVEN) {
      const k = KIND(r), m = r.backtest.median_lead_days;
      const early = m != null && m < 60 ? "weeks" : "months";
      if (!kinds.has(k) || early === "weeks") kinds.set(k, early);
    }
    const join = (xs) => (xs.length > 1 ? `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}` : xs[0] || "");
    const wk = [...kinds].filter(([, e]) => e === "weeks").map(([k]) => k), mo = [...kinds].filter(([, e]) => e === "months").map(([k]) => k);
    $("p-sub").innerHTML = PROVEN.length ? [
      `${evLink((S.evidence || {}).n_beats, int(PROVEN.length), "n")} rules from ${kinds.size} kinds of signal beat chance (random dates${PROVEN.some(isInhouse) ? "; in-house rule: the same buyers' past seasons" : ""})`,
      wk.length ? `weeks ahead: ${esc(join(wk))}` : "", mo.length ? `months ahead: ${esc(join(mo))}` : "",
    ].filter(Boolean).join('<span class="sep"> · </span>') : "";
    renderHero();
    renderContrast();
    $("p-rules-note").textContent = "sorted by × random dates · click a rule for its evidence and dated cases";
    $("proof-rules").innerHTML = `<div class="prow phead" aria-hidden="true"><span>Rule</span><span>Followed by a tender</span><span>× random dates</span><span>Median lead</span><span>Cases</span><span>Demand · found by</span><span></span></div>` +
      PROVEN.map((r) => {
        const b = r.backtest, ld = leadText(r), n = (casesByRule.get(r.rule_id) || []).length;
        return `<a class="prow${state.panel && state.panel.kind === "rule" && state.panel.id === r.rule_id ? " sel" : ""}" role="listitem" data-rule="${esc(r.rule_id)}" href="#proof/rule/${encodeURIComponent(r.rule_id)}">
          <span class="pr-name" title="${esc(r.name)}">${esc(nm(r))}</span>
          <span class="pr-rate" title="${esc(`${b.hits} of ${b.n} signals were followed by a tender`)}">${pct0(b.hits / b.n)}</span>
          <span class="pr-lift" title="${esc(isInhouse(r) ? "times the same buyers' past seasons" : "times random dates")}">${x1(b.lift)}</span>
          <span class="pr-lead" title="${esc(ld.title)}">${ld.text}</span>
          <span class="pr-cases">${n} dated</span>
          <span class="pr-tags">${pill(demandOf(r.rule_id))}${tagHtml(r)}</span>
          <span class="chev">›</span></a>`;
      }).join("");
    renderEntries();
  }

  function renderHero() {
    const el = $("hero-case");
    if (!HERO.length) { el.innerHTML = ""; el.hidden = true; return; }
    el.hidden = false;
    const i = ((state.heroIdx || 0) % HERO.length + HERO.length) % HERO.length;
    const { c, gloss } = HERO[i];
    const r = ruleById.get(c.rule_id) || {};
    const host = (u) => (/hankintailmoitukset/.test(u || "") ? "Hilma" : /ted\.europa/.test(u || "") ? "TED" : /tutkihallintoa/.test(u || "") ? "State Treasury register" : "source");
    const vs = c.lead_vs_viran_days != null && c.lead_vs_viran_days > 0;
    const q = c.tender.quote && c.tender.quote_verified === true ? c.tender.quote : c.signal.quote && c.signal.quote_verified === true ? c.signal.quote : "";
    // Owner feedback Sat ~22:30: one short line per box (buyer · short what), everything else behind a disclosure.
    // Short what = the data's own title, trimmed: the part after "Kind:", without ownership / value / filing details;
    // for a TED title "Country – Category – Title" the last part.
    const shortSignal = (t) => {
      const body = String(t || "").replace(/^[^:']{0,40}:\s*/, "");
      const parts = body.split(/,\s*/).filter((x) => !/ownership|EUR|filed|contracts|public by|target/i.test(x));
      return (parts.length > 1 && !/\s/.test(parts[0]) ? parts.slice(1) : parts).slice(0, 2).join(", ").replace(/\s*\(.*$/, "");
    };
    // ... and without the buyer's own name in front ("Taivassalon kunnan ICT-…" -> "ICT-…").
    const first = String(c.tender.buyer || "").split(/\s+/)[0];
    const shortTender = (t) => { const x = String(t || "").split(/\s+[–—-]\s+/).pop(); const w = x.split(/\s+/); return first && w[0] === first && w.length > 2 ? w.slice(2).join(" ") : x; };
    const who = esc(c.tender.buyer);
    el.innerHTML = `<div class="hc-top"><span class="eyebrow">Dated case ${i + 1} of ${HERO.length}</span>
        ${HERO.length > 1 ? `<span class="hc-nav"><button type="button" class="hc-btn" data-hero="-1" aria-label="Previous case">‹</button><button type="button" class="hc-btn" data-hero="1">next case ›</button></span>` : ""}</div>
      <p class="hc-big">${int(c.lead_days)} days ahead</p>
      <div class="hc-line">
        <a class="hc-box" href="${esc(c.signal.source_url)}" target="_blank" rel="noopener">
          <span class="hc-date">${fmtDate(c.signal.date)} · ${esc(SOURCE_LABEL[c.signal.source_type] || "Public source")}</span>
          <span class="hc-title ell" title="${esc(dmy(c.signal.title))}">${who} · ${tx(shortSignal(c.signal.title))}</span></a>
        <span class="hc-gap"><span>${int(c.lead_days)} d</span></span>
        <a class="hc-box hc-call" href="${esc(c.tender.url)}" target="_blank" rel="noopener">
          <span class="hc-date">${fmtDate(c.tender.date)} · call for tenders</span>
          <span class="hc-title ell" title="${esc(c.tender.title)}">${who} · ${esc(shortTender(c.tender.title))}</span></a>
      </div>
      <p class="hc-quiet">${r.beats_chance ? `rule beats chance ${x1(r.backtest.lift)}` : esc(ruleStrength(r).text)}${vs ? ` · ${int(c.lead_vs_viran_days)} days before the first notice in Viran's data` : ""}</p>
      <details class="hc-more"${state.heroOpen ? " open" : ""}><summary>Show the buyer's words and sources</summary>
        ${q ? `<blockquote class="hc-quote">“${esc(q)}”</blockquote>${gloss ? `<p class="hc-gloss">Our translation: ${esc(gloss)}</p>` : ""}` : ""}
        <dl class="kv hc-kv">
          <dt>Signal</dt><dd>${tx(c.signal.title)} · ${ext(c.signal.source_url, `${esc(host(c.signal.source_url))} ↗`)}</dd>
          <dt>Tender</dt><dd>${esc(c.tender.title)} · ${ext(c.tender.url, `${esc(c.tender.notice_ref)} ↗`)}</dd>
          <dt>Rule</dt><dd><a href="#proof/rule/${encodeURIComponent(c.rule_id)}">${esc(nm(r) || c.rule_id)}</a> · found by: ${esc(foundTag(r).text)}</dd>
        </dl>
        <p class="hc-foot"><a href="#case/${encodeURIComponent(c.case_id)}">open the case ›</a></p>
      </details>`;
    el.querySelector("details").addEventListener("toggle", (e) => { state.heroOpen = e.target.open; });
  }

  function renderContrast() {
    const el = $("hero-contrast");
    // BUILD.md: the obvious signal (contract end, EUR 1M+) against the cancellation rule, on one scale.
    const pair = ["retender-1m", "miner-rerun"].map((id) => ruleById.get(id)).filter((r) => r && r.backtest);
    if (pair.length < 2) { el.hidden = true; return; }
    el.hidden = false;
    const max = Math.max(3, Math.ceil(Math.max(...pair.map((r) => r.backtest.lift)) + 0.5));
    el.innerHTML = `<p class="eyebrow">Tested against chance</p>` + pair.map((r, k) => {
      const b = r.backtest, dr = drawsText(r), beats = r.beats_chance === true;
      const what = beats ? `beats chance · median ${int(b.median_lead_days)} d ahead` : "says a re-tender will come, not when";
      // Compact (owner feedback Sat ~22:30): verdict under the lift on the right, one shared axis under the last strip.
      return `<a class="ct" href="#proof/rule/${encodeURIComponent(r.rule_id)}">
        <span class="ct-main"><span class="ct-name">${esc(nm(r))}</span>
          <span class="ct-sub">${commaInt(b.hits)} of ${commaInt(b.n)} vs ${about(b.control_mean)} by chance${dr ? ` · ${dr} draws as good` : ""}</span>
          ${liftStrip(r, max, { w: 420, h: 26, labels: k === pair.length - 1 })}</span>
        <span class="ct-side"><span class="ct-lift ${beats ? "beats" : ""}">${x1(b.lift)}</span><span class="ct-what ${beats ? "beats" : ""}">${esc(what)}</span></span></a>`;
    }).join("") + `<p class="ct-key"><span class="k-grey"></span>grey: random dates <span class="k-green"></span>green: the rule's real hits</p>` +
      // Round 3 #4: the replay record on the first screen, linked to the Live tab.
      ((mat) => (mat ? `<a class="ct-replay" href="#live">Replayed every morning since ${fmtDate(mat.from)} (inside the backtest period): ${int(mat.hits)} of ${int(mat.n)} matured flags were followed by a tender vs ${(100 * mat.chance).toFixed(1)}\u00a0% by chance ›</a>` : ""))(replayMatured((S.watcher || {}).replay));
  }

  function renderEntries() {
    const tested = RULES.filter((r) => r.backtest), failed = tested.filter((r) => r.beats_chance !== true), untested = RULES.filter((r) => !r.backtest);
    const F = new Map(((S.funnel || {}).steps || []).map((s) => [s.id, s]));
    const fn = (id) => (F.get(id) || {}).n;
    const proposed = (fn("search") || 0) + (fn("miner_rules") || 0);
    const r1m = ruleById.get("retender-1m");
    const ideasOk = IDEAS.filter((i) => /^beats chance/i.test(i.verdict)).length;
    const ict = SEGS.find((g) => g.id === "ict");
    const pt = ict && ict.planned_tender;
    const pc = CASES.filter((c) => PROVEN_IDS.has(c.rule_id));
    const before = pc.filter((c) => (c.lead_vs_viran_days || 0) > 0).length;
    const cov = S.coverage || { k: S.k_covered, n: S.n_viran_fi };
    const e = (href, label, extra = "") => `<a class="entry" href="${href}"><b>${label}</b><span>${extra} ›</span></a>`;
    $("entries").innerHTML = [
      e("#proof/map", `Map of all ${RULES.length} rules: how often and how early`, "× chance against median lead"),
      fn("mined") ? e("#proof/method", "How the rules were found",
        `${int(fn("mined"))} tenders read → ${int(fn("stated_reason") || 0)} state their reason → ${int(proposed)} rules proposed · ${int(tested.length)} tested → ${int(PROVEN.length)} beat chance, ${int(PROVEN.filter((r) => /^(miner|search)-/.test(r.rule_id)).length)} of them found by the machine`) : "",
      e("#proof/notproven", `Not proven: ${failed.length} tested, not proven · ${untested.length} untested`, r1m && r1m.backtest ? `incl. contract end date ${r1m.backtest.lift.toFixed(2)}×` : ""),
      IDEAS.length ? e("#proof/ideas", `Test a signal idea: ${IDEAS.length} tried tonight, ${ideasOk} beats chance`, "question → rule → held-out verdict") : "",
      pt ? e("#upcoming?seg=ict", `For suppliers: ${int(pt.rows)} ICT contracts on the register plan a tender`, `${esc(eurText(pt.value_eur).replace("million", "M").replace(" M", "M"))} (buyer-filed values) · Upcoming, ICT lens`) : "",
    ].join("") + `<p class="cov">Covers ${evLink(cov.evidence_path || (S.evidence || {}).k_covered, `${int(cov.k)} of ${int(cov.n)}`, "n")} Finnish tenders in Viran's set (${(100 * cov.k / cov.n).toFixed(1)} %)
      · ${int(before)} of ${int(pc.length)} dated cases were public before any notice of that procedure in Viran's data</p>`;
  }

  // ---- layer 2: a rule
  function panelRule(id) {
    const r = ruleById.get(id);
    if (!r) return null;
    const b = r.backtest, e = XR[id] || {};
    const ld = leadText(r);
    const k = PROVEN.findIndex((x) => x.rule_id === id);
    const crumb = k >= 0 ? `Rules that beat chance › rule ${k + 1} of ${PROVEN.length}` : b ? "Not proven › tested" : "Not proven › untested";
    const st = ruleStrength(r);
    const big = b ? `<div class="big"><b class="${r.beats_chance ? "" : "weak"}">${x1(b.lift)}</b><small>${e.draws_n ? `${commaInt(e.draws_ge)} of ${commaInt(e.draws_n)} random draws did as well` : esc(st.text)}</small></div>` : `<div class="big"><b class="weak">—</b><small>untested</small></div>`;
    let h = `<p class="crumb">${crumb}</p>
      <div class="ptitle"><div><h2>${esc(nm(r))}</h2><div class="pills">${pill(demandOf(id))}${pill(st.text)}<span class="pill">${esc(foundTag(r).text)}</span></div></div>${big}</div>
      <div class="ifthen">${tx(r.logic).replace(/\b(IF|THEN|WITHIN)\b/g, "<b>$1</b>")}</div>`;
    if (b) {
      const max = Math.max(3, Math.ceil(b.lift + 0.5), Math.ceil(b.control_max / b.control_mean + 0.5));
      h += `<div class="pstrip">${liftStrip(r, max, { w: 680, h: 40 })}</div>
        <p class="control">${controlLine(r)}</p>
        <div class="stats">
          <div><b>${commaInt(b.hits)} / ${commaInt(b.n)}</b><span>followed by a tender (${pct0(b.hits / b.n)})</span></div>
          <div><b>${b.control_mean.toFixed(1)}</b><span>expected by chance</span></div>
          <div><b>${e.draws_n ? `${commaInt(e.draws_ge)} / ${commaInt(e.draws_n)}` : "—"}</b><span>${e.draws_n ? "draws as good" : "no random draws (see control)"}</span></div>
          <div><b title="${esc(ld.title)}">${ld.text}</b><span>median lead</span></div>
          <div><b>${(casesByRule.get(id) || []).length}</b><span>dated cases</span></div>
        </div>
        <p class="robust">${e.train_lift ? `Held-out check: ${e.train_lift.toFixed(2)}× on the first half, ${e.test_lift != null ? `${Number(e.test_lift).toFixed(2)}× on the held-out half` : "no held-out value"}. ` : ""}
          Proven means at least 1.5× chance and more hits than the best control draw (${commaInt(b.control_max)}).${b.base_rate && !isInhouse(r) ? ` ${tx(b.base_rate)}` : ""}</p>
        ${e.knobs ? `<details class="knobs"><summary>Tuning: fewer false positives or fewer false negatives</summary><p>${tx(e.knobs)} ${evLink(e.knobs_evidence, "evidence")}</p></details>` : ""}`;
    }
    // Dated cases (layer 3 behind each row), labelled with what they are (findings-2 #1).
    const list = (casesByRule.get(id) || []).filter(inSegCase);
    const typSet = typicalIds(id);
    const typical = list.filter((c) => typSet.has(c.case_id) || c.sample === "median" || c.sample === "typical").sort((a, c) => c.lead_days - a.lead_days);
    const main = list.filter((c) => !typical.includes(c)).sort((a, c) => c.lead_days - a.lead_days);
    const med = b && b.median_lead_days != null ? b.median_lead_days : null;
    let what = `${main.length} dated ${main.length === 1 ? "case" : "cases"}`;
    if (b && main.length >= b.hits) what = `all ${int(b.hits)} hits`;
    else if (b && main.length) what = `${med != null && main.every((c) => c.lead_days > med) ? "longest-lead " : ""}${main.length} of ${commaInt(b.hits)} hits`;
    const caseLine = (c) => `<a class="case" href="#case/${encodeURIComponent(c.case_id)}">
        <span class="who"><b>${esc(c.tender.buyer)}</b><small>${esc(c.tender.title)}</small></span>
        <span class="dt">${fmtDate(c.signal.date)} → ${fmtDate(c.tender.date)}</span><span class="ld">${int(c.lead_days)} d</span><span class="chev">›</span></a>`;
    h += `<div class="cases-h"><b>Dated cases: ${what}</b><span>${st.tier === "beats" ? "open a case for the buyer's words and the evidence" : st.tier === "candidate" ? "rule: untested" : "rule: no better than chance"}</span></div>
      ${main.length ? main.map(caseLine).join("") : `<p class="muted">No dated cases yet for this rule.</p>`}
      ${typical.length ? `<div class="cases-h"><b>Typical hits: ${typical.length} near the median${med != null ? ` of ${int(med)} d` : ""}</b></div>${typical.map(caseLine).join("")}` : ""}
      ${isInhouse(r) ? `<div class="inhouse-strip" id="inhouse-panel"></div>` : ""}
      <dl class="kv rule-meta">
        <dt>Upstream source</dt><dd>${tx(r.upstream_source)}</dd>
        <dt>Found by</dt><dd>${tx(r.found_by || "—")}</dd>
        ${b ? `<dt>Population</dt><dd>${tx(b.population || "—")}</dd><dt>Window</dt><dd>${tx(b.window || "—")}</dd><dt>Evidence</dt><dd>${evLink(b.evidence_path, esc(b.evidence_path), "mono")}</dd>` : ""}
      </dl>`;
    return { kind: "Rule", title: "", body: h, wide: true };
  }

  // ---- layer 2: the map of all rules (× chance against median lead)
  function panelMap() {
    const W = 680, H = 360, L = 44, R = 16, T = 14, B = 40;
    const pts = RULES.filter((r) => r.backtest).map((r) => {
      const ls = (casesByRule.get(r.rule_id) || []).map((c) => c.lead_days);
      const lead = r.backtest.median_lead_days != null ? r.backtest.median_lead_days : ls.length ? [...ls].sort((x, y) => x - y)[Math.floor((ls.length - 1) / 2)] : null;
      return { r, lead, lift: r.backtest.lift, n: r.backtest.n, approx: r.backtest.median_lead_days == null };
    }).filter((p) => p.lead);
    const ymax = Math.ceil(Math.max(...pts.map((p) => p.lift)) + 0.5);
    const lx = (d) => L + ((Math.log(d) - Math.log(5)) / (Math.log(1000) - Math.log(5))) * (W - L - R);
    const ly = (v) => T + (1 - v / ymax) * (H - T - B);
    const rad = (n) => 4 + Math.min(10, Math.sqrt(n) / 4);
    const grid = Array.from({ length: ymax + 1 }, (_, i) => `<line class="mg" x1="${L}" x2="${W - R}" y1="${ly(i)}" y2="${ly(i)}"/><text class="ma" x="${L - 8}" y="${ly(i) + 4}" text-anchor="end">${i}×</text>`).join("");
    const xt = [7, 30, 90, 180, 365, 730].map((d) => `<text class="ma" x="${lx(d)}" y="${H - B + 16}" text-anchor="middle">${d < 365 ? `${d} d` : `${d / 365} y`}</text>`).join("");
    const ctl = (r) => (isInhouse(r) ? "control: same buyers' last 3 seasons + difference-in-differences" : "control: random dates");
    // Proven rules carry their name (right of the dot, left of it in the right third, nudged up or down while
    // labels collide); not-proven rules carry a number keyed in the legend under the chart.
    const placed = [];
    const weakList = [];
    const dots = [...pts].sort((a, c) => c.lift - a.lift).map((p) => {
      const beats = p.r.beats_chance === true;
      const t = `${p.r.name}: ${p.lift.toFixed(2)}× chance, median lead ${p.approx ? "≥" : ""}${Math.round(p.lead)} d, n ${p.n}, ${ctl(p.r)}${beats ? "" : " · not proven"}`;
      const cx = lx(p.lead), cy = ly(p.lift), rr = rad(p.n);
      let label;
      if (beats) label = nm(p.r).split(/\s*(?:→|:)\s*/)[0].slice(0, 34);
      else { weakList.push(p); label = String(weakList.length); }
      const lw = label.length * 6.1;
      const left = cx > L + (W - L - R) * 0.62;
      let x0 = left ? cx - rr - 4 - lw : cx + rr + 4, y = cy + 4;
      const hit = (yy) => placed.some((b) => x0 < b.x + b.w + 4 && x0 + lw + 4 > b.x && Math.abs(yy - b.y) < 12);
      for (let k = 1; k < 8 && hit(y); k++) y = cy + 4 + (k % 2 ? 1 : -1) * Math.ceil(k / 2) * 12;
      placed.push({ x: x0, y, w: lw });
      return `<a href="#proof/rule/${encodeURIComponent(p.r.rule_id)}"><circle class="md ${beats ? "beats" : ""}" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${rr.toFixed(1)}"><title>${esc(t)}</title></circle>
        <text class="ml ${beats ? "" : "weak"}" x="${x0.toFixed(1)}" y="${y.toFixed(1)}"><title>${esc(t)}</title>${esc(label)}</text></a>`;
    }).join("");
    const legend = weakList.map((p, k) => `<a href="#proof/rule/${encodeURIComponent(p.r.rule_id)}"><b>${k + 1}</b> ${esc(nm(p.r))} <span class="muted">${p.lift.toFixed(2)}× · ${p.approx ? "≥" : ""}${int(p.lead)} d · not proven</span></a>`).join("");
    const untested = RULES.filter((r) => !r.backtest).length;
    const body = `<p class="crumb">Map of all ${RULES.length} rules</p><div class="ptitle"><div><h2>How often and how early</h2></div></div>
      <p class="control">Up: times better than random dates (× chance). Right: median lead before the call (log scale). Dot size: number of signals tested. Filled: proven (beats chance); hollow: not proven. Hover a dot for its control.</p>
      <svg class="map" viewBox="0 0 ${W} ${H}" role="img" aria-label="Rules map"><rect class="mband" x="${L}" y="${ly(1.5)}" width="${W - L - R}" height="${ly(0) - ly(1.5)}"/>${grid}${xt}${dots}
        <text class="ma" x="${W - R}" y="${H - 6}" text-anchor="end">median lead before the call →</text></svg>
      <div class="map-legend">${legend}</div>
      <p class="control">Shaded: below 1.5× chance, the bar a rule must clear. ${untested} untested rules have no point yet (see Not proven). The in-house rule is dated from the register's publication, so its lead is a lower bound (≥).</p>`;
    return { kind: "Map", title: "", body, wide: true };
  }

  // ---- layer 2: how the rules were found
  function panelMethod() {
    const F = S.funnel || {};
    const steps = (F.steps || []).map((st) => {
      const ev = Array.isArray(st.evidence) ? st.evidence : st.evidence ? [st.evidence] : [];
      const extra = st.id === "clusters" && st.top ? `<ul class="past">${st.top.map((t) => `<li>${esc(t.label)} <span class="muted">${int(t.tenders)} tenders</span></li>`).join("")}</ul>`
        : st.id === "beat_chance" && st.rules ? `<ul class="past">${st.rules.map((x) => `<li><a href="#proof/rule/${encodeURIComponent(x.rule_id)}">${esc(x.name)}</a> <span class="muted">${Number(x.lift).toFixed(2)}×</span></li>`).join("")}</ul>`
        : st.id === "search" && st.survived_held_out ? `<p class="small muted">${st.executable != null ? `${int(st.executable)} executable, ` : ""}${st.finalists != null ? `${int(st.finalists)} finalists; ` : ""}survived the held-out test: ${esc(st.survived_held_out.join("; "))}</p>` : "";
      return `<div class="mstep"><b class="mn">${st.n != null ? int(st.n) : "—"}</b><div><p>${esc(st.label || st.id)}${st.share != null ? ` <span class="muted">(${pct0(st.share)})</span>` : ""}</p>${extra}
        <p class="small">${ev.map((p) => evLink(p, esc(p), "mono")).join(" · ")}</p></div></div>`;
    }).join("");
    const fails = (F.notable_failures || []).map((f) => `<li>${esc(f.what || f.rule_id)} ${evLink(f.evidence || f.evidence_path, `${Number(f.lift).toFixed(2)}×`, "mono")}</li>`).join("");
    const cov = S.coverage || {};
    const body = `<p class="crumb">Method</p><div class="ptitle"><div><h2>How the rules were found</h2></div></div>
      <p class="control">An LLM read tender documents and kept the buyer's stated reason only when the quote is found verbatim. Recurring reasons became explicit rules; each rule was replayed on TED against a control.</p>
      <div class="msteps">${steps}</div>
      ${fails ? `<p class="heading">Notable failures</p><ul class="past">${fails}</ul>` : ""}
      ${cov.definition ? `<div class="cover"><b>Coverage ${int(cov.k)} of ${int(cov.n)}</b>: ${tx(cov.definition)} ${evLink(cov.evidence_path, "evidence")}</div>` : ""}`;
    return { kind: "Method", title: "", body, wide: true };
  }

  // ---- layer 2: rules that are not proven
  function panelNotProven() {
    const rows = RULES.filter((r) => r.beats_chance !== true).sort((a, b) => (b.backtest ? 1 : 0) - (a.backtest ? 1 : 0) || ((b.backtest || {}).lift || 0) - ((a.backtest || {}).lift || 0));
    const line = (r) => {
      const b = r.backtest, n = (casesByRule.get(r.rule_id) || []).length;
      return `<a class="nprow" href="#proof/rule/${encodeURIComponent(r.rule_id)}"><span class="pr-name" title="${esc(r.name)}">${esc(nm(r))}</span>
        <span class="num">${b ? `${commaInt(b.hits)} of ${commaInt(b.n)} vs ${about(b.control_mean)}` : "not backtested"}</span>
        <span class="pr-lift weak">${b ? `${b.lift.toFixed(2)}×` : "—"}</span><span class="pr-cases">${n} dated</span><span class="pr-tags">${pill(demandOf(r.rule_id))}${tagHtml(r)}</span><span class="chev">›</span></a>`;
    };
    const t = rows.filter((r) => r.backtest), u = rows.filter((r) => !r.backtest);
    // Near miss (round 3 #1): at least 1.5x, but hits no more than the best control draw.
    const near = t.filter((r) => r.backtest.lift >= 1.5 && r.backtest.hits <= r.backtest.control_max);
    const rest = t.filter((r) => !near.includes(r));
    const why = (r) => { const b = r.backtest, e = XR[r.rule_id] || {};
      return `${commaInt(b.hits)} hits, and the best random draw also reached ${commaInt(b.control_max)}${e.draws_n ? ` (${e.draws_ge} of ${commaInt(e.draws_n)} draws as good)` : ""} · ${b.lift.toFixed(2)}× · median lead ${b.median_lead_days != null ? `${int(b.median_lead_days)} d` : "—"}`; };
    const body = `<p class="crumb">Not proven</p><div class="ptitle"><div><h2>${t.length} tested, not proven</h2><p class="control">plus ${u.length} untested candidates below</p></div></div>
      <p class="control">A rule is proven only at 1.5× chance or more and with more hits than the best control draw. These rules stay on the watch list: they never make a timing claim. Their dated cases are labelled "no better than chance" or "untested".</p>
      ${near.length ? `<div class="cases-h"><b>Near miss</b><span>at least 1.5×, but a random draw did as well</span></div>${near.map((r) => line(r) + `<p class="np-why">${why(r)}</p>`).join("")}` : ""}
      <div class="cases-h"><b>Tested, not better than chance</b></div>${rest.map(line).join("")}
      <div class="cases-h"><b>Untested candidates</b></div>${u.map(line).join("")}`;
    return { kind: "Not proven", title: "", body, wide: true };
  }

  // ---- layer 2: test a signal idea
  function panelIdeas() {
    const body = `<p class="crumb">Test a signal idea</p><div class="ptitle"><div><h2>${IDEAS.length} ideas tried tonight</h2></div></div>
      <p class="control">Any question becomes one explicit rule, replayed on TED on a training half and a held-out half against 1,000 random dates. Run it yourself: <code>.venv/Scripts/python.exe -I scripts/test_signal.py &lt;idea&gt;</code></p>
      ${IDEAS.map((i) => `<div class="idea"><p class="heading">${esc(i.title || i.id)}</p>
        <p><span class="muted">Question:</span> ${tx(i.question)}</p>
        <p class="ifthen">${tx(i.rule).replace(/\b(IF|THEN|WITHIN)\b/g, "<b>$1</b>")}</p>
        ${i.held_out ? `<p class="mono small">${esc(i.held_out)}</p>` : ""}
        <p class="verdict-line ${/^beats chance/i.test(i.verdict) ? "beats" : ""}">VERDICT: ${tx(i.verdict)}</p>
        <p class="small"><code>${esc(i.command)}</code> · ${evLink(i.evidence, "evidence")}</p></div>`).join("")}`;
    return { kind: "Signal ideas", title: "", body, wide: true };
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
      ["description", `${f.basis} ${r ? r.logic : ""}${edgeOf(f) && edgeOf(f).sentence ? ` Your edge: ${edgeOf(f).sentence}` : ""}`.trim()],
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
      // Calm no-signal answer (mockup-5-calm-v2-check.png): the tender, a clear verdict, the proven rules that were
      // checked, the data's own reason, coverage. Per-rule reasons are not in the data, so none are invented.
      const cov = S.coverage || { k: S.k_covered, n: S.n_viran_fi };
      body = `<div class="tender-box"><p class="small muted">${esc(k.ref)} · call for tenders · published ${fmtDate(k.tender_date)}${k.in_viran_set ? " · in Viran's set" : ""}</p>
          <p class="heading">${ext(k.url, tx(k.title))}</p><p class="small">${esc(k.buyer)}${k.buyer_id ? ` (${esc(k.buyer_id)})` : ""}</p></div>
        <div class="verdict"><span class="ring">0</span><div><h3 class="lead-sentence">No public signal before this tender</h3>
          <p>None of the ${PROVEN.length} proven rules fired for this buyer before ${fmtDate(k.tender_date)}.${k.reason_if_not ? ` ${tx(k.reason_if_not)}` : ""}</p></div></div>
        <div class="checked-h"><span>Rules checked against the public record before ${fmtDate(k.tender_date)}</span><span>${PROVEN.length} of ${PROVEN.length} checked</span></div>
        ${PROVEN.map((r) => `<div class="ck"><a href="#proof/rule/${encodeURIComponent(r.rule_id)}">${esc(nm(r))}</a><span>no signal found</span></div>`).join("")}
        ${tr.timeline}
        <div class="cover">We cover <b>${int(cov.k)} of ${int(cov.n)}</b> Finnish tenders in Viran's set (${(100 * cov.k / cov.n).toFixed(1)} %): we only flag what beats chance.
          Signals that did not beat chance, such as a contract end date, are listed under <a href="#proof/notproven">Not proven</a>.</div>`;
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
    // Owner decision Sat 21:45: the CRM action first, then everything the Upcoming row no longer shows.
    let body = `<div class="crm-top"><div data-crmcell="${esc(f.flag_id)}">${crmCell(f)}</div>
      <span class="small muted">${state.crm.mode === "hubspot" ? "creates a HubSpot deal with the fields in the CRM section" : `CSV for HubSpot and Salesforce import (${esc(state.crm.reason)})`}</span></div>
      <dl class="kv flag-facts">
        <dt>Buyer</dt><dd>${esc(f.buyer)}${f.buyer_id ? ` <span class="mono">${esc(f.buyer_id)}</span>` : ""}</dd>
        <dt>What</dt><dd>${tx(f.what)}</dd>
        <dt>Rule</dt><dd>${esc(r.name || f.rule_id)}${demandOf(f.rule_id) ? ` <span class="small muted">· ${esc(demandOf(f.rule_id))}</span>` : ""}</dd>
        <dt>Signal</dt><dd><span class="mono">${fmtDate(f.signal.date)}</span> ${ext(f.signal.source_url, esc(SOURCE_LABEL[f.signal.source_type] || "notice"))}</dd>
        <dt>Reach the buyer</dt><dd>${reachBuyer(f)}</dd>
      </dl>`;
    const ed = edgeOf(f);
    if (ed) {
      const lead = ed.source === "inhouse" && !ed.sentence ? `Never tendered: bought from ${esc(ed.winner || "an in-house company")} in-house.` : "";
      body += `<div class="edge-box"><p class="heading">Your edge${edgeTag(f) ? ` <span class="pill edge-pill">${edgeTag(f)}</span>` : ""}</p>
        ${lead ? `<p>${lead}</p>` : ""}${ed.sentence ? `<p>${tx(ed.sentence)}</p>` : ""}
        ${ed.url ? `<p class="small">${ext(ed.url, `${esc(ed.source === "inhouse" ? "State Treasury register" : ed.ref || "source notice")}${ed.date ? ` · ${fmtDate(ed.date)}` : ""} ↗`)}</p>` : ""}</div>`;
    }
    body += sec(1, "Why flagged", `<p class="why-flagged">${strongNums(f.basis)}<span class="sep"> · </span>${strengthTag(r, tierOf(f))}</p>${fTrack}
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
    body += sec(n++, "CRM", `<p class="label">${state.crm.mode === "hubspot" ? "Will create in HubSpot:" : "Will create in HubSpot (CSV import):"}</p>
      <dl class="kv">${fields.map(([k, v]) => `<dt class="mono">${k}</dt><dd>${/url$/.test(k) && v ? ext(v, esc(v)) : /date|_start|_end|signal_id|tunnus/.test(k) ? `<span class="mono">${esc(v)}</span>` : esc(v) || '<span class="muted">—</span>'}</dd>`).join("")}</dl>`);
    return { kind: "Flag", title: `${esc(f.buyer)} · ${esc(f.what)}`, body, stale: isStale(f.computed_at) ? `Computed ${fmtDate(f.computed_at)}: dates may have moved` : "" };
  }

  function renderPanel() {
    const p = $("panel");
    if (!state.panel) { p.hidden = true; return; }
    const { kind, id } = state.panel;
    const LAYERS = { map: panelMap, method: panelMethod, notproven: panelNotProven, ideas: panelIdeas };
    const v = kind === "check" ? panelCheck(id) : kind === "case" ? panelCase(id) : kind === "rule" ? panelRule(id)
      : kind === "layer" ? (LAYERS[id] || (() => null))() : panelFlag(id);
    p.classList.toggle("wide", !!(v && v.wide));
    p.classList.toggle("no-title", !!(v && v.wide));
    const out = v || { kind: kind === "check" ? "Tender check" : kind === "case" ? "Case" : "Flag", title: esc(id),
      body: `<p>Nothing found for <span class="mono">${esc(id)}</span>.</p><p><button class="btn" type="button" data-close>Close</button></p>` };
    $("panel-kind").textContent = out.kind;
    $("panel-title").innerHTML = out.title;
    $("panel-body").innerHTML = out.body;
    $("panel-body").scrollTop = 0;
    p.hidden = false;
    fitTracks($("panel-body"));
    if ($("inhouse-panel")) inhouseStrip($("inhouse-panel"), true);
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
      // Calm Proof: #proof/rule/<id> opens the rule in the side panel (layer 2); #proof/map|method|notproven|ideas
      // open the other layers.
      if (rest[0] === "rule" && rest[1] && ruleById.has(rest.slice(1).join("/"))) {
        state.rule = rest.slice(1).join("/");
        state.panel = { kind: "rule", id: state.rule };
      } else if (["map", "method", "notproven", "ideas"].includes(rest[0])) state.panel = { kind: "layer", id: rest[0] };
    }
  }
  function baseHash() {
    if (state.tab === "live") return "#live";
    return state.tab === "upcoming" ? (state.ruleFilter ? `#upcoming/rule/${encodeURIComponent(state.ruleFilter)}` : "#upcoming")
      : "#proof";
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
    $("check-form-top").hidden = state.tab === "proof";
    if (state.tab === "proof") renderProof();
    else if (state.tab === "live") renderLive();
    else renderUpcoming();
    renderPanel();
  }

  // ------------------------------------------------------------------ events
  window.addEventListener("hashchange", () => { parseHash(); render(); });

  $("check-form").addEventListener("submit", (e) => { e.preventDefault(); runCheck($("check-input").value); });
  // Round 3 #3: a random tender a proven rule caught at least 30 days ahead.
  $("caught").addEventListener("click", () => {
    const pool = CHECKS.filter((k) => k.covered === true && (k.signals || []).some((sg) => PROVEN_IDS.has(sg.rule_id) && sg.lead_days >= 30));
    if (!pool.length) return;
    const k = pool[Math.floor(Math.random() * pool.length)];
    $("check-input").value = k.ref;
    runCheck(k.ref);
  });
  $("random").addEventListener("click", () => {
    // Uniform over every entry in Viran's set, covered or not (brief 6.0; acceptance "Random is unbiased").
    const pool = CHECKS.filter((k) => k.in_viran_set === true);
    if (!pool.length) return;
    const k = pool[Math.floor(Math.random() * pool.length)];
    $("check-input").value = k.ref;
    runCheck(k.ref);
  });

  $("view-proof").addEventListener("click", (e) => {
    const hb = e.target.closest("[data-hero]");
    if (hb) { state.heroIdx = (state.heroIdx || 0) + +hb.dataset.hero; state.heroOpen = false; renderHero(); }
  });
  $("check-form-top").addEventListener("submit", (e) => {
    e.preventDefault();
    const v = $("check-input-top").value;
    $("check-input").value = v;
    const bad = check(v).error;
    $("check-input-top").toggleAttribute("aria-invalid", !!bad);
    runCheck(v);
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
    if (e.target.closest("#uncontested")) { state.uncontested = !state.uncontested; state.flagLimit = 50; renderUpcoming(); return; }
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
    if (e.target.closest("#panel, .check-band, .topbar, tr[data-case], tr[data-flag], [data-rule], a, button, input, select, th")) return;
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
