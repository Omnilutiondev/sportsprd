from __future__ import annotations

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
        "Judge only data quality and internal consistency, not sporting opinion. "
        "review_checklist lists the pre-match checks that were actually performed; items it marks "
        "unavailable were not performed and must be treated as unknown, never as satisfied. "
        "review_factors lists directional market, travel and motivation signals; unavailable signals are unknown."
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
    """A verdict only counts while the model that produced the estimate is still the one in use.

    The decision is recomputed from the stored noul so threshold changes apply
    without spending another API call.
    """
    row = conn.execute(
        "SELECT decision, risk, noul FROM subq_decisions WHERE prediction_id = ? AND model_version IS ?",
        (prediction_id, model_version),
    ).fetchone()
    if not row:
        return None
    if row["noul"] is None:
        return row
    decision, risk = _decision(float(row["noul"]))
    return {"decision": decision, "risk": risk, "noul": row["noul"]}


def reclassify(conn) -> int:
    """Re-apply the current thresholds to every stored verdict."""
    rows = conn.execute("SELECT prediction_id, noul FROM subq_decisions WHERE noul IS NOT NULL").fetchall()
    changed = 0
    with db.tx(conn):
        for row in rows:
            decision, risk = _decision(float(row["noul"]))
            cur = conn.execute(
                "UPDATE subq_decisions SET decision = ?, risk = ? WHERE prediction_id = ? AND (decision IS NOT ? OR risk IS NOT ?)",
                (decision, risk, row["prediction_id"], decision, risk),
            )
            changed += cur.rowcount
    return changed


def withhold_abstains(conn) -> int:
    """Unpublish published estimates whose current verdict is abstain."""
    with db.tx(conn):
        rows = conn.execute(
            "SELECT p.event_id, p.market FROM predictions p WHERE p.status = 'published' AND EXISTS ("
            "  SELECT 1 FROM subq_decisions s "
            "  WHERE s.prediction_id = p.id "
            "    AND s.model_version IS p.model_version "
            "    AND s.decision = 'abstain'"
            ")"
        ).fetchall()
        if not rows:
            return 0
        conn.execute(
            "UPDATE predictions SET status = 'abstain', abstain_reason = 'subq_abstain', published_at = NULL "
            "WHERE status = 'published' AND EXISTS ("
            "  SELECT 1 FROM subq_decisions s "
            "  WHERE s.prediction_id = predictions.id "
            "    AND s.model_version IS predictions.model_version "
            "    AND s.decision = 'abstain'"
            ")"
        )
        now = db.utcnow()
        for row in rows:
            conn.execute(
                "UPDATE clocks SET status = 'met', updated_at = ? WHERE id = ? AND status IN ('pending', 'breached')",
                (now, f"settle:{row['event_id']}:{row['market']}"),
            )
    return len(rows)


def review(conn, prediction_id: str, context: dict) -> dict | None:
    """Optional publish gate. Never on the critical path: failure falls back to publish."""
    if settings.subq_mode == "off" or not configured():
        return None

    existing = cached(conn, prediction_id, context.get("model_version"))
    if existing:
        return {"decision": existing["decision"], "risk": existing["risk"], "cached": True}

    started = time.perf_counter()
    decision, risk, reason, fallback = "publish", "unknown", "", None
    noul = None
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
            "INSERT OR REPLACE INTO subq_decisions (prediction_id, decision, risk, reason, model, model_version, noul, latency_ms, fallback, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (prediction_id, decision, risk, reason, settings.subq_model, context.get("model_version"), noul, latency, fallback, db.utcnow()),
        )
    return {"decision": decision, "risk": risk, "reason": reason, "fallback": fallback, "latency_ms": latency}
