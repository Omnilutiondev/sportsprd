from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import joblib

from .. import db
from ..services import game
from ..services.features import build_hockey_features, build_tennis_features

log = logging.getLogger("sportsprd.predictions")

BUILDERS = {
    "hockey": build_hockey_features,
    "tennis": build_tennis_features,
}
TOTAL_LINES = {"hockey": 5.5}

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


def _freshness(conn, sport: str, now: datetime) -> int:
    row = conn.execute(
        "SELECT MAX(updated_at) AS ts FROM events WHERE sport = ? AND is_final = 1", (sport,)
    ).fetchone()
    if not row or not row["ts"]:
        return 0
    return int((now - _parse(row["ts"])).total_seconds())


def generate(conn, horizon_days: int = 10) -> dict:
    now = datetime.now(timezone.utc)
    cutoff = (now + timedelta(days=horizon_days)).isoformat().replace("+00:00", "Z")
    now_s = db.utcnow()

    model_rows = conn.execute(
        "SELECT * FROM model_versions WHERE status = 'active' ORDER BY sport, market"
    ).fetchall()
    if not model_rows:
        return {"created": 0, "reason": "no active models"}

    by_sport: dict[str, dict[str, dict]] = {}
    for row in model_rows:
        by_sport.setdefault(row["sport"], {})[row["market"]] = dict(row)

    created = 0
    per_sport: dict[str, int] = {}
    for sport, models in by_sport.items():
        builder = BUILDERS.get(sport)
        if not builder:
            continue
        events = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM events WHERE sport = ? ORDER BY start_time_utc", (sport,)
            ).fetchall()
        ]
        records = builder(events)
        upcoming = [
            r for r in records if not r["is_final"] and now_s <= r["start_time_utc"] <= cutoff
        ]
        freshness = _freshness(conn, sport, now)
        sport_created = 0

        with db.tx(conn):
            for record in upcoming:
                for market, model_row in models.items():
                    payload = _load_artifact(model_row["artifact_path"])
                    features = payload["features"]
                    x = [[record["features"][f] for f in features]]
                    raw = float(payload["model"].predict_proba(x)[0, 1])
                    prob = float(min(0.98, max(0.02, payload["calibrator"].predict([raw])[0])))

                    selection = "home" if prob >= 0.5 else "away"
                    probability = prob if selection == "home" else 1 - prob
                    raw_probability = raw if selection == "home" else 1 - raw
                    line = TOTAL_LINES.get(sport) if market == "totals" else None

                    confidence = _confidence(probability)
                    status = "published"
                    reason = None
                    cold = record["features"].get("home_cold") or record["features"].get("away_cold")
                    if sport == "tennis" and cold:
                        status = "abstain"
                        reason = "cold_start"
                    elif confidence < 0.04:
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
                        (snapshot_id, record["event_id"], sport, model_row["version"], json.dumps(record["features"]), now_s),
                    )
                    conn.execute(
                        "INSERT OR REPLACE INTO predictions (id, event_id, sport, market, selection, line, probability, raw_probability, confidence, model_version, feature_snapshot_id, data_freshness_seconds, status, abstain_reason, evidence_json, created_at, published_at) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            pred_id,
                            record["event_id"],
                            sport,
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
                    sport_created += 1
        per_sport[sport] = sport_created

    log.info("predictions_generated", extra={"status": "ok", "event_id": str(created)})
    return {"created": created, "by_sport": per_sport}
