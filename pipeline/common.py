"""Shared helpers: paths, DuckDB, OpenRouter calls. No secrets are ever printed."""
from __future__ import annotations

import json
import os
import pathlib
import time
import urllib.error
import urllib.request

import duckdb

ROOT = pathlib.Path(__file__).resolve().parent.parent
NOTICES = (ROOT / "data/viran/notices.parquet").as_posix()
DOCS = (ROOT / "data/viran/documents.parquet").as_posix()
DERIVED = ROOT / "data/derived"
EVIDENCE = ROOT / "evidence"

# Cheapest capable model found on OpenRouter 2026-11-28 ($0.10/M in, $0.50/M out).
MINER_MODEL = "anthropic/claude-haiku-5.5"


def load_env() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def db() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.sql("SET enable_progress_bar = false")
    return con


def openrouter_json(system: str, user: str, model: str = MINER_MODEL,
                    max_tokens: int = 1500, retries: int = 4) -> tuple[dict, dict]:
    """Call OpenRouter chat completions and parse a JSON object from the reply.

    Returns (parsed_json, usage). Raises after `retries` failures.
    """
    load_env()
    key = os.environ["OPENROUTER_API_KEY"]
    body = json.dumps({
        "model": model,
        "max_tokens": max_tokens,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "usage": {"include": True},
    }).encode("utf-8")
    last = None
    for attempt in range(retries):
        req = urllib.request.Request(
            "https://openrouter.ai/api/v1/chat/completions",
            data=body,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            text = data["choices"][0]["message"]["content"].strip()
            if text.startswith("```"):
                text = text.strip("`")
                text = text[text.find("{"):]
            start, end = text.find("{"), text.rfind("}")
            return json.loads(text[start:end + 1]), data.get("usage", {})
        except (urllib.error.URLError, KeyError, ValueError, TimeoutError) as exc:
            last = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"OpenRouter call failed after {retries} tries: {type(last).__name__}")
