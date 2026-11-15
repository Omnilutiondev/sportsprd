from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import joblib

from .. import db
from ..services import game
from ..services.features import HOCKEY_FEATURES, build_hockey_features

log = logging.getLogger("sportsprd.predictions")

_CACHE: dict[str, tuple[float, dict]] = {}


def _load_artifact(path: str) -> dict:
    p = Path(path)
    mtime = p.stat().st_mtime
    cached = _CACHE.get(path)
    if cached and cached[0] == mtime:
        return cached[1]
    payload = joblib.load(p)
    _CACHE[path] = (mtime, payload)
    return payload


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _confidence(p: float) -> float:
    return round(abs(p - 0.5) * 2, 4)


def generate(conn, horizon_days: int = 10) -> dict:
    now = datetime.now(timezone.utc)
    cutoff = (now + timedelta(days=horizon_days)).isoformat().replace("+00:00", "Z")
    now_s = db.utcnow()

    models = {
        row["market"]: row
        for row in conn.execute(
            "SELECT * FROM model_versions WHERE sport = 'hockey' AND status = 'active'"
        ).fetchall()
    }
    if not models:
        return {"created": 0, "reason": "no active models"}

    events = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM events WHERE sport = 'hockey' ORDER BY start_time_utc"
        ).fetchall()
    ]
    records = build_hockey_features(events)
    upcoming = [
        r
        for r in records
        if not r["is_final"] and now_s <= r["start_time_utc"] <= cutoff
    ]

    freshness_row = conn.execute(
        "SELECT MAX(updated_at) AS ts FROM events WHERE sport = 'hockey' AND is_final = 1"
    ).fetchone()
    freshness = 0
    if freshness_row and freshness_row["ts"]:
        freshness = int((now - _parse(freshness_row["ts"])).total_seconds())

    created = 0
    with db.tx(conn):
        for record in upcoming:
            x = [[record["features"][f] for f in HOCKEY_FEATURES]]
            event = conn.execute("SELECT * FROM events WHERE id = ?", (record["event_id"],)).fetchone()
            if not event:
                continue
            for market, model_row in models.items():
                payload = _load_artifact(model_row["artifact_path"])
                raw = float(payload["model"].predict_proba(x)[0, 1])
                prob = float(min(0.98, max(0.02, payload["calibrator"].predict([raw])[0])))

                if market == "moneyline":
                    selection = "home" if prob >= 0.5 else "away"
                    probability = prob if selection == "home" else 1 - prob
                    raw_probability = raw if selection == "home" else 1 - raw
                    line = None
                else:
                    selection = "over" if prob >= 0.5 else "under"
                    probability = prob if selection == "over" else 1 - prob
                    raw_probability = raw if selection == "over" else 1 - raw
                    line = 5.5

                confidence = _confidence(probability)
                status = "published"
                reason = None
                if confidence < 0.04:
                    status = "abstain"
                    reason = "low_edge"

                pred_id = hashlib.sha256(f"{record['event_id']}:{market}".encode()).hexdigest()[:24]
                snapshot_id = hashlib.sha256(
                    f"{record['event_id']}:{json.dumps(record['features'], sort_keys=True)}".encode()
                ).hexdigest()[:24]

                conn.execute(
                    "DELETE FROM predictions WHERE event_id = ? AND market = ? AND status = 'published'",
                    (record["event_id"], market),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO feature_snapshots (id, event_id, sport, model_version, features_json, created_at) VALUES (?,?,?,?,?,?)",
                    (snapshot_id, record["event_id"], "hockey", model_row["version"], json.dumps(record["features"]), now_s),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO predictions (id, event_id, sport, market, selection, line, probability, raw_probability, confidence, model_version, feature_snapshot_id, data_freshness_seconds, status, abstain_reason, evidence_json, created_at, published_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        pred_id,
                        record["event_id"],
                        "hockey",
                        market,
                        selection,
                        line,
                        round(probability, 4),
                        round(raw_probability, 4),
                        confidence,
                        model_row["version"],
                        snapshot_id,
                        freshness,
                        status,
                        reason,
                        None,
                        now_s,
                        now_s if status == "published" else None,
                    ),
                )
                if status == "published":
                    game.open_clock(
                        conn,
                        "settle",
                        f"{record['event_id']}:{market}",
                        _parse(record["start_time_utc"]) + timedelta(hours=6),
                    )
                    if confidence < 0.10:
                        game.enqueue_vetting(conn, pred_id, "low_confidence")
                created += 1

    log.info("predictions_generated", extra={"status": "ok", "event_id": str(created)})
    return {"created": created, "upcoming": len(upcoming), "freshness_seconds": freshness}
