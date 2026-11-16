from __future__ import annotations

import hashlib
import json
import math
import time

from .. import db
from ..adapters import subq_context
from ..config import settings

SIGNALS = {
    "availability_impact",
    "morale_impact",
    "coaching_stability",
    "travel_disruption",
}


def validate(payload: dict) -> dict:
    clean = {}
    for name in SIGNALS:
        if name not in payload:
            continue
        value = float(payload[name])
        if not -1.0 <= value <= 1.0:
            raise ValueError(f"{name} outside [-1, 1]")
        clean[name] = round(value, 4)
    confidence = float(payload.get("evidence_confidence", 0.0))
    if not 0.0 <= confidence <= 1.0:
        raise ValueError("evidence_confidence outside [0, 1]")
    clean["evidence_confidence"] = round(confidence, 4)
    return clean


def store(
    conn,
    event_id: str,
    sport: str,
    source: str,
    payload: dict,
    evidence: list[dict] | None = None,
    content_hash: str | None = None,
) -> dict:
    clean = validate(payload)
    confidence = clean["evidence_confidence"]
    digest = content_hash or hashlib.sha256(
        json.dumps(clean, sort_keys=True).encode()
    ).hexdigest()[:24]
    now = db.utcnow()
    stored = 0
    with db.tx(conn):
        for name, value in clean.items():
            if name == "evidence_confidence":
                continue
            conn.execute(
                "INSERT OR IGNORE INTO context_signals "
                "(event_id, sport, source, signal, value, confidence, evidence_json, content_hash, fetched_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    event_id,
                    sport,
                    source,
                    name,
                    value,
                    confidence,
                    json.dumps(evidence or [], sort_keys=True),
                    digest,
                    now,
                ),
            )
            stored += 1
    return {"stored": stored, "signals": clean, "content_hash": digest}


def summary(conn, event_id: str) -> dict:
    rows = conn.execute(
        "SELECT signal, value, confidence, source, fetched_at FROM context_signals WHERE event_id = ?",
        (event_id,),
    ).fetchall()
    if not rows:
        return {"available": False, "coverage": 0.0, "score": None, "confidence": None}
    total_weight = 0.0
    score = 0.0
    for row in rows:
        weight = float(row["confidence"] or 0)
        total_weight += weight
        score += float(row["value"]) * weight
    coverage = len({row["signal"] for row in rows}) / len(SIGNALS)
    return {
        "available": True,
        "coverage": round(coverage, 4),
        "score": round(score / total_weight, 4) if total_weight else None,
        "confidence": round(total_weight / len(rows), 4),
        "signals": [dict(row) for row in rows],
    }


def _evidence_text(conn, event_id: str) -> tuple[str, list[dict]]:
    rows = conn.execute(
        "SELECT source, title, url, snippet FROM evidence WHERE event_id = ? "
        "AND COALESCE(flags, '') NOT LIKE '%internal%' AND reliability >= 0.6 "
        "ORDER BY retrieved_at DESC LIMIT 8",
        (event_id,),
    ).fetchall()
    parts = []
    evidence = []
    for row in rows:
        text = (row["snippet"] or "").strip()
        if not text:
            continue
        parts.append(f"{row['title'] or ''}: {text}")
        evidence.append({"source": row["source"], "url": row["url"], "title": row["title"]})
    return "\n".join(parts)[:12000], evidence


def _batch_size(conn) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM events WHERE is_final = 0 AND start_time_utc >= ?",
        (db.utcnow(),),
    ).fetchone()
    open_events = int(row["n"] or 0)
    return max(settings.subq_context_batch_size, min(500, math.ceil(open_events / 12)))


def refresh(conn, limit: int | None = None) -> dict:
    if settings.context_signals_mode == "off":
        return {"skipped": "context signals disabled"}
    if limit is None:
        limit = _batch_size(conn)
    rows = conn.execute(
        "SELECT DISTINCT p.event_id, p.sport FROM predictions p "
        "WHERE p.status = 'published' AND p.market = 'moneyline' "
        "AND EXISTS (SELECT 1 FROM evidence e WHERE e.event_id = p.event_id "
        "AND COALESCE(e.flags, '') NOT LIKE '%internal%' AND e.reliability >= 0.6) "
        "ORDER BY p.published_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    stored = 0
    skipped = 0
    for row in rows:
        text, evidence = _evidence_text(conn, row["event_id"])
        if not text:
            skipped += 1
            continue
        digest = hashlib.sha256(text.encode()).hexdigest()[:24]
        exists = conn.execute(
            "SELECT 1 FROM context_signals WHERE event_id = ? AND source = 'search_evidence' AND content_hash = ?",
            (row["event_id"], digest),
        ).fetchone()
        if exists:
            skipped += 1
            continue
        signals = subq_context.extract(conn, text, "search_evidence")
        if not signals:
            skipped += 1
            continue
        store(conn, row["event_id"], row["sport"], "search_evidence", signals, evidence, digest)
        stored += 1
        time.sleep(0.5)
    return {"events": len(rows), "stored": stored, "skipped": skipped}
