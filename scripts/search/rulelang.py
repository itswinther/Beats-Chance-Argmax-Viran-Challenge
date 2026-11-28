"""Rule language for the automated rule search: every rule is one IF ... THEN ... WITHIN sentence.

A rule is a JSON object (validated by `validate`, executed by `run_rule`, read aloud by `sentence`):

{
 "name": "<= 60 chars",
 "signal": {                         # which TED notices of Finnish buyers fire the rule
   "kind": "award" | "pin" | "cn" | "modification",
   "cpv_prefix":   ["4521", ...],     # any CPV code of the notice starts with one of these (optional)
   "cpv_exclude":  ["79", ...],       # no CPV code starts with these (optional)
   "title_any":    ["koulu", ...],    # full notice title (lower case) contains one of these (optional)
   "title_none":   ["puite", ...],    # ... and none of these (optional)
   "buyer_kind":   ["municipality", ...],  # see BUYER_KINDS, derived from the buyer name (optional)
   # award notices only (TED fields BT-161, BT-759, BT-142, BT-144, procedure type):
   "value_min_eur": 1000000, "value_max_eur": null,
   "procedure_type": ["open", "restricted", "neg-w-call", "neg-wo-call", "comp-dial"],
   "tenders_min": 1, "tenders_max": 1,          # fewest tenders received in any awarded lot
   "outcome": "awarded" | "failed" | "any",     # failed = some lot closed with no winner (BT-142 clos-nw)
   "no_award_reason": ["no-rece", "all-rej", ...],  # BT-144 codes (only with outcome failed)
   # award notices and calls for tenders:
   "duration_months_min": 24, "duration_months_max": null,  # contract duration (end - start, or stated period)
   "framework": true | false,                   # framework agreement or not
   "has_renewal": true | false,                 # renewal / option periods stated
   "end_months_min": 6, "end_months_max": 24    # stated contract end lies this many months after the notice
 },
 "anchor": "publication" | "contract_end",      # the window is counted from the notice date or the stated end
 "window": [30, 365],                           # days after (negative = before) the anchor
 "target": {                                    # the later call for tenders (cn-standard) of the SAME buyer
   "title_sim_min": 0.5,     # title-stem Jaccard with the signal title (eForms titles only) (optional)
   "same_cpv_digits": 3,     # target main CPV shares this many leading digits with the signal main CPV (optional)
   "cpv_prefix": ["391"],    # target main CPV starts with one of these (optional)
   "title_any": ["kalust"]   # target title contains one of these (optional)
 }                           # at least one target condition; all given conditions must hold
}

HIT      a cn-standard of the same buyer (Y-tunnus), another procedure, not the signal itself, meeting the
         target conditions, published in [anchor + window[0], anchor + window[1]].
CONTROL  the same signals with the anchor replaced by a random date in the signal's eligible range
         (1000 seeded draws, scripts/backtest/engine.py evaluate()): does the signal tell WHEN, or only WHO?
ELIGIBLE the whole window lies in the CN observation 2023-10-01 .. 2026-11-27; for contract_end the
         anchor (and every control date) is at least 30 days after the notice AND its whole window lies after
         the notice (fair control, advisory 12:19).
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts/backtest"))
from engine import CN_START, DAY, OBS_END, core_title, d, evaluate, fair_lo, jacc, load, predicted_end, stems  # noqa: E402

RERUN_EV = ROOT / "evidence/backtest-rerun-2026-11-28/input_can_results.json"
VAR_EV = ROOT / "evidence/backtest-retender-variants-2026-11-28"
INPUTS = ["data/ted/probe/can_2023_2025.json", "data/ted/probe/can_2026.json", "data/ted/probe/cn_2023_2026.json",
          "data/ted/probe/pin_2023_2026.json", "evidence/backtest-rerun-2026-11-28/input_can_results.json",
          "evidence/backtest-retender-variants-2026-11-28/input_can_values.json",
          "evidence/backtest-retender-variants-2026-11-28/input_can_modif.json"]

KINDS = ("award", "pin", "cn", "modification")
BUYER_KINDS = ("municipality", "wellbeing_region", "joint_authority", "state", "education", "company", "other")
PROC_TYPES = ("open", "restricted", "neg-w-call", "neg-wo-call", "comp-dial", "innovation", "oth-single", "oth-mult")
REASONS = ("no-rece", "all-rej", "one-admis", "chan-need", "ins-fund", "rev-buyer", "rev-body", "tch-pr-error",
           "no-signed", "other")
SIGNAL_KEYS = {"kind", "cpv_prefix", "cpv_exclude", "title_any", "title_none", "buyer_kind", "value_min_eur",
               "value_max_eur", "procedure_type", "tenders_min", "tenders_max", "outcome", "no_award_reason",
               "duration_months_min", "duration_months_max", "framework", "has_renewal", "end_months_min",
               "end_months_max"}
AWARD_ONLY = {"value_min_eur", "value_max_eur", "procedure_type", "tenders_min", "tenders_max", "outcome",
              "no_award_reason"}
TARGET_KEYS = {"title_sim_min", "same_cpv_digits", "cpv_prefix", "title_any"}
MAX_WINDOW_END = 365   # a longer window leaves no 2025-26 signals to test on
KIND_WORDS = {"award": "a TED award notice", "pin": "a TED prior information notice (PIN)",
              "cn": "a TED call for tenders", "modification": "a TED contract modification notice"}


def buyer_kind(name: str) -> str:
    n = (name or "").lower()
    if re.search(r"hyvinvointialue|välfärdsområde|sairaanhoitopiir|sjukvårdsdistrikt|\bhus\b|helsingin ja uudenmaan", n):
        return "wellbeing_region"
    if re.search(r"kuntayhtymä|samkommun|kuntaliit|seutu|liikenne - kuntayhtym|koulutuskuntayhtym", n):
        return "joint_authority"
    if re.search(r"yliopisto|university|universitet|högskola|ammattikorkeakoulu|ammattiopisto|koulutus|akatemia|opisto", n):
        return "education"
    if re.search(r"kaupunki|kunta\b|kunnan|\bstad\b|kommun|\bkunta$|landskapsregering", n):
        return "municipality"
    if re.search(r"\boy\b|\boyj\b|\bab\b|\bltd\b|osakeyhtiö|liikelaitos", n):
        return "company"
    if re.search(r"virasto|laitos|ministeri|puolustusvoim|poliisi|tulli|rajavartio|keskus|valtion|senaatti|"
                 r"väylä|hallitus|metsähallitus|verohallinto|kela|eduskunta|tuomioistuin|maanmittaus|luonnonvara|"
                 r"tilastokeskus|traficom|fimea|thl|ely-", n):
        return "state"
    return "other"


def _title(t):
    if isinstance(t, dict):
        return t.get("fin") or t.get("eng") or t.get("swe") or next(iter(t.values()), "")
    return t or ""


def _months(v, u):
    return float(v) * {"DAY": 1 / 30.4375, "WEEK": 7 / 30.4375, "MONTH": 1, "YEAR": 12}.get(u, 0)


def _duration_months(n):
    vals, units = n.get("duration-period-value-lot") or [], n.get("duration-period-unit-lot") or []
    if vals and len(vals) == len(units):
        try:
            return max(_months(v, u) for v, u in zip(vals, units))
        except ValueError:
            pass
    s = [d(x) for x in (n.get("contract-duration-start-date-lot") or []) if x]
    e = [d(x) for x in (n.get("contract-duration-end-date-lot") or []) if x]
    if s and e and max(e) > min(s):
        return (max(e) - min(s)).days / 30.4375
    return None


class Data:
    """All notices in one normalised shape, plus the call-for-tenders index per buyer."""

    def __init__(self):
        res = {r["publication-number"]: r for r in json.loads(RERUN_EV.read_text(encoding="utf-8"))["rows"]}
        vals = {r["publication-number"]: r for r in
                json.loads((VAR_EV / "input_can_values.json").read_text(encoding="utf-8"))["rows"]}
        mods = json.loads((VAR_EV / "input_can_modif.json").read_text(encoding="utf-8"))["rows"]
        self.notices = {k: [] for k in KINDS}
        seen = set()

        def add(kind, n, extra=None):
            full = _title(n.get("notice-title"))
            t = core_title(full)
            buyers = frozenset(n.get("buyer-identifier") or [])
            if not buyers:
                return
            pid = n.get("procedure-identifier")
            key = (kind, buyers, pid) if (pid and kind in ("award", "cn")) else (kind, buyers, (t or full).lower())
            if key in seen:  # repeated notices of one procedure or need: keep the first
                return
            seen.add(key)
            names = n.get("buyer-name") or [""]
            cpvs = [c for c in (n.get("classification-cpv") or []) if c]
            rec = dict(kind=kind, pubno=n["publication-number"], pub=d(n["publication-date"]), buyers=buyers,
                       buyer_name=names, bkind=buyer_kind(names[0]), title=t or full, full=full.lower(),
                       real_title=bool(t), st=stems(t) if t else set(), cpvs=cpvs, main=cpvs[0] if cpvs else "",
                       pid=pid, prev=set(n.get("previous-notice-id-proc") or []),
                       duration=_duration_months(n), framework=any(x != "none" for x in (n.get("framework-agreement-lot") or [])),
                       renewal=any(str(x) not in ("0", "") for x in (n.get("renewal-maximum-lot") or [])))
            if kind in ("award", "cn"):
                e, _ = predicted_end(n)
                rec["end"] = e if (e and e > rec["pub"]) else None
            else:
                rec["end"] = None
            if extra:
                rec.update(extra)
            self.notices[kind].append(rec)

        for n in load("can_2023_2025") + load("can_2026"):
            r, v = res.get(n["publication-number"], {}), vals.get(n["publication-number"], {})
            status = set(r.get("BT-142-LotResult") or [])
            counts = [int(x) for x in (r.get("BT-759-LotResult") or []) if str(x).isdigit()]
            val = v.get("BT-161-NoticeResult")
            cur = v.get("BT-161-NoticeResult-Currency")
            try:
                val = float(val[0] if isinstance(val, list) else val) if val not in (None, []) else None
            except (TypeError, ValueError):
                val = None
            if cur and (cur[0] if isinstance(cur, list) else cur) != "EUR":
                val = None
            failed = "clos-nw" in status or _title(n.get("notice-title")).lower().split(" – ")[-1].lstrip().startswith(
                ("keskeytysilmoitus", "keskeytetty"))
            add("award", n, dict(proc=r.get("procedure-type"), failed=failed, awarded="selec-w" in status,
                                 tenders=min(counts) if counts else None, value=val,
                                 reasons=set(r.get("BT-144-LotResult") or [])))
        for n in load("cn_2023_2026"):
            add("cn", n)
        for n in load("pin_2023_2026"):
            add("pin", n)
        for n in mods:
            add("modification", n)
        # Targets: calls for tenders with a real (eForms) title or any title, per buyer, inside the observation.
        self.cn_by = collections.defaultdict(list)
        for c in self.notices["cn"]:
            if CN_START <= c["pub"] <= OBS_END:
                for b in c["buyers"]:
                    self.cn_by[b].append(c)

    def stats(self):
        out = {}
        for k, rows in self.notices.items():
            out[k] = {"notices": len(rows), "by_year": dict(sorted(collections.Counter(r["pub"].year for r in rows).items())),
                      "real_title": sum(r["real_title"] for r in rows)}
        return out


def validate(rule):
    """Return a list of problems (empty = executable)."""
    errs = []
    if not isinstance(rule, dict):
        return ["rule is not an object"]
    if not rule.get("name") or len(rule["name"]) > 60:
        errs.append("name missing or longer than 60 chars")
    s, t = rule.get("signal") or {}, rule.get("target") or {}
    if s.get("kind") not in KINDS:
        errs.append(f"signal.kind must be one of {KINDS}")
    if set(s) - SIGNAL_KEYS:
        errs.append(f"unknown signal keys {sorted(set(s) - SIGNAL_KEYS)}")
    if s.get("kind") != "award" and set(s) & AWARD_ONLY - {k for k in s if s[k] in (None, [], "any")}:
        errs.append(f"keys {sorted(set(s) & AWARD_ONLY)} need kind=award")
    if set(t) - TARGET_KEYS:
        errs.append(f"unknown target keys {sorted(set(t) - TARGET_KEYS)}")
    if not any(t.get(k) not in (None, [], 0) for k in TARGET_KEYS):
        errs.append("target needs at least one condition")
    if rule.get("anchor") not in ("publication", "contract_end"):
        errs.append("anchor must be publication or contract_end")
    if rule.get("anchor") == "contract_end" and s.get("kind") not in ("award", "cn"):
        errs.append("contract_end anchor needs kind award or cn")
    w = rule.get("window")
    if not (isinstance(w, list) and len(w) == 2 and all(isinstance(x, int) for x in w) and w[0] < w[1]):
        errs.append("window must be [start_days, end_days] integers, start < end")
    elif w[1] > MAX_WINDOW_END or w[0] < -365:
        errs.append(f"window must lie within [-365, {MAX_WINDOW_END}] days")
    elif rule.get("anchor") == "publication" and w[0] < 1:
        errs.append("publication anchor: window must start >= 1 day after the notice")
    for k in ("buyer_kind",):
        if s.get(k) and set(s[k]) - set(BUYER_KINDS):
            errs.append(f"buyer_kind values must be in {BUYER_KINDS}")
    if s.get("outcome") not in (None, "awarded", "failed", "any"):
        errs.append("outcome must be awarded, failed or any")
    sd = t.get("same_cpv_digits")
    if sd is not None and sd not in (2, 3, 4, 5, 6, 7, 8):
        errs.append("same_cpv_digits must be 2..8")
    return errs


def _has(text, words):
    return any(w.lower() in text for w in words)


def select(data, rule):
    """Signals (notice records) that fire the rule's IF part."""
    s = rule["signal"]
    out = []
    for n in data.notices[s["kind"]]:
        if s.get("cpv_prefix") and not any(c.startswith(tuple(s["cpv_prefix"])) for c in n["cpvs"]):
            continue
        if s.get("cpv_exclude") and any(c.startswith(tuple(s["cpv_exclude"])) for c in n["cpvs"]):
            continue
        if s.get("title_any") and not _has(n["full"], s["title_any"]):
            continue
        if s.get("title_none") and _has(n["full"], s["title_none"]):
            continue
        if s.get("buyer_kind") and n["bkind"] not in s["buyer_kind"]:
            continue
        if s["kind"] == "award":
            if s.get("value_min_eur") is not None and (n["value"] is None or n["value"] < s["value_min_eur"]):
                continue
            if s.get("value_max_eur") is not None and (n["value"] is None or n["value"] >= s["value_max_eur"]):
                continue
            if s.get("procedure_type") and n["proc"] not in s["procedure_type"]:
                continue
            if s.get("tenders_min") is not None and (n["tenders"] is None or n["tenders"] < s["tenders_min"]):
                continue
            if s.get("tenders_max") is not None and (n["tenders"] is None or n["tenders"] > s["tenders_max"]):
                continue
            oc = s.get("outcome") or "any"
            if oc == "failed" and not n["failed"]:
                continue
            if oc == "awarded" and (n["failed"] or not n["awarded"]):
                continue
            if s.get("no_award_reason") and not (n["reasons"] & set(s["no_award_reason"])):
                continue
        if s.get("duration_months_min") is not None and (n["duration"] is None or n["duration"] < s["duration_months_min"]):
            continue
        if s.get("duration_months_max") is not None and (n["duration"] is None or n["duration"] > s["duration_months_max"]):
            continue
        if s.get("framework") is not None and n["framework"] != s["framework"]:
            continue
        if s.get("has_renewal") is not None and n["renewal"] != s["has_renewal"]:
            continue
        if s.get("end_months_min") is not None or s.get("end_months_max") is not None:
            if not n.get("end"):
                continue
            m = (n["end"] - n["pub"]).days / 30.4375
            if s.get("end_months_min") is not None and m < s["end_months_min"]:
                continue
            if s.get("end_months_max") is not None and m > s["end_months_max"]:
                continue
        if rule["anchor"] == "contract_end" and not n.get("end"):
            continue
        out.append(n)
    return out


def target_matches(data, rule, n):
    """Calls for tenders (date, rec, sim) of the same buyer meeting the THEN part, in the engine's format."""
    t = rule["target"]
    thr, sd = t.get("title_sim_min"), t.get("same_cpv_digits")
    if thr and not n["real_title"]:
        return []
    res, seen = [], set()
    after = n["pub"] if rule["anchor"] == "contract_end" else None
    for b in n["buyers"]:
        for c in data.cn_by.get(b, ()):
            if c["pubno"] in seen or c["pubno"] == n["pubno"] or c["pubno"] in n["prev"]:
                continue
            if n["pid"] and c["pid"] == n["pid"]:
                continue
            if after and c["pub"] <= after:
                continue
            if t.get("cpv_prefix") and not c["main"].startswith(tuple(t["cpv_prefix"])):
                continue
            if sd and (not n["main"] or c["main"][:sd] != n["main"][:sd]):
                continue
            if t.get("title_any") and not _has(c["full"], t["title_any"]):
                continue
            sim = jacc(n["st"], c["st"]) if c["real_title"] and n["real_title"] else 0.0
            if thr and sim < thr:
                continue
            seen.add(c["pubno"])
            res.append((c["pub"], (c["pub"], c["pid"], c["st"], c["title"], c["pubno"]), round(sim, 4)))
    return res


SPLITS = {"train": (2023, 2024), "test": (2025, 2026)}


def run_rule(data, rule, split):
    """Backtest one rule on one split (signal publication year). Returns (row, hits, signals)."""
    a, b = rule["window"]
    lo_y, hi_y = SPLITS[split]
    sigs = []
    for n in select(data, rule):
        if not lo_y <= n["pub"].year <= hi_y:
            continue
        p = n["pub"] if rule["anchor"] == "publication" else n["end"]
        lo = CN_START - a * DAY
        if rule["anchor"] == "contract_end":
            lo = fair_lo(max(lo, n["pub"] + 30 * DAY), n["pub"], a)  # advisory 12:19: whole window after the notice
        hi = OBS_END - b * DAY
        if not (lo <= p <= hi):
            continue
        sigs.append(dict(n, p=p, lo=lo, hi=hi, ms=target_matches(data, rule, n)))
    row, hits = evaluate(sigs, a, b)
    return row, hits, sigs


def sentence(rule):
    s, t = rule["signal"], rule["target"]
    cond = []
    if s.get("cpv_prefix"):
        cond.append("CPV starting " + "/".join(s["cpv_prefix"]))
    if s.get("cpv_exclude"):
        cond.append("no CPV starting " + "/".join(s["cpv_exclude"]))
    if s.get("title_any"):
        cond.append("title containing " + " or ".join(f"'{w}'" for w in s["title_any"]))
    if s.get("title_none"):
        cond.append("title without " + ", ".join(f"'{w}'" for w in s["title_none"]))
    if s.get("buyer_kind"):
        cond.append("buyer is " + " or ".join(k.replace("_", " ") for k in s["buyer_kind"]))
    if s.get("value_min_eur") is not None:
        cond.append(f"total value >= EUR {s['value_min_eur']:,.0f}")
    if s.get("value_max_eur") is not None:
        cond.append(f"total value < EUR {s['value_max_eur']:,.0f}")
    if s.get("procedure_type"):
        cond.append("procedure " + "/".join(s["procedure_type"]))
    if s.get("tenders_min") is not None or s.get("tenders_max") is not None:
        cond.append(f"tenders received {s.get('tenders_min') or 0}..{s.get('tenders_max') if s.get('tenders_max') is not None else 'any'}")
    if s.get("outcome") == "failed":
        cond.append("a lot closed with no winner" + (f" (reason {'/'.join(s['no_award_reason'])})" if s.get("no_award_reason") else ""))
    if s.get("outcome") == "awarded":
        cond.append("winner chosen in every lot")
    if s.get("duration_months_min") is not None or s.get("duration_months_max") is not None:
        cond.append(f"contract duration {s.get('duration_months_min') or 0}..{s.get('duration_months_max') or 'any'} months")
    if s.get("framework") is not None:
        cond.append("a framework agreement" if s["framework"] else "not a framework agreement")
    if s.get("has_renewal") is not None:
        cond.append("with renewal options" if s["has_renewal"] else "without renewal options")
    if s.get("end_months_min") is not None or s.get("end_months_max") is not None:
        cond.append(f"stated contract end {s.get('end_months_min') or 0}..{s.get('end_months_max') or 'any'} months after the notice")
    then = []
    if t.get("cpv_prefix"):
        then.append("main CPV starting " + "/".join(t["cpv_prefix"]))
    if t.get("same_cpv_digits"):
        then.append(f"the same {t['same_cpv_digits']}-digit CPV")
    if t.get("title_any"):
        then.append("title containing " + " or ".join(f"'{w}'" for w in t["title_any"]))
    if t.get("title_sim_min"):
        then.append(f"a similar title (title-stem Jaccard >= {t['title_sim_min']})")
    a, b = rule["window"]
    anchor = "the notice" if rule["anchor"] == "publication" else "the stated contract end"
    def rel(x):
        return f"{abs(x)} days {'after' if x >= 0 else 'before'}"
    return (f"IF {KIND_WORDS[s['kind']]} of a Finnish buyer B" + (" has " + "; ".join(cond) if cond else "")
            + f" THEN expect a call for tenders from B (same Y-tunnus) with " + " and ".join(then)
            + f" WITHIN {rel(a)} .. {rel(b)} {anchor}")


def signature(rule):
    """Canonical JSON for de-duplicating proposals."""
    keep = {k: rule.get(k) for k in ("signal", "anchor", "window", "target")}
    return json.dumps(keep, sort_keys=True, ensure_ascii=False)
