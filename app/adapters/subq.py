from __future__ import annotations

import json
import logging
import time

import requests

from .. import db
from ..config import settings

log = logging.getLogger("sportsprd.subq")

SYSTEM_PROMPT = (
    "You are a risk gate for a site that publishes statistical sports estimates. "
    "It shows probabilities, calibration and track record only: no odds, no picks, no betting advice. "
    "Given one estimate's context, decide whether it should publish, be held for review, or abstain. "
    "Abstain only for data-quality or internal-consistency concerns, never for sporting opinion. "
    'Respond with JSON only: {"decision": "publish|review|abstain", "risk": "low|medium|high", "reason": "short text"}'
)


def configured() -> bool:
    return bool(settings.subq_api_key and settings.subq_api_base and settings.subq_model)


def _post(url: str, headers: dict, payload: dict, timeout: int = 20):
    return requests.post(url, headers=headers, json=payload, timeout=timeout)


def review(conn, prediction_id: str, context: dict) -> dict | None:
    """Optional publish gate. Never on the critical path: failure falls back to publish."""
    if settings.subq_mode == "off" or not configured():
        return None

    existing = conn.execute(
        "SELECT decision FROM subq_decisions WHERE prediction_id = ?", (prediction_id,)
    ).fetchone()
    if existing:
        return {"decision": existing["decision"], "cached": True}

    started = time.perf_counter()
    decision, risk, reason, fallback = "publish", "unknown", "", None
    try:
        resp = _post(
            f"{settings.subq_api_base.rstrip('/')}/chat/completions",
            {"Authorization": f"Bearer {settings.subq_api_key}", "Content-Type": "application/json"},
            {
                "model": settings.subq_model,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": json.dumps(context)},
                ],
            },
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        decision = str(parsed.get("decision", "publish")).lower()
        if decision not in ("publish", "review", "abstain"):
            decision = "publish"
        risk = str(parsed.get("risk", "unknown")).lower()
        reason = str(parsed.get("reason", ""))[:300]
    except Exception as exc:  # noqa: BLE001
        fallback = str(exc)[:200]
        log.warning("subq_unavailable", extra={"status": "error", "detail": fallback})

    latency = int((time.perf_counter() - started) * 1000)
    with db.tx(conn):
        conn.execute(
            "INSERT OR REPLACE INTO subq_decisions (prediction_id, decision, risk, reason, model, latency_ms, fallback, created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (prediction_id, decision, risk, reason, settings.subq_model, latency, fallback, db.utcnow()),
        )
    return {"decision": decision, "risk": risk, "reason": reason, "fallback": fallback, "latency_ms": latency}
