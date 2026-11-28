"""Local server for the page, with the CRM push (brief sections 8 and 10).

  GET  /                  -> redirect to /site/index.html
  GET  /site/..., /evidence/...   static files (nothing else of the repo is served; never .env or data/)
  GET  /api/health        {"ok": true, "crm": "ready" | "no key" | "unreachable", "mode": "hubspot" | "dry-run"}
  POST /api/crm/push      {"flag_id": str} -> CrmState (+ "dry_run" with the exact requests in --dry-run mode)
                          HubSpot: one deal upserted on signal_id (= flag_id), stage "Signal"; one Note on the
                          first push of a signal_id. Without a key: the flag's rows are appended to the two CSV files
                          and the answer is failed "HubSpot key missing".
  POST /api/crm/csv       {"flag_id": str} -> appends the flag to data/derived/hubspot_import.csv and
                          salesforce_opportunities.csv (Data Loader format); {"ok": true, "files": [...]}

Every push is a person's click in the page (the approval) and is recorded in data/derived/crm_log.json:
flag_id, time (Europe/Helsinki), result, stage, deal_url, error, mode. No personal contact data is ever sent:
flags carry none, and every text field is checked for e-mail addresses and phone numbers before it leaves.

CLI:
  .venv/Scripts/python.exe -I site/serve.py [--port 8765] [--dry-run]
  .venv/Scripts/python.exe -I site/serve.py --setup [--yes]   creates the property group, the 10 deal properties and
        renames the default pipeline's stages. Changes the owner's HubSpot account: run only after the owner's OK.
  .venv/Scripts/python.exe -I site/serve.py --reset-demo      clears crm_log.json entries and both CSV files
  .venv/Scripts/python.exe -I site/serve.py --export-csv [--days 365]  writes both CSV files for all flags
  .venv/Scripts/python.exe -I site/serve.py --payload FLAG_ID  prints the deal + note requests (no network)

The key is HUBSPOT_SERVICE_KEY in .env (read at runtime, never printed or logged).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import json
import mimetypes
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
DERIVED = ROOT / "data/derived"
CRM_LOG = DERIVED / "crm_log.json"
HUB_CSV = DERIVED / "hubspot_import.csv"
SF_CSV = DERIVED / "salesforce_opportunities.csv"
HEL = ZoneInfo("Europe/Helsinki")
API = "https://api.hubapi.com"
OBJ_V = "2026-09"  # date-versioned CRM objects API (brief section 10); falls back to /crm/v3 on 404
KEY_NAME = "HUBSPOT_SERVICE_KEY"
STAGES = ["Signal", "Engage buyer", "Market dialogue", "Spec published", "Bid due"]
GROUP = ("pre_tender_signal", "Pre-tender signal")
FOOTER = ("Prepared by Argmax pre-tender signals: rules and quotes extracted automatically, partly by an AI model. "
          "A person reviews before any contact with the buyer. No personal contact data included.")
CUSTOM = [  # (name, label, type, fieldType); drop order from the bottom if the account caps lower (brief 10)
    ("signal_id", "Signal ID", "string", "text"),
    ("signal_rule", "Signal rule", "enumeration", "select"),
    ("signal_date", "Signal date", "date", "date"),
    ("signal_source_url", "Signal source", "string", "text"),
    ("tender_window_start", "Tender window start", "date", "date"),
    ("tender_window_end", "Tender window end", "date", "date"),
    ("buyer_y_tunnus", "Buyer Y-tunnus", "string", "text"),
    ("signal_quote", "Signal quote (verified)", "string", "textarea"),
    ("rule_track_record", "Rule track record", "string", "text"),
    ("last_tender_url", "Last tender", "string", "text"),
]
HUB_COLS = ["Deal name", "Deal stage", "Close date", "Amount", "Description", "Next step"] + [c[0] for c in CUSTOM]
SF_COLS = ["Name", "StageName", "CloseDate", "Amount", "NextStep", "Description"]
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?:\+358|\bpuh\.|\btel[:.]|\b0\d{1,3}[ -]\d{3}[ -]?\d{3,4}\b)", re.I)
LOCK = threading.Lock()


# ------------------------------------------------------------------ data

def now() -> str:
    return dt.datetime.now(HEL).isoformat(timespec="seconds")


def fmt_d(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d.day}.{d.month}.{d.year}"


class Data:
    """flags/rules/cases from data/derived, reloaded when flags.json changes."""

    def __init__(self, derived: Path = DERIVED):
        self.derived, self.mtime = derived, None
        self.reload()

    def reload(self):
        fp = self.derived / "flags.json"
        m = fp.stat().st_mtime if fp.exists() else None
        if m == self.mtime:
            return
        rd = lambda n, k: json.loads((self.derived / n).read_text(encoding="utf-8"))[k] if (self.derived / n).exists() else []  # noqa: E731
        self.flags = {f["flag_id"]: f for f in rd("flags.json", "flags")}
        self.rules = {r["rule_id"]: r for r in rd("rules.json", "rules")}
        self.cases = {c["case_id"]: c for c in rd("cases.json", "cases")}
        self.mtime = m


def next_step(f: dict, today: str | None = None):
    today = today or dt.date.today().isoformat()
    return next((s for s in sorted(f["playbook"], key=lambda s: s["due"]) if s["due"] >= today), None)


def track_record(r: dict | None) -> str:
    b = (r or {}).get("backtest")
    if not b:
        return ""
    s = f"{b['hits']} / {b['n']} vs {b['control_mean']:.1f} by chance ({b['lift']:.2f}×)"
    if b.get("median_lead_days") is not None:
        s += f" · median lead {round(b['median_lead_days'])} d"
    return s


def past_cases(f: dict, data: Data) -> list[dict]:
    cs = [data.cases[i] for i in f.get("past_case_ids", []) if i in data.cases]
    return sorted(cs, key=lambda c: c["tender"]["date"], reverse=True)


def deal_fields(f: dict, data: Data) -> dict:
    """The deal, field by field (brief section 10; same as app.js dealFields)."""
    r = data.rules.get(f["rule_id"])
    s = next_step(f)
    quote = f["signal"].get("quote") if f["signal"].get("quote_verified") is True else ""
    past = past_cases(f, data)
    return {
        "dealname": f"{f['buyer']} · {f['what']}"[:120],
        "dealstage": "Signal",
        "closedate": f["expected_date"],
        "amount": "" if f.get("value_eur") is None else f"{f['value_eur']:.0f}",
        "description": f"{f['basis']} {r['logic'] if r else ''}".strip(),
        "hs_next_step": f"{s['step']} by {fmt_d(s['due'])}" if s else "",
        "signal_id": f["flag_id"],
        "signal_rule": f["rule_id"],  # dropdown value; label = rule name (created by --setup)
        "signal_date": f["signal"]["date"],
        "signal_source_url": f["signal"]["source_url"],
        "tender_window_start": f["window_start"],
        "tender_window_end": f["window_end"],
        "buyer_y_tunnus": f.get("buyer_id") or "",
        "signal_quote": quote or "",
        "rule_track_record": track_record(r),
        "last_tender_url": next((c["tender"]["url"] for c in past if same_buyer(c, f)), ""),
    }


def same_buyer(c: dict, f: dict) -> bool:
    b = (c.get("tender") or {}).get("buyer_id") or ""
    return bool(b) and b == (f.get("buyer_id") or "")


def no_personal_data(values) -> None:
    for v in values:
        if isinstance(v, str) and (EMAIL.search(v) or PHONE.search(v)):
            raise ValueError("refused: a field looks like an e-mail address or phone number")


def note_html(f: dict, data: Data) -> str:
    r = data.rules.get(f["rule_id"]) or {}
    e = html.escape
    a = lambda u, t: f'<a href="{e(u)}">{e(t)}</a>'  # noqa: E731
    parts = [f"<p><strong>Why flagged:</strong> {e(f['basis'])}</p>",
             f"<p><strong>Rule:</strong> {e(r.get('name', f['rule_id']))}: {e(r.get('logic', ''))}</p>"]
    # "Your edge" (owner Sat 23:45): the buyer's last competition for the same need, when the data has one.
    ed = f.get("edge") or {}
    if ed.get("sentence"):
        parts.append(f"<p><strong>Your edge:</strong> {e(ed['sentence'])}"
                     + (f" ({a(ed['url'], ed.get('ref') or ed['url'])})" if ed.get("url") else "") + "</p>")
    if f["signal"].get("quote") and f["signal"].get("quote_verified") is True:
        parts.append(f"<blockquote>{e(f['signal']['quote'])}</blockquote><p>Source: "
                     f"{a(f['signal']['source_url'], f['signal']['source_url'])} ({fmt_d(f['signal']['date'])})</p>")
    else:
        parts.append(f"<p><strong>Signal:</strong> {a(f['signal']['source_url'], f['signal']['title'])} "
                     f"({fmt_d(f['signal']['date'])})</p>")
    tr = track_record(r)
    if tr:
        parts.append(f"<p><strong>Track record:</strong> {e(tr)} · evidence: "
                     f"{e((r.get('backtest') or {}).get('evidence_path', ''))}</p>")
    past = past_cases(f, data)
    if past:
        li = lambda c: (f"<li>{fmt_d(c['signal']['date'])} {a(c['signal']['source_url'], c['signal']['title'])} → "  # noqa: E731
                        f"{fmt_d(c['tender']['date'])} {a(c['tender']['url'], c['tender']['notice_ref'])}</li>")
        own = [c for c in past if same_buyer(c, f)]
        other = [c for c in past if not same_buyer(c, f)]
        if own:
            parts.append(f"<p><strong>Same buyer, same need, before:</strong></p><ul>{''.join(map(li, own))}</ul>")
        if other:
            parts.append(f"<p><strong>Past cases of this rule (other buyers):</strong></p><ul>{''.join(map(li, other))}</ul>")
    steps = "".join(f"<li>{fmt_d(s['due'])} · {e(s['step'])}" + (f" ({e(s['legal_basis'])})" if s["legal_basis"] else "")
                    + "</li>" for s in sorted(f["playbook"], key=lambda s: s["due"]))
    parts.append(f"<p><strong>Playbook:</strong></p><ol>{steps}</ol>")
    parts.append(f"<p><em>{e(FOOTER)}</em></p>")
    return "".join(parts)


# ------------------------------------------------------------------ CRM log and CSV

def read_log() -> dict:
    if CRM_LOG.exists():
        return json.loads(CRM_LOG.read_text(encoding="utf-8"))
    return {"entries": [], "setup": None}


def write_log(log: dict) -> None:
    CRM_LOG.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")


def log_entry(**e) -> None:
    with LOCK:
        log = read_log()
        log["entries"].append({"time": now(), **e})
        write_log(log)


def csv_rows(f: dict, data: Data):
    v = deal_fields(f, data)
    rule = data.rules.get(f["rule_id"]) or {}
    hub = [v["dealname"], v["dealstage"], v["closedate"], v["amount"], v["description"], v["hs_next_step"]] + \
          [v[c[0]] if c[0] != "signal_rule" else rule.get("name", f["rule_id"]) for c in CUSTOM]
    desc = "\n".join(x for x in [v["description"], f"Rule: {rule.get('name', f['rule_id'])}",
                                 f"Quote: {v['signal_quote']}" if v["signal_quote"] else "",
                                 f"Signal: {v['signal_source_url']}",
                                 f"Window: {v['tender_window_start']} .. {v['tender_window_end']}",
                                 f"Track record: {v['rule_track_record']}" if v["rule_track_record"] else "",
                                 f"Last tender: {v['last_tender_url']}" if v["last_tender_url"] else "", FOOTER] if x)
    sf = [v["dealname"], "Prospecting", v["closedate"], v["amount"], v["hs_next_step"][:255], desc]
    no_personal_data(hub + sf)
    return hub, sf


def append_csv(rows: list[tuple[list, list]], overwrite: bool = False) -> list[str]:
    with LOCK:
        for path, cols, i in ((HUB_CSV, HUB_COLS, 0), (SF_CSV, SF_COLS, 1)):
            new = overwrite or not path.exists() or path.stat().st_size == 0
            with path.open("w" if overwrite else "a", encoding="utf-8-sig" if new else "utf-8", newline="") as fh:
                w = csv.writer(fh)
                if new:
                    w.writerow(cols)
                for r in rows:
                    w.writerow(r[i])
    return [str(HUB_CSV.relative_to(ROOT)).replace("\\", "/"), str(SF_CSV.relative_to(ROOT)).replace("\\", "/")]


# ------------------------------------------------------------------ HubSpot

def load_key() -> str | None:
    """HUBSPOT_SERVICE_KEY from the environment or .env. Never printed."""
    if os.environ.get(KEY_NAME):
        return os.environ[KEY_NAME]
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            k, _, v = line.strip().partition("=")
            if k.strip() == KEY_NAME and v.strip():
                return v.strip().strip('"').strip("'")
    return None


class HubSpotError(Exception):
    def __init__(self, status, text):
        super().__init__(f"HTTP {status}")
        self.status, self.text = status, text


def hs(method: str, path: str, key: str, body=None, timeout=10):
    req = urllib.request.Request(API + path, method=method,
                                 data=json.dumps(body).encode("utf-8") if body is not None else None,
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raise HubSpotError(e.code, e.read().decode("utf-8", "replace")[:2000]) from None


def hs_obj(method, v_path, v3_path, key, body=None):
    """Date-versioned objects path first; /crm/v3 if that 404s or rejects the body (400 validation: the
    date-versioned path has other required fields)."""
    try:
        return hs(method, v_path, key, body)
    except HubSpotError as e:
        if e.status in (400, 404):
            return hs(method, v3_path, key, body)
        raise


def error_text(e: Exception) -> str:
    if isinstance(e, HubSpotError):
        t = e.text.lower()
        if e.status in (401, 403):
            return "HubSpot key rejected"
        if "limit" in t and "propert" in t:
            return "Property limit reached"
        if "property" in t and ("does not exist" in t or "doesn't exist" in t or "property_doesnt_exist" in t):
            return "HubSpot properties missing: run serve.py --setup"
        if e.status == 429:
            return "HubSpot rate limit: try again"
        if e.status >= 500:
            return "HubSpot unreachable"
        return f"HubSpot refused the deal (HTTP {e.status})"
    if isinstance(e, ValueError):
        return str(e)
    return "HubSpot unreachable"


_PORTAL = {}


def portal_id(key: str):
    if "id" not in _PORTAL:
        try:
            _PORTAL["id"] = hs("GET", "/account-info/v3/details", key).get("portalId")
        except Exception:  # noqa: BLE001
            _PORTAL["id"] = None
    return _PORTAL["id"]


def stage_id(log: dict) -> str:
    st = (log.get("setup") or {}).get("stage_ids") or {}
    return st.get("Signal", "appointmentscheduled")  # first stage of HubSpot's default deal pipeline


def requests_for(f: dict, data: Data, log: dict, first_push: bool):
    props = deal_fields(f, data)
    props["pipeline"] = "default"  # required with dealstage (HubSpot 400 "required properties were missing")
    props["dealstage"] = stage_id(log)
    for k in ("amount", "signal_quote", "last_tender_url"):
        if props[k] == "":
            props.pop(k)
    no_personal_data(props.values())
    deal = {"inputs": [{"idProperty": "signal_id", "id": f["flag_id"], "properties": props}]}
    note = None
    if first_push:
        body = note_html(f, data)
        no_personal_data([re.sub(r"<[^>]+>", " ", body)])
        note = {"properties": {"hs_timestamp": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                               "hs_note_body": body[:65536]},
                "associations": [{"to": {"id": "<deal id>"},
                                  "types": [{"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": 214}]}]}
    return deal, note


def pushed_before(log: dict, flag_id: str) -> bool:
    return any(e["flag_id"] == flag_id and e.get("result") == "pushed" and e.get("note_id") for e in log["entries"])


def push(flag_id: str, data: Data, key: str | None, dry_run: bool) -> tuple[int, dict]:
    data.reload()
    f = data.flags.get(flag_id)
    state = {"status": "failed", "stage": None, "deal_url": None, "error": None, "pushed_at": None}
    if not f:
        state["error"] = "Unknown flag"
        return 404, state
    log = read_log()
    first = not pushed_before(log, flag_id)
    try:
        deal, note = requests_for(f, data, log, first)
    except ValueError as e:
        state["error"] = str(e)
        log_entry(flag_id=flag_id, result="failed", error=state["error"], mode="refused")
        return 200, state
    if dry_run:
        log_entry(flag_id=flag_id, result="dry-run", mode="dry-run", note=bool(note))
        return 200, {**state, "status": "queued", "stage": "Signal", "error": None,
                     "dry_run": {"deal": deal, "note": note}}
    if not key:
        files = append_csv([csv_rows(f, data)])
        state["error"] = "HubSpot key missing"
        log_entry(flag_id=flag_id, result="failed", error=state["error"], mode="csv", csv=files)
        return 200, {**state, "csv": files}
    try:
        res = hs_obj("POST", f"/crm/objects/{OBJ_V}/0-3/batch/upsert", "/crm/v3/objects/deals/batch/upsert", key, deal)
        deal_id = res["results"][0]["id"]
        note_id = None
        if note:
            note["associations"][0]["to"]["id"] = deal_id
            note_id = hs_obj("POST", f"/crm/objects/{OBJ_V}/notes", "/crm/v3/objects/notes", key, note).get("id")
        pid = portal_id(key)
        url = f"https://app.hubspot.com/contacts/{pid}/record/0-3/{deal_id}" if pid else None
        state = {"status": "pushed", "stage": "Signal", "deal_url": url, "error": None, "pushed_at": now()}
        log_entry(flag_id=flag_id, result="pushed", stage="Signal", deal_url=url, deal_id=deal_id,
                  note_id=note_id or next((e.get("note_id") for e in log["entries"]
                                           if e["flag_id"] == flag_id and e.get("note_id")), None),
                  mode="hubspot", approved_by="click in the page")
        return 200, state
    except Exception as e:  # noqa: BLE001
        state["error"] = error_text(e)
        log_entry(flag_id=flag_id, result="failed", error=state["error"], mode="hubspot")
        return 200, state


_HEALTH = {"t": 0.0, "v": None}


def health(key: str | None, dry_run: bool) -> dict:
    if dry_run:
        return {"ok": True, "crm": "ready", "mode": "dry-run"}
    if not key:
        return {"ok": True, "crm": "no key", "mode": "hubspot"}
    if time.time() - _HEALTH["t"] > 60:
        try:
            hs("GET", "/crm/v3/objects/deals?limit=1", key, timeout=4)
            _HEALTH["v"] = "ready"
        except HubSpotError as e:
            _HEALTH["v"] = "ready" if e.status == 403 else "unreachable"  # 403: scope, but the key is valid
        except Exception:  # noqa: BLE001
            _HEALTH["v"] = "unreachable"
        _HEALTH["t"] = time.time()
    return {"ok": True, "crm": _HEALTH["v"], "mode": "hubspot"}


# ------------------------------------------------------------------ setup (owner's OK first)

def setup(key: str, data: Data) -> dict:
    """Property group, 10 deal properties (signal_id unique), default pipeline stages renamed."""
    out = {"group": None, "properties": {}, "stage_ids": {}}
    try:
        hs("POST", "/crm/v3/properties/deals/groups", key, {"name": GROUP[0], "label": GROUP[1]})
        out["group"] = "created"
    except HubSpotError as e:
        out["group"] = "exists" if e.status == 409 else f"HTTP {e.status}"
    options = [{"label": r["name"][:100], "value": rid, "displayOrder": i}
               for i, (rid, r) in enumerate(sorted(data.rules.items()))]
    for name, label, typ, ftype in CUSTOM:
        body = {"name": name, "label": label, "type": typ, "fieldType": ftype, "groupName": GROUP[0]}
        if name == "signal_id":
            body["hasUniqueValue"] = True
        if name == "signal_rule":
            body["options"] = options
        try:
            hs("POST", "/crm/v3/properties/deals", key, body)
            out["properties"][name] = "created"
        except HubSpotError as e:
            if e.status == 409:
                out["properties"][name] = "exists"
                if name == "signal_rule":
                    hs("PATCH", f"/crm/v3/properties/deals/{name}", key, {"options": options})
            else:
                out["properties"][name] = error_text(e)
                if out["properties"][name] == "Property limit reached":
                    break
    pipe = hs("GET", "/crm/v3/pipelines/deals/default", key)
    open_stages = [s for s in sorted(pipe["stages"], key=lambda s: s["displayOrder"])
                   if not (s.get("metadata") or {}).get("isClosed") in ("true", True)]
    for label, s in zip(STAGES, open_stages):
        hs("PATCH", f"/crm/v3/pipelines/deals/default/stages/{s['id']}", key,
           {"label": label, "displayOrder": s["displayOrder"], "metadata": s.get("metadata") or {}})
        out["stage_ids"][label] = s["id"]
    with LOCK:
        log = read_log()
        log["setup"] = {"time": now(), **out}
        write_log(log)
    return out


# ------------------------------------------------------------------ HTTP

class Handler(BaseHTTPRequestHandler):
    data: Data = None
    key: str | None = None
    dry_run = False
    server_version = "argmax-serve/1"

    def log_message(self, fmt, *args):  # quiet; never logs headers
        sys.stderr.write("%s %s\n" % (self.command, self.path.split("?")[0]))

    def send_json(self, code: int, obj: dict):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):  # noqa: N802
        path = urllib.request.unquote(self.path.split("?")[0].split("#")[0])
        if path in ("/", "/index.html"):
            self.send_response(302)
            self.send_header("Location", "/site/index.html")
            self.end_headers()
            return
        if path == "/api/health":
            return self.send_json(200, health(self.key, self.dry_run))
        parts = [p for p in path.split("/") if p]
        if not parts or parts[0] not in ("site", "evidence") or any(p.startswith(".") or p == ".." for p in parts):
            return self.send_json(404, {"error": "not found"})
        fp = (ROOT / Path(*parts)).resolve()
        base = (ROOT / parts[0]).resolve()
        if base not in fp.parents and fp != base or not fp.is_file():
            return self.send_json(404, {"error": "not found"})
        b = fp.read_bytes()
        ctype = mimetypes.guess_type(fp.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or fp.suffix in (".json", ".js"):
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):  # noqa: N802
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
            flag_id = str(body.get("flag_id", ""))
        except (ValueError, AttributeError):
            return self.send_json(400, {"status": "failed", "error": "Bad request"})
        if self.path == "/api/crm/push":
            code, state = push(flag_id, self.data, self.key, self.dry_run)
            return self.send_json(code, state)
        if self.path == "/api/crm/csv":
            self.data.reload()
            f = self.data.flags.get(flag_id)
            if not f:
                return self.send_json(404, {"ok": False, "error": "Unknown flag"})
            try:
                files = append_csv([csv_rows(f, self.data)])
            except ValueError as e:
                return self.send_json(200, {"ok": False, "error": str(e)})
            log_entry(flag_id=flag_id, result="csv", mode="csv", csv=files)
            return self.send_json(200, {"ok": True, "files": files})
        return self.send_json(404, {"error": "not found"})


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--dry-run", action="store_true", help="build the HubSpot requests but send nothing")
    ap.add_argument("--no-key", action="store_true", help="ignore any key (CSV mode), e.g. for the hero test")
    ap.add_argument("--setup", action="store_true", help="set up the owner's HubSpot account (owner's OK first)")
    ap.add_argument("--yes", action="store_true", help="with --setup: skip the confirmation prompt")
    ap.add_argument("--reset-demo", action="store_true")
    ap.add_argument("--export-csv", action="store_true")
    ap.add_argument("--days", type=int, default=365)
    ap.add_argument("--payload", metavar="FLAG_ID")
    ap.add_argument("--find", metavar="FLAG_ID", help="list the HubSpot deals with this signal_id and their note count")
    a = ap.parse_args()
    data = Data()
    if a.reset_demo:
        with LOCK:
            log = read_log()
            n = len(log["entries"])
            log["entries"] = []
            write_log(log)
        for p in (HUB_CSV, SF_CSV):
            if p.exists():
                p.unlink()
        print(f"reset: {n} CRM log entries cleared, CSV files removed; HubSpot deals are upserts, so a new take "
              "updates the same deal")
        return 0
    if a.export_csv:
        horizon = (dt.date.today() + dt.timedelta(days=a.days)).isoformat()
        fl = sorted((f for f in data.flags.values() if f["expected_date"] <= horizon), key=lambda f: f["expected_date"])
        files = append_csv([csv_rows(f, data) for f in fl], overwrite=True)
        print(f"wrote {len(fl)} flags to {', '.join(files)}")
        return 0
    if a.payload:
        f = data.flags.get(a.payload)
        if not f:
            print(f"Unknown flag {a.payload}")
            return 1
        deal, note = requests_for(f, data, read_log(), not pushed_before(read_log(), a.payload))
        print(json.dumps({"deal_upsert": deal, "note": note}, ensure_ascii=False, indent=1))
        return 0
    key = None if a.no_key else load_key()
    if a.find:
        if not key:
            print(f"{KEY_NAME} missing in .env")
            return 1
        res = hs("POST", "/crm/v3/objects/deals/search", key, {
            "filterGroups": [{"filters": [{"propertyName": "signal_id", "operator": "EQ", "value": a.find}]}],
            "properties": ["dealname", "dealstage", "pipeline", "signal_id", "closedate"], "limit": 10})
        deals = [{"id": r["id"], **{k: r["properties"].get(k) for k in ("dealname", "dealstage", "pipeline", "closedate")}}
                 for r in res.get("results", [])]
        for dd in deals:
            try:
                notes = hs("GET", f"/crm/v4/objects/deals/{dd['id']}/associations/notes", key)
                dd["notes"] = len(notes.get("results", []))
            except HubSpotError as e:
                dd["notes"] = f"HTTP {e.status}"
        print(json.dumps({"signal_id": a.find, "deals": len(deals), "results": deals}, ensure_ascii=False, indent=1))
        return 0
    if a.setup:
        if not key:
            print(f"{KEY_NAME} missing in .env")
            return 1
        if not a.yes:
            ans = input("This changes the HubSpot account (10 deal properties, pipeline stage names). Owner approved? [y/N] ")
            if ans.strip().lower() != "y":
                print("aborted")
                return 1
        print(json.dumps(setup(key, data), indent=1))
        return 0
    Handler.data, Handler.key, Handler.dry_run = data, key, a.dry_run
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    mode = "dry-run" if a.dry_run else ("HubSpot" if key else "CSV (no key)")
    print(f"serving http://{a.host}:{a.port}/  ({len(data.flags)} flags, CRM: {mode})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
