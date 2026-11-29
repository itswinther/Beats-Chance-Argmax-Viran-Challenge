"""argmax-tender-watch: a Maritime agent that keeps the pre-tender signals current, with explicit rules only.

Every day (a Maritime cron trigger sends "scan"), it reads the last few days of Finnish TED notices and applies
ONLY the rules that beat chance in the backtest (watcher/rules_bundle.json, made by watcher/bundle.py from
data/derived/rules.json). Each new flag names its rule in words, the signal notice (URL and date), the expected
window and the rule's track record (hits vs the random-date control). Open flags are re-checked on every scan:
when the predicted call arrives, the flag is marked as a live hit; when the window ends without it, as a miss.

Never contacts anyone. The only outbound host is the TED search API (ALLOWED_HOSTS). It never pushes to a CRM:
it writes a HubSpot import CSV under DATA_DIR for a person to import.

Container contract (Maritime custom framework): listens on 0.0.0.0:$PORT, GET /health, POST /chat
{"message": ...} answered within 30 s (plain text), state only under DATA_DIR (/data).

Standard library only. Env: PORT (8080), DATA_DIR (/data), SCAN_DAYS (7), WATCHER_TODAY (YYYY-MM-DD, tests),
WATCHER_FIXTURE (a JSON file of TED notices used instead of the network: tests only).
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import os
import re
import statistics
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUNDLE = json.loads((HERE / "rules_bundle.json").read_text(encoding="utf-8"))
RULES = {r["rule_id"]: r for r in BUNDLE["rules"]}
PLAYBOOK_STEPS = BUNDLE["playbook_steps"]
DATA = Path(os.environ.get("DATA_DIR", "/data"))
SCAN_DAYS = int(os.environ.get("SCAN_DAYS", "7"))
FIXTURE = os.environ.get("WATCHER_FIXTURE", "")
TED_API = "https://api.ted.europa.eu/v3/notices/search"
ALLOWED_HOSTS = {"api.ted.europa.eu"}  # the agent talks to nobody else
FIELDS = ["publication-number", "publication-date", "notice-type", "buyer-identifier", "buyer-name",
          "classification-cpv", "notice-title", "procedure-identifier", "procedure-type",
          "BT-142-LotResult", "BT-144-LotResult", "future-notice"]
CHAT_BUDGET_S = 22   # reply well inside Maritime's 30 s; a longer scan finishes in the background
SCAN_COOLDOWN_S = 60
DAY = dt.timedelta(days=1)
LAW_END = dt.date(2027, 6, 30)
CALL_TYPES = {"cn-standard", "cn-social"}
FOOTER = ("Prepared by Argmax pre-tender signals (argmax-tender-watch on Maritime): explicit backtested rules on "
          "public TED notices. A person reviews before any contact with the buyer. No personal contact data included.")
HUB_COLS = ["Deal name", "Deal stage", "Close date", "Amount", "Description", "Next step", "signal_id", "signal_rule",
            "signal_date", "signal_source_url", "tender_window_start", "tender_window_end", "buyer_y_tunnus",
            "signal_quote", "rule_track_record", "last_tender_url"]  # same columns as site/serve.py HUB_COLS
LOCK = threading.Lock()
SCAN = {"thread": None, "last_start": 0.0, "last_result": None}

# ---------------------------------------------------------------- time (Europe/Helsinki without tzdata)


def _last_sunday(year: int, month: int) -> dt.date:
    d = dt.date(year, month + 1, 1) - DAY if month < 12 else dt.date(year, 12, 31)
    return d - dt.timedelta(days=(d.weekday() + 1) % 7)


def now_hel() -> dt.datetime:
    """Fresh wall clock each call (Maritime snapshots processes: never cache the time). EU DST rule."""
    u = dt.datetime.now(dt.timezone.utc)
    start = dt.datetime.combine(_last_sunday(u.year, 3), dt.time(1), dt.timezone.utc)
    end = dt.datetime.combine(_last_sunday(u.year, 10), dt.time(1), dt.timezone.utc)
    return u.astimezone(dt.timezone(dt.timedelta(hours=3 if start <= u < end else 2)))


def today() -> dt.date:
    t = os.environ.get("WATCHER_TODAY")
    return dt.date.fromisoformat(t) if t else now_hel().date()


def stamp() -> str:
    return now_hel().isoformat(timespec="seconds")


def fmt_d(x) -> str:
    x = dt.date.fromisoformat(x) if isinstance(x, str) else x
    return f"{x.day}.{x.month}.{x.year}"

# ---------------------------------------------------------------- title matching
# Copy of scripts/backtest/title_retender.py (STOP, core_title, stems, jacc): the backtest's own definition.
# tests/watcher_smoke.py checks that the two stay identical.


STOP = {"hankin", "puitej", "kilpai", "sopimu", "osa", "lot", "ja", "och", "and", "the", "for", "of",
        "upphan", "ramavt", "procur", "framew", "dps", "dynaam", "hankki", "tarjou", "ilmoit"}


def core_title(t):
    if not t or " – " not in t:
        return None
    return t.split(" – ", 2)[-1]


CODE_PAREN = re.compile(r"\([^()]*\d[^()]*\)")  # parenthesised model / project codes, e.g. "(Artic X34)"
MIN_SHARED = 2  # content stems two titles must share


class Stems(frozenset):
    """A title's 6-letter stems plus the whole words they came from (for the one-stem case of jacc)."""
    def __new__(cls, st, words=()):
        o = super().__new__(cls, st)
        o.words = frozenset(words)
        return o

    def __reduce__(self):
        return (Stems, (frozenset(self), self.words))


def stems(t):
    """Codes and IDs are not content: parenthesised groups holding a digit, tokens holding a digit, and
    all-caps tokens in a title that also has lower case are dropped before stemming."""
    t = CODE_PAREN.sub(" ", t or "")
    mixed = any(ch.islower() for ch in t)
    words = []
    for tok in re.split(r"[\s,;:/]+", t):
        if any(ch.isdigit() for ch in tok):
            continue
        letters = re.sub(r"[^\w]|_", "", tok)
        if mixed and len(letters) >= 2 and letters.isupper():
            continue
        words += re.findall(r"[^\W\d_]+", tok.lower())
    words = [w for w in words if len(w) >= 3 and w[:6] not in STOP]
    return Stems({w[:6] for w in words}, words)


def jacc(a, b):
    """0 unless the titles share at least MIN_SHARED content stems (or have the very same stem set)."""
    if not a or not b:
        return 0.0
    k = len(a & b)
    if k < MIN_SHARED and not (a == b and getattr(a, "words", None) is not None and a.words == getattr(b, "words", None)):
        return 0.0  # fewer than 2 shared stems: only the very same words match (rakenne- vs rakennus- both stem 'rakenn')
    return k / len(a | b)

# ---------------------------------------------------------------- in-house register (bundled)
# Same name matching as scripts/inhouse/backtest_register.py (name_keys, ted_matches); a Y-tunnus match comes first.


def name_keys(name: str):
    n = re.sub(r"[^\wåäö\- ]", " ", name.lower()).split()
    if len(n) == 1:
        b = n[0]
        forms = {b, b + "n"}
        if b.endswith("nen"):
            forms |= {b[:-3] + "sten", b[:-3] + "sen"}
        if b.endswith("e"):
            forms.add(b + "en")
        if b.endswith("i"):
            forms.add(b[:-1] + "en")
        return "token", forms
    full = re.sub(r"\s+(oy|oyj|ab|oy ab|ky)$", "", " ".join(n))
    return "full", {full}


def name_matches(keys, ted_name: str) -> bool:
    kind, forms = keys
    tl = " ".join(re.sub(r"[^\wåäö\- ]", " ", (ted_name or "").lower()).split())
    if not tl:
        return False
    if kind == "token":
        return tl.split()[0] in forms
    return tl.startswith(next(iter(forms)))


def load_inhouse():
    rows = list(csv.DictReader((HERE / "inhouse_forward.csv").open(encoding="utf-8")))
    for r in rows:
        r["keys"] = name_keys(r["buyer"])
        r["prefixes"] = tuple(p for p in r["cpv_prefixes"].split(";") if p)
    return rows


INHOUSE = load_inhouse()

# ---------------------------------------------------------------- TED


def http_post_json(url: str, body: dict, timeout=40):
    host = urllib.parse.urlparse(url).hostname
    if host not in ALLOWED_HOSTS:
        raise PermissionError(f"refused: {host} is not an allowed host")
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json",
                                                                              "User-Agent": "argmax-tender-watch/1"})
    for i in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 and i < 3:
                time.sleep(3 * (i + 1))
                continue
            raise


def first_val(x):
    """TED returns multilingual fields as {"fin": [..]} or {"eng": ".."}: take eng, then fin, then any."""
    if isinstance(x, dict):
        x = x.get("eng") or x.get("fin") or next(iter(x.values()), None)
    if isinstance(x, list):
        x = x[0] if x else None
    return x


def slim(n: dict) -> dict:
    title = first_val(n.get("notice-title"))
    cpvs = list(dict.fromkeys(c for c in (n.get("classification-cpv") or []) if c))
    return {
        "pubno": n.get("publication-number"), "date": (n.get("publication-date") or "")[:10],
        "type": n.get("notice-type") or "", "buyers": list(dict.fromkeys(n.get("buyer-identifier") or [])),
        "buyer_name": first_val(n.get("buyer-name")) or "", "cpvs": cpvs, "main": cpvs[0] if cpvs else "",
        "full_title": title or "", "title": core_title(title) or "", "proc_type": n.get("procedure-type") or "",
        "proc_id": first_val(n.get("procedure-identifier")) or "",
        "lot_results": list(n.get("BT-142-LotResult") or []), "no_winner_reasons": sorted(set(n.get("BT-144-LotResult") or [])),
        "stated": (first_val(n.get("future-notice")) or "")[:10],  # BT-127 estimated call date (pin-stated-date)
    }


def fetch_recent(days: int, t: dt.date) -> tuple[list[dict], dict]:
    return fetch_range(t - dt.timedelta(days=days), t)


def fetch_range(since: dt.date, until: dt.date) -> tuple[list[dict], dict]:
    """Finnish TED notices published since..until (both inclusive), all types, slimmed."""
    q = f"buyer-country=FIN AND publication-date>={since:%Y%m%d} AND publication-date<{until + DAY:%Y%m%d}"
    meta = {"query": q, "pages": 0, "total": None, "source": "fixture" if FIXTURE else TED_API}
    if FIXTURE:
        raw = json.loads(Path(FIXTURE).read_text(encoding="utf-8"))
        rows = [slim(n) for n in raw]
        rows = [r for r in rows if since.isoformat() <= r["date"] <= until.isoformat()]
        meta["total"] = len(rows)
        return rows, meta
    out, token = [], None
    while True:
        body = {"query": q, "fields": FIELDS, "limit": 250, "paginationMode": "ITERATION"}
        if token:
            body["iterationNextToken"] = token
        res = http_post_json(TED_API, body)
        meta["pages"] += 1
        meta["total"] = res.get("totalNoticeCount")
        out += [slim(n) for n in res.get("notices", [])]
        token = res.get("iterationNextToken")
        if not token or not res.get("notices") or meta["pages"] >= 40:
            break
        time.sleep(1.1)  # TED allows about 1 request per second
    return [r for r in out if r["pubno"] and r["date"]], meta

# ---------------------------------------------------------------- rules


def track_record(rule: dict) -> str:
    b = rule.get("backtest") or {}
    if not b.get("n"):
        return ""
    s = f"{b['hits']} / {b['n']} vs {b['control_mean']:.1f} by chance ({b['lift']:.2f}×)"
    if b.get("median_lead_days") is not None:
        s += f" · median lead {round(b['median_lead_days'])} d"
    return s


def priority(rule: dict):
    """As pipeline/flags.py priority(): in-house, then held-out search rules, then the rest by lift; pin-stated-date
    before pin-to-cn on the same PIN (its timing, the stated date, is the tested one)."""
    rid, lift = rule["rule_id"], (rule.get("backtest") or {}).get("lift") or 0
    return (0 if rid.startswith("inhouse") else 1 if rid.startswith("search-") else 2,
            0 if rid == "pin-stated-date" else 1, -lift, rid)


def fires(rule: dict, n: dict) -> bool:
    w = rule.get("watch") or {}
    s = w.get("signal") or {}
    if not s or rule["rule_id"].startswith("inhouse"):
        return False
    types = s.get("notice_types")
    tl = n["title"].lower().lstrip()
    if rule["rule_id"] == "rerun-failed":
        if n["type"] not in types or n["proc_type"] not in s["procedure_types"] or not n["title"]:
            return False
        return s["lot_result"] in n["lot_results"] or tl.startswith(tuple(s["or_title_starts"]))
    if s.get("title_starts"):
        return bool(n["title"]) and tl.startswith(tuple(s["title_starts"]))
    if types != "any" and n["type"] not in types:
        return False
    if not n["title"]:
        return False  # the backtests use only notices with a real eForms title
    if s.get("cpv_prefix") and not any(c.startswith(tuple(s["cpv_prefix"])) for c in n["cpvs"]):
        return False
    if s.get("stated_min_ahead") is not None:  # pin-stated-date: the PIN states a call date S >= PIN + 61 d
        try:
            st_ = dt.date.fromisoformat(n.get("stated") or "")
        except ValueError:
            return False
        return st_ >= dt.date.fromisoformat(n["date"]) + s["stated_min_ahead"] * DAY
    return True


def inhouse_hits(n: dict) -> list[dict]:
    types = RULES.get("inhouse-law-transition", {}).get("watch", {}).get("signal", {}).get("notice_types", [])
    if n["type"] not in types:
        return []
    out = []
    for r in INHOUSE:
        by_id = bool(r["buyer_id"]) and r["buyer_id"] in n["buyers"]
        by_name = not r["buyer_id"] and name_matches(r["keys"], n["buyer_name"])
        if (by_id or by_name) and r["prefixes"] and any(c.startswith(r["prefixes"]) for c in n["cpvs"]):
            out.append({**{k: v for k, v in r.items() if k not in ("keys", "prefixes")},
                        "matched_by": "Y-tunnus" if by_id else "name (as the register backtest)"})
    return out


def cond_median(leads, elapsed):
    later = [x for x in leads if x > elapsed]
    return statistics.median(later) if later else None

# ---------------------------------------------------------------- playbook (pipeline/flags.py STEPS_BY_KIND, due())


REQ = "Request the current contract, award decision and comparison table"
ALERT = "Set a Hilma alert on this buyer and check its procurement plan"
PINW = "Watch for the market consultation or PIN and register when it opens"
RFI = "Answer the RFI or comment on the draft documents"
REFS = "Line up references and partners"
BID = "Bid / no-bid when the call is published"
INHOUSE_STEP = "Check this contract in the State Treasury in-house list"
STEPS_BY_KIND = {
    "pin": [RFI, REFS, BID], "rerun": [ALERT, REQ, REFS, BID], "cancellation": [ALERT, REFS, BID],
    "register": [INHOUSE_STEP, ALERT, PINW, RFI, REFS, BID], "register_pin": [INHOUSE_STEP, RFI, REFS, BID],
    "register_call": [INHOUSE_STEP, REFS, BID],
}


def due(step: str, s: dt.date, e: dt.date) -> dt.date:
    if step in (REQ, ALERT, INHOUSE_STEP):
        x = s + 14 * DAY
    else:
        x = {PINW: e - 113 * DAY, RFI: e - 60 * DAY, REFS: e - 45 * DAY, BID: e}[step]
    return min(max(x, s + DAY), e) if e > s else e


def playbook(kind: str, s: dt.date, e: dt.date) -> list[dict]:
    out, last = [], min(s + DAY, e)
    for x in STEPS_BY_KIND[kind]:
        last = max(due(x, s, e), last)
        out.append({"step": x, "due": last.isoformat(), "legal_basis": PLAYBOOK_STEPS.get(x, "")})
    return out

# ---------------------------------------------------------------- flags


def tender_url(pubno: str) -> str:
    return f"https://ted.europa.eu/en/notice/-/detail/{pubno}"


def make_flag(rule: dict, n: dict, t: dt.date, also: list[str]) -> dict | None:
    w = rule["watch"]
    pub = dt.date.fromisoformat(n["date"])
    a, b = w["window"]
    anchor = dt.date.fromisoformat(n["stated"]) if w.get("anchor") == "stated date" else pub
    lo, hi = anchor + a * DAY, anchor + b * DAY
    if hi < t:
        return None
    elapsed = (t - pub).days
    leads = w.get("leads") or []
    if w.get("anchor") == "stated date":
        e = anchor
        exp = (f"= the call date the PIN states (BT-127), {fmt_d(anchor)}; tested window ±60 d around it "
               f"({rule['backtest'].get('evidence_path', '')}).")
    elif rule["rule_id"].startswith("search-"):
        later = [x for x in leads if pub + round(x) * DAY >= t]
        if not later:
            return None
        e = min(max(pub + round(statistics.median(later)) * DAY, lo, t), hi)
        exp = (f"≈ notice + {(e - pub).days} d: the median of the rule's {len(later)} held-out hits (of {len(leads)}) "
               "that would still lie ahead (evidence/rule-search-2026-11-28/final_cases.json).")
    else:
        m = cond_median(leads, elapsed)
        if m is None:
            return None
        e = max(pub + round(m) * DAY, t)
        n_later = sum(1 for x in leads if x > elapsed)
        exp = (f"≈ notice + {round(m)} d: the median lead of the {n_later} past hits (of {len(leads)}) that came later "
               f"than {elapsed} d after their signal ({rule['backtest'].get('evidence_path', '')}).")
    rid = rule["rule_id"]
    if rid == "rerun-failed":
        kesk = n["title"].lower().lstrip().startswith(("keskeytysilmoitus", "keskeytetty"))
        what = "lot closed with no winner" + (f" ({', '.join(n['no_winner_reasons'])})" if n["no_winner_reasons"] else "")
        st = "ted_award_notice"
        sig_title = f"Discontinuation notice {n['pubno']}" if kesk else f"Award notice {n['pubno']}: {what}"
        basis = (f"Notice {n['pubno']}, public {fmt_d(pub)}, discontinues the procedure." if kesk else
                 f"Award notice {n['pubno']}, public {fmt_d(pub)}, states a lot closed with no winner.")
    elif rid == "miner-rerun":
        st, sig_title = "ted_call_or_cancellation", f"Cancellation notice {n['pubno']}: '{n['title']}'"
        basis = f"Cancellation notice {n['pubno']}, public {fmt_d(pub)}, ends the procedure '{n['title']}' without a contract."
    else:
        st = "ted_prior_information"
        label = "Market consultation" if n["type"] == "pmc" else "Prior information notice"
        sig_title = f"{label} {n['pubno']}" + (f" (CPV {n['main']})" if rid.startswith("search-") else "")
        basis = f"{label} {n['pubno']}, public {fmt_d(pub)}" + \
                (f", CPV {n['main']}." if rid.startswith("search-") else ", announces this purchase.")
    return base_flag(rule, n, t, sig_title, st, basis, e, lo, hi, exp, w["kind"], also)


def base_flag(rule, n, t, sig_title, source_type, basis, e, lo, hi, exp, kind, also, extra=None):
    pub = dt.date.fromisoformat(n["date"])
    return {
        "flag_id": f"{rule['rule_id']}:{n['pubno']}", "rule_id": rule["rule_id"], "rule_name": rule["name"],
        "buyer": n["buyer_name"], "buyer_id": n["buyers"][0] if n["buyers"] else None, "buyer_ids": n["buyers"],
        "what": n["title"] or n["full_title"],
        "signal": {"date": n["date"], "source_type": source_type, "source_url": tender_url(n["pubno"]),
                   "title": sig_title, "quote": None, "quote_verified": None},
        "basis": basis, "expected_date": e.isoformat(), "window_start": lo.isoformat(), "window_end": hi.isoformat(),
        "value_eur": None, "past_case_ids": [], "playbook": playbook(kind, pub, e),
        "crm": {"status": "none", "stage": None, "deal_url": None, "error": None, "pushed_at": None},
        "computed_at": t.isoformat(), "tier": "proven", "expected_basis": exp.strip(),
        # watcher extras
        "rule_in_words": rule["logic"], "track_record": track_record(rule), "also_fires": also,
        "signal_cpvs": n["cpvs"][:8], "signal_proc_id": n["proc_id"], "signal_stems": sorted(stems(n["title"] or "")),
        "signal_words": sorted(stems(n["title"] or "").words),
        "status": "open", "found_at": stamp(), "outcome": None, **(extra or {}),
    }


def inhouse_flag(n: dict, hits: list[dict], t: dt.date, also: list[str]) -> dict:
    rule = RULES["inhouse-law-transition"]
    pub = dt.date.fromisoformat(n["date"])
    h = sorted(hits, key=lambda r: (r["target_date"] or "9999"))[0]
    target = dt.date.fromisoformat(h["target_date"]) if h["target_date"] else LAW_END
    label = {"pmc": "market consultation", "veat": "direct award (VEAT)"}.get(n["type"], "prior information notice" if
                                                                          n["type"].startswith("pin") else "call for tenders")
    reg = (f"the State Treasury in-house register lists {h['buyer']} buying {h['service_class']} from "
           f"{h['providers'] or 'an in-house company'} (target {fmt_d(target)})" if h["source"] == "register" else
           f"{h['buyer']} bought this service as a transition ({h['trigger']}, {h['signal_ref']} of {fmt_d(h['signal_date'])})")
    lead = n["buyers"][0] if n["buyers"] else None
    co = (f" (as a co-buyer of a joint procurement led by {n['buyer_name']})"
          if h["buyer_id"] and lead and h["buyer_id"] != lead else "")
    basis = f"Register buyer {h['buyer']}{co} just published a {label}: {n['pubno']}, public {fmt_d(pub)}; {reg}."
    if n["type"] in CALL_TYPES:
        e = lo = hi = pub
        kind, status = "register_call", "call_published"
        exp = ("A call by a register buyer in the register service's CPV: the rule's predicted event (its backtest "
               "counts exactly this). Not checked: whether this call replaces the in-house contract. Bid / no-bid now.")
    elif n["type"] == "veat":
        lo, hi = pub + DAY, max(target, pub + DAY)
        e = max(hi, t)
        kind, status = "register", "open"
        exp = (f"The register's target date ({fmt_d(target)}): the call must come before it; a transition direct "
               "award states no end, so no earlier date is claimed.")
    else:
        # A PIN / market consultation by a register buyer: time the call as pin-to-cn does (median lead of its past
        # hits), never later than the register's target date.
        lo, hi = pub + DAY, max(target, pub + DAY)
        leads = ((RULES.get("pin-to-cn") or {}).get("watch") or {}).get("leads") or []
        m = cond_median(leads, (t - pub).days)
        e = min(max(pub + round(m) * DAY, t), hi) if m is not None else max(hi, t)
        kind, status = "register_pin", "open"
        exp = (f"≈ notice + {(e - pub).days} d: the median lead of past PIN -> call hits (pin-to-cn, "
               f"evidence/backtest-pin-to-cn-2026-11-28/results.json); the register's target date ({fmt_d(target)}) "
               "is the latest the call can come.")
    f = base_flag(rule, n, t, f"Register buyer {h['buyer']}: {label} {n['pubno']}", "ted_prior_information"
                  if kind == "register_pin" else "ted_call_or_cancellation", basis, e, lo, hi, exp, kind, also,
                  extra={"register": [{k: r[k] for k in ("buyer", "buyer_id", "service_class", "cpv_prefixes", "providers",
                                                         "target_date", "value_eur", "matched_by", "source", "signal_url")}
                                      for r in hits]})
    f["status"] = status
    if h["buyer_id"]:
        f["buyer_id"] = h["buyer_id"]
    if status == "call_published":
        f["outcome"] = {"result": "register_call", "call": n["pubno"], "call_url": tender_url(n["pubno"]),
                        "date": n["date"], "note": "a register buyer's call in the register service's CPV"}
    if h.get("value_eur") not in (None, "", "0"):
        f["value_eur"] = float(h["value_eur"])
    return f


def evaluate(n: dict, t: dt.date) -> dict | None:
    """All rules that fire on notice n; keep the strongest (one flag per notice, as pipeline/flags.py)."""
    cands = [r for r in RULES.values() if fires(r, n)]
    ih = inhouse_hits(n)
    ids = ([r["rule_id"] for r in sorted(cands, key=priority)])
    if ih:
        return inhouse_flag(n, ih, t, ids)
    for r in sorted(cands, key=priority):
        f = make_flag(r, n, t, [x for x in ids if x != r["rule_id"]])
        if f:
            return f
    return None


def closes(f: dict, n: dict) -> bool:
    """Has the predicted call arrived? Same match as the rule's backtest target."""
    if n["type"] not in CALL_TYPES or not set(f["buyer_ids"]) & set(n["buyers"]):
        return False
    if not (f["signal"]["date"] < n["date"] and f["window_start"] <= n["date"] <= f["window_end"]):
        return False
    if n["pubno"] == f["flag_id"].split(":", 1)[1]:
        return False
    rule = RULES.get(f["rule_id"], {})
    tgt = (rule.get("watch") or {}).get("target") or {}
    if f["rule_id"].startswith("inhouse"):
        pref = tuple(p for r in f.get("register", []) for p in (r.get("cpv_prefixes") or "").split(";") if p) or \
            tuple(c[:3] for c in f["signal_cpvs"])
        if not pref or not any(c.startswith(pref) for c in n["cpvs"]):
            return False
        return jacc(Stems(f["signal_stems"], f.get("signal_words", ())), stems(n["title"] or "")) >= 0.5  # the PIN's own purchase (pin-to-cn match)
    if tgt.get("other_procedure") and f.get("signal_proc_id") and n["proc_id"] == f["signal_proc_id"]:
        return False
    sd = tgt.get("same_cpv_digits")
    if sd and (not n["main"] or not f["signal_cpvs"] or n["main"][:sd] != f["signal_cpvs"][0][:sd]):
        return False
    return jacc(Stems(f["signal_stems"], f.get("signal_words", ())), stems(n["title"] or "")) >= tgt.get("title_sim_min", 0.5)

# ---------------------------------------------------------------- state under DATA_DIR


def state_path() -> Path:
    return DATA / "state.json"


def load_state() -> dict:
    p = state_path()
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            p.rename(p.with_suffix(f".bad-{int(time.time())}"))
    return {"flags": {}, "scans": [], "created_at": stamp()}


def write_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def day_file(d: str) -> Path:
    return DATA / "flags" / f"{d}.json"


def hub_row(f: dict) -> list[str]:
    nxt = next((s for s in f["playbook"] if s["due"] >= f["computed_at"]), None)
    desc = f"{f['basis']} {f['rule_in_words']}"
    row = [f"{f['buyer']} · {f['what']}"[:120], "Signal", f["expected_date"],
           "" if f.get("value_eur") is None else f"{f['value_eur']:.0f}", f"{desc} {FOOTER}",
           f"{nxt['step']} by {fmt_d(nxt['due'])}" if nxt else "", f["flag_id"], f["rule_name"], f["signal"]["date"],
           f["signal"]["source_url"], f["window_start"], f["window_end"], f.get("buyer_id") or "", "",
           f["track_record"], ""]
    for v in row:  # no personal data in a CRM file (brief section 10)
        if re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", v):
            raise ValueError("refused: a field looks like an e-mail address")
    return row


def write_hub_csv(path: Path, flags: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(HUB_COLS)
    for f in flags:
        w.writerow(hub_row(f))
    path.write_bytes(buf.getvalue().encode("utf-8-sig"))  # bytes: no newline translation (csv ends rows with CRLF)


def run_scan(days: int | None = None) -> dict:
    days = max(1, min(int(days or SCAN_DAYS), 31))
    t = today()
    with LOCK:
        started = stamp()
        try:
            notices, meta = fetch_recent(days, t)
        except Exception as e:  # noqa: BLE001  (network or API error: report, change nothing)
            res = {"ok": False, "started": started, "error": f"{type(e).__name__}: {e}"[:300]}
            st = load_state()
            st["scans"] = (st["scans"] + [res])[-60:]
            write_json(state_path(), st)
            return res
        st = load_state()
        new, closed = [], []
        keys = {dup_key(f) for f in st["flags"].values()}
        for n in sorted(notices, key=lambda n: n["date"]):
            # 1) does this notice close an open flag (the predicted call arrived)?
            for f in st["flags"].values():
                if f["status"] == "open" and closes(f, n):
                    f["status"] = "call_arrived"
                    f["outcome"] = {"result": "hit", "call": n["pubno"], "call_url": tender_url(n["pubno"]),
                                    "date": n["date"], "lead_days": (dt.date.fromisoformat(n["date"]) -
                                                                     dt.date.fromisoformat(f["signal"]["date"])).days,
                                    "title": n["title"], "seen_at": stamp()}
                    closed.append(f["flag_id"])
            # 2) is it a new signal?
            f = evaluate(n, t)
            if f and f["flag_id"] not in st["flags"] and dup_key(f) not in keys:
                st["flags"][f["flag_id"]] = f
                keys.add(dup_key(f))
                new.append(f["flag_id"])
        expired = []
        for f in st["flags"].values():
            if f["status"] == "open" and f["window_end"] < t.isoformat():
                f["status"] = "window_closed"
                f["outcome"] = {"result": "miss", "note": "no matching call seen on TED inside the window"}
                expired.append(f["flag_id"])
        res = {"ok": True, "started": started, "finished": stamp(), "today": t.isoformat(), "days": days,
               "query": meta["query"], "source": meta["source"], "ted_total": meta["total"], "pages": meta["pages"],
               "notices": len(notices), "new_flags": new, "calls_arrived": closed, "windows_closed": expired,
               "by_rule": count_by(new, st)}
        st["scans"] = (st["scans"] + [res])[-60:]
        write_json(state_path(), st)
        df = day_file(t.isoformat())
        day = json.loads(df.read_text(encoding="utf-8")) if df.exists() else {"date": t.isoformat(), "new_flags": [],
                                                                              "calls_arrived": [], "scans": []}
        day["new_flags"] += [st["flags"][i] for i in new]
        day["calls_arrived"] += [st["flags"][i] for i in closed]
        day["scans"].append({k: v for k, v in res.items() if k not in ("new_flags", "calls_arrived", "windows_closed")})
        write_json(df, day)
        write_hub_csv(DATA / "hubspot" / f"new_flags_{t.isoformat()}.csv", day["new_flags"])
        write_hub_csv(DATA / "hubspot" / "open_flags.csv", [f for f in st["flags"].values() if f["status"] == "open"])
        return res


def count_by(ids, st):
    c = {}
    for i in ids:
        r = st["flags"][i]["rule_id"]
        c[r] = c.get(r, 0) + 1
    return c


def scan_in_background(days=None) -> tuple[dict | None, bool]:
    """Start a scan; wait up to CHAT_BUDGET_S. Returns (result or None, started_now)."""
    th = SCAN["thread"]
    if th and th.is_alive():
        th.join(CHAT_BUDGET_S)
        return (SCAN["last_result"] if not th.is_alive() else None), False
    if time.time() - SCAN["last_start"] < SCAN_COOLDOWN_S and SCAN["last_result"]:
        return SCAN["last_result"], False

    def job():
        SCAN["last_result"] = run_scan(days)

    SCAN["last_start"] = time.time()
    th = threading.Thread(target=job, daemon=True)
    SCAN["thread"] = th
    th.start()
    th.join(CHAT_BUDGET_S)
    return (SCAN["last_result"] if not th.is_alive() else None), True


def dup_key(f: dict):
    """Repeated notices of one procedure (same rule, buyers and title) give one flag, the earliest (as rerun.py)."""
    return (f["rule_id"], tuple(sorted(f["buyer_ids"])), (f["what"] or "").lower().strip())

# ---------------------------------------------------------------- replay: the same rules, day by day, on past notices
# For each TED publication day D in [from, to], the rules see only notices published up to D: they read the signal
# notice itself with today = D, exactly as the daily scan does. Each flag is then graded with the notices published
# after D up to the day of the replay: hit (the rule's predicted call arrived, closes()), missed (window ended without
# one), open. Notices are fetched once, week by week, and cached under DATA_DIR/replay/cache (a rerun resumes).

REPLAY_DEFAULT = ("2026-09-01", "2026-11-27")
REPLAY = {"thread": None, "progress": {}, "result": None}
RLOCK = threading.Lock()


def replay_dir() -> Path:
    return DATA / "replay"


def week_chunks(a: dt.date, b: dt.date):
    out, x = [], a
    while x <= b:
        y = min(x + 6 * DAY, b)
        out.append((x, y))
        x = y + DAY
    return out


def replay_notices(a: dt.date, horizon: dt.date, progress: dict) -> list[dict]:
    cache = replay_dir() / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    chunks = week_chunks(a, horizon)
    progress.update({"weeks": len(chunks), "weeks_done": 0, "pages": 0})
    seen, out = set(), []
    for x, y in chunks:
        fp = cache / f"{x}_{y}.json"
        got = json.loads(fp.read_text(encoding="utf-8")) if fp.exists() else None
        if not got or got.get("fetched_on", "") <= y.isoformat():  # refetch a week fetched before it had ended
            rows, meta = fetch_range(x, y)
            got = {"fetched_on": today().isoformat(), "fetched_at": stamp(), "query": meta["query"],
                   "source": meta["source"], "total": meta["total"], "notices": rows}
            write_json(fp, got)
            progress["pages"] += meta["pages"]
            if not FIXTURE:
                time.sleep(1.1)  # <= 1 request per second, also between weeks
        progress["weeks_done"] += 1
        for n in got["notices"]:
            if n["pubno"] not in seen:
                seen.add(n["pubno"])
                out.append(n)
    return sorted(out, key=lambda n: (n["date"], n["pubno"]))


def overlap_text(rule: dict, a: str, b: str) -> str:
    p = (rule.get("watch") or {}).get("backtest_signals")
    if not p:
        return "backtest period unknown"
    s, e = p[0], p[1]
    word = "overlaps backtest" if s <= b and a <= e else "outside backtest"
    return f"{word} (backtest signals {s}..{e})"


def run_replay(a: str, b: str, progress: dict) -> dict:
    horizon = today()
    progress.update({"from": a, "to": b, "horizon": horizon.isoformat(), "started": stamp(), "phase": "fetch"})
    notices = replay_notices(dt.date.fromisoformat(a), horizon, progress)
    progress["phase"] = "evaluate"
    calls = {}
    for n in notices:
        if n["type"] in CALL_TYPES:
            for bid in n["buyers"]:
                calls.setdefault(bid, []).append(n)
    flags, keys = [], set()
    days = sorted({n["date"] for n in notices if a <= n["date"] <= b})
    for n in notices:
        if not (a <= n["date"] <= b):
            continue
        d = dt.date.fromisoformat(n["date"])  # replay day D: the rules see this notice with today = D
        f = evaluate(n, d)
        if not f or dup_key(f) in keys:
            continue
        keys.add(dup_key(f))
        f.pop("found_at", None)
        if f["status"] == "call_published":
            f["grade"] = "register_call"
        else:
            cands = sorted({c["pubno"]: c for bid in f["buyer_ids"] for c in calls.get(bid, [])
                            if f["signal"]["date"] < c["date"] <= horizon.isoformat()}.values(),
                           key=lambda c: (c["date"], c["pubno"]))
            hit = next((c for c in cands if closes(f, c)), None)
            if hit:
                f["grade"] = "hit"
                f["outcome"] = {"result": "hit", "call": hit["pubno"], "call_url": tender_url(hit["pubno"]),
                                "date": hit["date"], "title": hit["title"],
                                "lead_days": (dt.date.fromisoformat(hit["date"]) - d).days}
            elif f["window_end"] < horizon.isoformat():
                f["grade"] = "missed"
            else:
                f["grade"] = "open"
        flags.append(f)
    summary = replay_summary(flags, a, b, horizon, len(notices), len(days))
    res = {"ok": True, "from": a, "to": b, "horizon": horizon.isoformat(), "finished": stamp(),
           "notices": len(notices), "publication_days": len(days), "summary": summary,
           "method": "Each publication day D uses only notices published up to D (the rules read the signal notice, "
                     "today = D); grades use notices published after D up to the horizon. Same code as the daily "
                     "scan (evaluate, closes). Repeated notices of one procedure give one flag.",
           "flags": flags}
    write_json(replay_dir() / f"replay_{a}_{b}.json", res)
    write_json(replay_dir() / "latest.json", {k: v for k, v in res.items() if k != "flags"})
    progress["phase"] = "done"
    return res


def replay_summary(flags, a, b, horizon, n_notices, n_days) -> dict:
    per = {}
    for f in flags:
        r = per.setdefault(f["rule_id"], {"flags": 0, "hit": 0, "missed": 0, "open": 0, "register_call": 0, "leads": [],
                                          "matured": 0, "matured_hits": 0})
        r["flags"] += 1
        r[f["grade"]] += 1
        if f["grade"] != "register_call" and f["window_end"] < horizon.isoformat():  # whole window observed
            r["matured"] += 1
            r["matured_hits"] += f["grade"] == "hit"
        if f["grade"] == "hit":
            r["leads"].append(f["outcome"]["lead_days"])
    rules = {}
    for rid in sorted(per, key=lambda x: priority(RULES.get(x, {"rule_id": x}))):
        r, rule = per[rid], RULES.get(rid, {})
        bt = rule.get("backtest") or {}
        closed = r["hit"] + r["missed"]
        rules[rid] = {
            "name": rule.get("name", rid), "flags": r["flags"], "hits": r["hit"], "missed": r["missed"],
            "open": r["open"], "register_calls": r["register_call"],
            "hit_share_of_closed": round(r["hit"] / closed, 4) if closed else None,
            "matured": r["matured"], "matured_hits": r["matured_hits"],
            "hit_share_of_matured": round(r["matured_hits"] / r["matured"], 4) if r["matured"] else None,
            "median_lead_days_of_hits": statistics.median(r["leads"]) if r["leads"] else None,
            "backtest_hit_share": round(bt["hits"] / bt["n"], 4) if bt.get("n") else None,
            "backtest_chance_share": round(bt["control_mean"] / bt["n"], 4) if bt.get("n") else None,
            "window": (rule.get("watch") or {}).get("window"), "overlap": overlap_text(rule, a, b),
        }
    hits = [f for f in flags if f["grade"] == "hit"]
    best, per_rule = [], {}
    for f in sorted(hits, key=lambda f: (-f["outcome"]["lead_days"], f["flag_id"])):
        if per_rule.get(f["rule_id"], 0) < 2:
            per_rule[f["rule_id"]] = per_rule.get(f["rule_id"], 0) + 1
            best.append({"rule_id": f["rule_id"], "buyer": f["buyer"], "what": f["what"][:90],
                         "signal": f["signal"]["source_url"], "signal_date": f["signal"]["date"],
                         "call": f["outcome"]["call_url"], "call_date": f["outcome"]["date"],
                         "call_title": (f["outcome"]["title"] or "")[:90], "lead_days": f["outcome"]["lead_days"]})
        if len(best) == 5:
            break
    return {"from": a, "to": b, "horizon": horizon.isoformat(), "notices": n_notices, "publication_days": n_days,
            "flags": len(flags), "rules": rules, "best_hits": best}


def replay_in_background(a: str, b: str):
    """Start or join the replay worker; wait up to CHAT_BUDGET_S. Returns (result or None, progress)."""
    with RLOCK:
        th = REPLAY["thread"]
        if not (th and th.is_alive()):
            prog = {}
            REPLAY["progress"] = prog

            def job():
                try:
                    REPLAY["result"] = run_replay(a, b, prog)
                except Exception as e:  # noqa: BLE001  (TED error: report; cached weeks are kept, a rerun resumes)
                    REPLAY["result"] = {"ok": False, "from": a, "to": b, "error": f"{type(e).__name__}: {e}"[:300]}

            REPLAY["result"] = None
            th = threading.Thread(target=job, daemon=True)
            REPLAY["thread"] = th
            th.start()
    th.join(CHAT_BUDGET_S)
    return (REPLAY["result"] if not th.is_alive() else None), REPLAY["progress"]


def load_replay_summary():
    fp = replay_dir() / "latest.json"
    return json.loads(fp.read_text(encoding="utf-8")) if fp.exists() else None


def pct(x):
    return "n/a" if x is None else f"{x * 100:.1f} %"


def replay_status_text(res: dict) -> str:
    s = res["summary"]
    out = [f"Replay {fmt_d(s['from'])} .. {fmt_d(s['to'])}: {s['publication_days']} TED publication days, "
           f"{s['notices']} Finnish notices fetched (to {fmt_d(s['horizon'])}), {s['flags']} flags. Each day saw only "
           "notices published up to that day; grades use the notices after it up to the horizon.",
           "Per rule: flags · hits · missed · open · hit share of closed (hits / (hits + missed)) · median lead of hits"]
    for rid, r in s["rules"].items():
        med = r["median_lead_days_of_hits"]
        line = (f"- {rid}: {r['flags']} flags · {r['hits']} hits · {r['missed']} missed · {r['open']} open · "
                f"{pct(r['hit_share_of_closed'])} of closed · median lead {'n/a' if med is None else str(round(med)) + ' d'}")
        if r["register_calls"]:
            line += f" · {r['register_calls']} register-buyer calls (the rule's own event, not graded)"
        win = f"+{r['window'][0]}..+{r['window'][1]} d" if r["window"] else "to the register target date"
        line += (f"\n  matured (whole window observed): {r['matured']} flags, {r['matured_hits']} hits = "
                 f"{pct(r['hit_share_of_matured'])} · backtest: {pct(r['backtest_hit_share'])} hit vs "
                 f"{pct(r['backtest_chance_share'])} random-date control · window {win} · {r['overlap']}")
        out.append(line)
    if s["best_hits"]:
        out.append("Best hits (longest lead, at most 2 per rule):")
        for i, h in enumerate(s["best_hits"], 1):
            out.append(f"{i}. {h['buyer']}: {h['what']}\n   signal {h['signal']} ({fmt_d(h['signal_date'])}) -> call "
                       f"{h['call']} ({fmt_d(h['call_date'])}), {h['lead_days']} d [{h['rule_id']}]")
    out.append("Read with care: 'hit share of closed' counts early hits of flags whose window is still open but none of "
               "their misses, so it is biased upward; the unbiased figure is the share of matured flags (whole window "
               "observed), comparable with the backtest's hit share. 'Open' is not a miss. The replay has no "
               "random-date control of its own; compare with the backtest's control share.")
    return "\n".join(out)


def reply_replay(msg: str) -> str:
    if re.search(r"replay\s+json", msg):
        r = load_replay_summary()
        return json.dumps(r["summary"], ensure_ascii=False) if r else "No replay yet."
    if re.search(r"replay\s+status", msg):
        th = REPLAY["thread"]
        if th and th.is_alive():
            return f"Replay running: {json.dumps(REPLAY['progress'], ensure_ascii=False)}"
        r = load_replay_summary()
        if r:
            return replay_status_text(r)
        return "No replay yet. Send 'replay' (default 2026-09-01 .. 2026-11-27) or 'replay <from> <to>'."
    ds = re.findall(r"\d{4}-\d{2}-\d{2}", msg)
    a, b = (ds + list(REPLAY_DEFAULT)[len(ds):])[:2]
    try:
        da, db = dt.date.fromisoformat(a), dt.date.fromisoformat(b)
    except ValueError:
        return "Dates as YYYY-MM-DD: 'replay 2026-09-01 2026-11-27'."
    if not (da <= db <= today()) or (db - da).days > 200:
        return f"Range must be from <= to <= today ({today()}) and at most 200 days."
    res, prog = replay_in_background(a, b)
    if res is None:
        return (f"Replay {a} .. {b} running: {prog.get('phase', 'start')}, week {prog.get('weeks_done', 0)} of "
                f"{prog.get('weeks', '?')} fetched (TED, <= 1 request per second; cached, so it resumes). "
                "Send 'replay status' in a minute.")
    if not res.get("ok"):
        return f"Replay failed: {res.get('error')}. Cached weeks are kept; send 'replay' again to resume."
    return replay_status_text(res)


# ---------------------------------------------------------------- chat replies (plain text, no LLM)


def flag_lines(f: dict, i: int | None = None) -> str:
    head = f"{i}. " if i is not None else ""
    lines = [f"{head}{f['buyer']} ({f.get('buyer_id') or 'no Y-tunnus'}): {f['what'][:110]}",
             f"   Rule: {f['rule_name']} [{f['rule_id']}] · track record {f['track_record'] or 'register rule'}",
             f"   Why: {f['basis']}",
             f"   Signal: {f['signal']['source_url']} ({fmt_d(f['signal']['date'])})"]
    if f["status"] == "call_published":
        lines.append("   Call is out now: bid / no-bid.")
    else:
        lines.append(f"   Expect the call: {fmt_d(f['expected_date'])} (window {fmt_d(f['window_start'])} .. "
                     f"{fmt_d(f['window_end'])}). {f['expected_basis']}")
    nxt = next((s for s in f["playbook"] if s["due"] >= today().isoformat()), None)
    if nxt:
        lines.append(f"   Next step: {nxt['step']} by {fmt_d(nxt['due'])}")
    if f.get("also_fires"):
        lines.append(f"   Also fires: {', '.join(f['also_fires'])}")
    return "\n".join(lines)


def reply_today() -> str:
    t = today().isoformat()
    df = day_file(t)
    if not df.exists():
        days = sorted((DATA / "flags").glob("*.json")) if (DATA / "flags").exists() else []
        if not days:
            return "No scan yet. Send 'scan' to read the last 7 days of Finnish TED notices now."
        df = days[-1]
    day = json.loads(df.read_text(encoding="utf-8"))
    st = load_state()
    fl = [st["flags"].get(f["flag_id"], f) for f in day["new_flags"]]
    by = {}
    for f in sorted(fl, key=lambda f: (f["status"] != "open", f["expected_date"])):
        by.setdefault(f["rule_id"], []).append(f)
    order = sorted(by, key=lambda r: priority(RULES.get(r, {"rule_id": r})))
    pick = []
    while len(pick) < min(12, len(fl)):
        for r in order:
            if by[r] and len(pick) < 12:
                pick.append(by[r].pop(0))
    counts = ", ".join(f"{r} {sum(1 for f in fl if f['rule_id'] == r)}" for r in order)
    out = [f"New flags {fmt_d(day['date'])}: {len(fl)} ({counts}). Explicit rules that beat chance; Finnish TED notices."]
    for i, f in enumerate(pick, 1):
        out.append(flag_lines(f, i))
    if len(fl) > len(pick):
        out.append(f"... and {len(fl) - len(pick)} more: 'open' lists all, CSV for HubSpot import at "
                   f"{DATA / 'hubspot' / ('new_flags_' + day['date'] + '.csv')}")
    if day.get("calls_arrived"):
        out.append(f"Predicted calls that arrived: {len(day['calls_arrived'])}")
        for f in day["calls_arrived"][:8]:
            o = f.get("outcome") or {}
            out.append(f" - {f['buyer']}: {f['rule_id']} signal {fmt_d(f['signal']['date'])} -> call {o.get('call')} "
                       f"({fmt_d(o['date']) if o.get('date') else '?'}, {o.get('lead_days', '?')} d) {o.get('call_url', '')}")
    out.append("Nothing was sent to anyone. A person decides whether to contact a buyer or import the CSV.")
    return "\n".join(out)


def reply_scan(msg: str) -> str:
    m = re.search(r"scan\s+(\d+)", msg)
    res, _ = scan_in_background(int(m.group(1)) if m else None)
    if res is None:
        return "Scan is running (TED API, about 1 request per second). Send 'today' in a minute for the result."
    if not res.get("ok"):
        return f"Scan failed: {res.get('error')}. Nothing changed; the next trigger will retry."
    head = (f"Scanned {res['notices']} Finnish TED notices published {fmt_d(dt.date.fromisoformat(res['today']) - res['days'] * DAY)}"
            f" .. {fmt_d(res['today'])} ({res['source']}). New flags: {len(res['new_flags'])} "
            f"{json.dumps(res['by_rule'], ensure_ascii=False)}; predicted calls arrived: {len(res['calls_arrived'])}; "
            f"windows closed without a call: {len(res['windows_closed'])}.")
    return head + "\n\n" + reply_today()


def reply_rules() -> str:
    out = ["Rules applied (only those that beat chance: lift >= 1.5 and hits above every random-date draw):"]
    for r in sorted(RULES.values(), key=priority):
        b = r["backtest"]
        w = r.get("watch") or {}
        out.append(f"- {r['name']} [{r['rule_id']}]\n  {r['logic']}\n  Track record: {track_record(r)}; control max "
                   f"{b.get('control_max')}; evidence {b.get('evidence_path') or 'evidence/inhouse-2026-11-28/'}\n"
                   f"  Watches on TED: {w.get('in_words', 'nothing')}\n  Found by: {r['found_by'][:160]}")
    na = BUNDLE.get("not_applied", [])
    out.append(f"Not applied ({len(na)}): " + "; ".join(
        f"{x['rule_id']} ({'lift ' + format(x['lift'], '.2f') if x['lift'] else x['why']})" for x in na))
    out.append(f"Bundle made {BUNDLE['bundled_at']} from data/derived/rules.json.")
    return "\n".join(out)


def reply_status() -> str:
    st = load_state()
    fl = list(st["flags"].values())
    c = {}
    for f in fl:
        c[f["status"]] = c.get(f["status"], 0) + 1
    last = st["scans"][-1] if st["scans"] else None
    out = [f"Live record since {st.get('created_at', '?')}: {len(fl)} flags; " + ", ".join(f"{k} {v}" for k, v in sorted(c.items()))]
    by = {}
    for f in fl:
        r = by.setdefault(f["rule_id"], {"flags": 0, "hit": 0, "miss": 0, "register_call": 0})
        r["flags"] += 1
        res = (f.get("outcome") or {}).get("result")
        if res in r:
            r[res] += 1
    for rid, r in sorted(by.items()):
        extra = f", {r['register_call']} register-buyer calls seen" if r["register_call"] else ""
        out.append(f"- {rid}: {r['flags']} flags, {r['hit']} predicted calls arrived, {r['miss']} windows closed "
                   f"without a call{extra}; backtest {track_record(RULES.get(rid, {}))}")
    if last:
        out.append(f"Last scan {last.get('started')}: " + ("ok, " + str(last.get("notices")) + " notices, "
                   + str(len(last.get("new_flags", []))) + " new flags" if last.get("ok") else "failed: " + str(last.get("error"))))
    return "\n".join(out)


def reply_open() -> str:
    st = load_state()
    fl = sorted((f for f in st["flags"].values() if f["status"] == "open"), key=lambda f: f["expected_date"])
    out = [f"Open flags: {len(fl)} (soonest expected call first)."]
    for i, f in enumerate(fl[:20], 1):
        out.append(f"{i}. {fmt_d(f['expected_date'])} · {f['buyer']} · {f['what'][:70]} · {f['rule_id']} · "
                   f"{f['signal']['source_url']}")
    out.append("Details: 'flag <notice number>', e.g. 'flag " + (fl[0]["flag_id"].split(":", 1)[1] if fl else "811499-2026") + "'.")
    return "\n".join(out)


def reply_flag(msg: str) -> str:
    m = re.search(r"(\d{3,7}-\d{4})", msg)
    if not m:
        return "Send 'flag <TED notice number>', e.g. 'flag 811499-2026'."
    st = load_state()
    hit = [f for f in st["flags"].values() if f["flag_id"].endswith(":" + m.group(1))]
    if not hit:
        return f"No flag for notice {m.group(1)}."
    f = hit[0]
    out = [flag_lines(f), f"   Rule in words: {f['rule_in_words']}", "   Playbook:"]
    out += [f"   - {fmt_d(s['due'])} {s['step']}" + (f" ({s['legal_basis']})" if s["legal_basis"] else "") for s in f["playbook"]]
    if f.get("outcome"):
        out.append(f"   Outcome: {json.dumps(f['outcome'], ensure_ascii=False)}")
    return "\n".join(out)


HELP = ("argmax-tender-watch: watches Finnish TED notices daily with explicit, backtested rules (no black box).\n"
        "  today | what's new  -> today's new flags with reasons, links and the rule's track record\n"
        "  scan [days]         -> read the last 7 (or up to 31) days of TED now\n"
        "  rules               -> the rules applied and their hits vs chance\n"
        "  open                -> all open flags, soonest first\n"
        "  flag <notice no.>   -> one flag with its playbook\n"
        "  status              -> live record: predicted calls that arrived vs windows that closed\n"
        "  replay [from to]    -> rerun the rules day by day on past TED days (default 2026-09-01 2026-11-27)\n"
        "  replay status       -> the replay's hits, misses and open flags per rule, and its best hits\n"
        "It never contacts buyers or anyone, and never pushes to a CRM: a person imports the CSV.")


def answer(msg: str) -> str:
    m = (msg or "").strip().lower()
    if re.search(r"\breplay\b", m):
        return reply_replay(m)
    if re.search(r"\bscan\b", m):
        return reply_scan(m)
    if re.search(r"what'?s new|\btoday\b|\bnew\b|digest", m):
        return reply_today()
    if re.search(r"\brules?\b", m):
        return reply_rules()
    if re.search(r"\bflag\b", m):
        return reply_flag(m)
    if re.search(r"\bopen\b|upcoming", m):
        return reply_open()
    if re.search(r"status|score|record|track", m):
        return reply_status()
    return HELP

# ---------------------------------------------------------------- HTTP


class Handler(BaseHTTPRequestHandler):
    server_version = "argmax-tender-watch/1"

    def _send(self, code: int, body: str, ctype="text/plain; charset=utf-8"):
        b = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, fmt, *args):  # one line per request on stdout (Maritime logs)
        sys.stdout.write(f"{stamp()} {self.address_string()} {fmt % args}\n")

    def do_GET(self):
        p = urllib.parse.urlparse(self.path)
        if p.path == "/health":
            return self._send(200, "ok")
        if p.path == "/schedules":  # no in-process timers; the daily scan is a Maritime cron trigger (README)
            return self._send(200, "[]", "application/json")
        if p.path == "/replay/latest.json":
            r = load_replay_summary()
            return self._send(200 if r else 404, json.dumps(r, ensure_ascii=False) if r else '{"error": "no replay yet"}',
                              "application/json")
        if p.path == "/flags/today.json":
            df = day_file(today().isoformat())
            return self._send(200, df.read_text(encoding="utf-8") if df.exists() else '{"new_flags": []}', "application/json")
        if p.path == "/export/hubspot.csv":
            q = urllib.parse.parse_qs(p.query).get("date", [""])[0]
            fp = DATA / "hubspot" / (f"new_flags_{q}.csv" if re.fullmatch(r"\d{4}-\d{2}-\d{2}", q) else "open_flags.csv")
            if not fp.exists():
                return self._send(404, "no CSV yet: send 'scan' first")
            return self._send(200, fp.read_text(encoding="utf-8-sig"), "text/csv; charset=utf-8")
        if p.path == "/":
            return self._send(200, HELP)
        return self._send(404, "not found")

    def do_POST(self):
        if urllib.parse.urlparse(self.path).path != "/chat":
            return self._send(404, "not found")
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        except ValueError:
            return self._send(400, "send JSON: {\"message\": \"...\"}")
        msg = body.get("message") if isinstance(body, dict) else None
        try:
            text = answer(msg if isinstance(msg, str) else "")
        except Exception as e:  # noqa: BLE001
            text = f"Error: {type(e).__name__}: {e}"[:400]
        return self._send(200, json.dumps({"response": text}, ensure_ascii=False), "application/json; charset=utf-8")


def ensure_localhost():
    """Maritime VMs start with an empty /etc/hosts (docs): add localhost, best effort."""
    try:
        h = Path("/etc/hosts")
        if h.exists() and "localhost" not in h.read_text():
            with h.open("a") as fh:
                fh.write("127.0.0.1 localhost\n")
    except OSError:
        pass


def main():
    ensure_localhost()
    DATA.mkdir(parents=True, exist_ok=True)
    port = int(os.environ.get("PORT", "8080"))
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"{stamp()} argmax-tender-watch on 0.0.0.0:{port}, data {DATA}, {len(RULES)} rules, "
          f"{len(INHOUSE)} in-house rows{', FIXTURE ' + FIXTURE if FIXTURE else ''}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
