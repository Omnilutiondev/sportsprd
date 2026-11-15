from __future__ import annotations

import json
import logging
import time

import requests

from .. import db
from ..config import settings

log = logging.getLogger("sportsprd.subq")

QUESTION = "publish"
GATE = {
    "type": "noul",
    "instructions": (
        "Should this statistical sports estimate be published to the public board right now? "
        "Judge only data quality and internal consistency, not sporting opinion."
    ),
    "criteria": {
        "true": "The inputs are fresh, the probability is inside the model's calibrated range, and nothing looks inconsistent or stale.",
        "false": "The inputs are stale, inconsistent, out of range, or otherwise unreliable for publication.",
    },
}


def configured() -> bool:
    return bool(settings.subq_api_key and settings.subq_api_base and settings.subq_model)


def _post(url: str, headers: dict, payload: dict, timeout: int = 20):
    return requests.post(url, headers=headers, json=payload, timeout=timeout)


def _decision(noul: float) -> tuple[str, str]:
    if noul >= settings.subq_publish_threshold:
        return "publish", "low"
    if noul >= settings.subq_abstain_threshold:
        return "review", "medium"
    return "abstain", "high"


def cached(conn, prediction_id: str, model_version: str | None):
    """A verdict only counts while the model that produced the estimate is still the one in use."""
    return conn.execute(
        "SELECT decision, risk FROM subq_decisions WHERE prediction_id = ? AND model_version IS ?",
        (prediction_id, model_version),
    ).fetchone()


def review(conn, prediction_id: str, context: dict) -> dict | None:
    """Optional publish gate. Never on the critical path: failure falls back to publish."""
    if settings.subq_mode == "off" or not configured():
        return None

    existing = cached(conn, prediction_id, context.get("model_version"))
    if existing:
        return {"decision": existing["decision"], "risk": existing["risk"], "cached": True}

    started = time.perf_counter()
    decision, risk, reason, fallback = "publish", "unknown", "", None
    try:
        resp = _post(
            f"{settings.subq_api_base.rstrip('/')}/systemone",
            {"Authorization": f"Bearer {settings.subq_api_key}", "Content-Type": "application/json"},
            {"model": settings.subq_model, "state": context, "questions": {QUESTION: GATE}},
        )
        if resp.status_code == 402:
            raise RuntimeError("subq: insufficient credits")
        if resp.status_code == 401:
            raise RuntimeError("subq: invalid key")
        resp.raise_for_status()
        data = resp.json()
        answers = data.get("answers") or data
        noul = float(answers[QUESTION]["noul"])
        decision, risk = _decision(noul)
        reason = f"noul={noul:.3f}"
    except Exception as exc:  # noqa: BLE001
        fallback = str(exc)[:200]
        log.warning("subq_unavailable", extra={"status": "error", "detail": fallback})

    latency = int((time.perf_counter() - started) * 1000)
    with db.tx(conn):
        conn.execute(
            "INSERT OR REPLACE INTO subq_decisions (prediction_id, decision, risk, reason, model, model_version, latency_ms, fallback, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (prediction_id, decision, risk, reason, settings.subq_model, context.get("model_version"), latency, fallback, db.utcnow()),
        )
    return {"decision": decision, "risk": risk, "reason": reason, "fallback": fallback, "latency_ms": latency}
