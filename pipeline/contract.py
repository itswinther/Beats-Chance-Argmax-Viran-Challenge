"""The contract between lanes. Only MAIN edits this file.

Every lane writes its output in these shapes; `pipeline/check_cases.py` (run by verify.sh)
validates them. Files:

  data/derived/rules.json  -> {"rules": [Rule, ...]}
  data/derived/cases.json  -> {"cases": [Case, ...]}

A Case is one dated proof: a public signal on date X, then a tender on date Y (X < Y).
A Rule is an explicit, human-readable trigger with its measured backtest.
Dates are ISO "YYYY-MM-DD". URLs must be public (http/https). Numbers come from a file in
evidence/ named in `evidence_path`; never typed by hand.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional

SourceType = Literal[
    "ted_award_notice",       # a TED award notice stating the contract end / duration
    "ted_prior_information",  # a TED PIN / market consultation
    "ted_call_or_cancellation",  # a TED/national call for tenders or cancellation notice
    "national_notice",        # Hilma or another national portal notice
    "inhouse_register",       # State Treasury list of in-house contracts continued by exception
    "court_or_authority",     # Market Court, KHO, KKV decision or proposal
    "funding_decision",       # grant / EU fund / budget decision
    "law_or_regulation",      # law passed / in force, directive deadline
    "council_or_board",       # municipal council or board decision, minutes
    "tender_document",        # the buyer's own words in an earlier document
    "other_public",
]


@dataclass
class Signal:
    date: str                      # when it became public (X)
    source_type: SourceType
    source_url: str
    title: str                     # one line: what the signal says
    quote: Optional[str] = None    # verbatim text from the source, if any
    quote_verified: Optional[bool] = None  # True only if checked against the source text


@dataclass
class Tender:
    date: str                      # call for tenders published (Y)
    notice_ref: str                # e.g. "ted:FI:385220-2026" or TED publication number
    url: str
    title: str
    buyer: str
    buyer_id: Optional[str] = None  # Y-tunnus / national id
    value_eur: Optional[float] = None
    kind: Optional[Literal["call", "PIN", "market consultation", "VEAT"]] = None
    quote: Optional[str] = None           # the buyer's own sentence in the tender (e.g. naming the in-house provider)
    quote_verified: Optional[bool] = None  # True only if found verbatim in the tender text


@dataclass
class Case:
    case_id: str                   # stable, e.g. "inhouse-kauniainen-payroll"
    rule_id: str                   # must exist in rules.json
    signal: Signal
    tender: Tender
    lead_days: int                 # tender.date - signal.date, > 0
    viran_earliest_date: Optional[str] = None  # earliest notice Viran would have seen (PIN or call)
    lead_vs_viran_days: Optional[int] = None   # viran_earliest_date - signal.date
    link_reason: str = ""          # why we say the signal and the tender are the same need
    evidence_path: str = ""        # file in evidence/ that produced this case


@dataclass
class Backtest:
    population: str                # which signals were tested, e.g. "FI award notices 2023-25 with end date"
    n: int                         # signals tested
    hits: int                      # signals followed by a matching tender in the window
    control_mean: float            # hits for the same signals at random dates (mean over draws)
    lift: float                    # hits / control_mean
    window: str                    # e.g. "-270/+90 days around the predicted date"
    median_lead_days: Optional[float] = None
    evidence_path: str = ""
    base_rate: Optional[str] = None  # optional comparison in words, e.g. "9.0 % after a normal award"
    control_max: Optional[float] = None  # highest hit count over the random-date draws
    control_draws: Optional[list[int]] = None  # hit count of each random-date draw (for the chance strip)


@dataclass
class Rule:
    rule_id: str
    name: str                      # short, plain words
    trigger_type: str              # one of mine_reasons.TRIGGER_TYPES, or "inhouse", "rerun"
    upstream_source: str           # where a supplier watches for the signal
    logic: str                     # the explicit rule, readable by a judge: IF ... THEN expect ... WITHIN ...
    status: Literal["candidate", "backtested", "live"] = "candidate"
    backtest: Optional[Backtest] = None
    playbook: list[str] = field(default_factory=list)  # what a supplier does, in order
    case_ids: list[str] = field(default_factory=list)
    found_by: str = ""             # "Mined from 27 tender documents" | "Hand-built from Act 519/2026"
    beats_chance: Optional[bool] = None  # lift >= 1.5 and hits > control_max; None if not backtested
    # name: max 60 characters (check_cases.py enforces it)


# ---- Page and CRM types (brief docs/parallax/brief.md section 10) ----

PLAYBOOK_STEPS = {
    # step text -> legal basis. The only steps allowed (brief section 10).
    "Request the current contract, award decision and comparison table":
        "julkisuuslaki § 14: decision within 2 weeks; not available from municipal companies (hankintalaki § 138)",
    "Set a Hilma alert on this buyer and check its procurement plan": "public notices",
    "Watch for the market consultation or PIN and register when it opens": "hankintalaki § 65: open to all suppliers",
    "Answer the RFI or comment on the draft documents":
        "§ 65; equal treatment, no private spec previews (§ 81(1)(11))",
    "Line up references and partners": "",
    "Bid / no-bid when the call is published": "",
    "Check this contract in the State Treasury in-house list": "Act 519/2026 § 15: deadline 30.6.2027 or 30.6.2030",
    "Check whether the ruling is final": "appeal to KHO delays the end date",
}


@dataclass
class PlaybookStep:
    step: str              # a key of PLAYBOOK_STEPS
    due: str               # ISO date
    legal_basis: str       # PLAYBOOK_STEPS[step] (or a fuller version of it)


@dataclass
class CrmState:
    status: Literal["none", "pushed", "queued", "failed"] = "none"
    stage: Optional[str] = None
    deal_url: Optional[str] = None
    error: Optional[str] = None
    pushed_at: Optional[str] = None  # ISO datetime, Europe/Helsinki


@dataclass
class Flag:
    flag_id: str           # "<rule_id>:<signal notice or source id>"
    rule_id: str
    buyer: str
    buyer_id: Optional[str]
    what: str              # expected purchase, the source title verbatim
    signal: Signal
    basis: str             # one sentence with this flag's values
    expected_date: str     # ISO
    window_start: str
    window_end: str
    value_eur: Optional[float] = None
    past_case_ids: list[str] = field(default_factory=list)
    playbook: list[PlaybookStep] = field(default_factory=list)
    crm: CrmState = field(default_factory=CrmState)
    computed_at: str = ""
    # "proven": rule beats chance (or held-out survivor / in-house): counted in the headline.
    # "watch": lead time only, no proven timing (e.g. contract-expiry rules after the fair control); owner decision Sat 13:25.
    tier: Literal["proven", "watch"] = "proven"
    expected_basis: str = ""   # one plain sentence: how expected_date was derived, e.g. "median of past hits after today"
    # "Your edge" (owner Sat 23:45, bonus): the buyer's last competition for the same need, from public award data.
    # None when no such record. Keys: source ("award" | "failed_award" | "inhouse"), ref, url, date (ISO),
    # title, winner (str | None), bids (int | None), value_eur (float | None), single_bid (bool),
    # sentence (one plain sentence built only from these fields, e.g. "Last time (TED 123-2024, 3.5.2024):
    # 1 bid, won by X, EUR 250,000: uncontested.").
    edge: Optional[dict] = None


@dataclass
class CheckSignal:
    rule_id: str
    date: str              # X
    source_url: str
    title: str
    quote: Optional[str]
    quote_verified: Optional[bool]
    lead_days: int         # tender date - X
    case_id: Optional[str] = None


@dataclass
class TenderCheck:
    ref: str               # "267626-2026" for TED, else Viran notice_ref
    aliases: list[str]
    tender_date: str
    buyer: str
    buyer_id: Optional[str]
    title: str
    url: str
    in_viran_set: bool
    viran_first: Optional[dict]   # {"date", "notice_ref", "kind": "PIN" | "market consultation" | "call"}
    signals: list[CheckSignal]    # earliest first; empty if not covered
    covered: bool
    reason_if_not: str = ""
    lead_vs_viran_days: Optional[int] = None
