from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from .. import db
from ..config import settings
from .common import same_team as _same


def _implied(rows: list[dict]) -> dict[str, float]:
    implied = {}
    for row in rows:
        try:
            price = float(row["decimal_odds"])
        except (TypeError, ValueError):
            continue
        if price <= 1:
            continue
        implied[row["side"]] = implied.get(row["side"], 0.0) + 1.0 / price
    total = sum(implied.values())
    if total <= 0:
        return {}
    return {side: value / total for side, value in implied.items()}


def _latest_rows(conn, event_id: str) -> list[dict]:
    row = conn.execute(
        "SELECT MAX(captured_at) AS ts FROM odds_normalized WHERE event_id = ? AND market = 'h2h'",
        (event_id,),
    ).fetchone()
    if not row or not row["ts"]:
        return []
    return [
        dict(item)
        for item in conn.execute(
            "SELECT side, decimal_odds FROM odds_normalized "
            "WHERE event_id = ? AND market = 'h2h' AND captured_at = ?",
            (event_id, row["ts"]),
        ).fetchall()
    ]


def consensus_probability(conn, event_id: str, home_name: str) -> float | None:
    implied = _implied(_latest_rows(conn, event_id))
    if not implied:
        return None
    home = next((value for side, value in implied.items() if _same(side, home_name)), None)
    if home is None:
        return None
    return max(0.0, min(1.0, home))


def capture(conn, sport: str, window_minutes: int = 30) -> dict:
    if settings.market_consensus_mode == "off":
        return {"skipped": "market consensus disabled"}
    now = datetime.now(timezone.utc)
    cutoff = (now + timedelta(minutes=window_minutes)).isoformat().replace("+00:00", "Z")
    rows = conn.execute(
        "SELECT e.id, th.name AS home_name FROM events e "
        "LEFT JOIN teams th ON th.id = e.home_team_id "
        "WHERE e.sport = ? AND e.is_final = 0 AND e.start_time_utc BETWEEN ? AND ?",
        (sport, db.utcnow(), cutoff),
    ).fetchall()
    stored = 0
    with db.tx(conn):
        for row in rows:
            probability = consensus_probability(conn, row["id"], row["home_name"] or "")
            if probability is None:
                continue
            conn.execute(
                "INSERT OR IGNORE INTO closing_snapshots "
                "(event_id, sport, market, provider, captured_at, lock_time, consensus_probability, raw_json) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    row["id"],
                    sport,
                    "moneyline",
                    "the-odds-api",
                    db.utcnow(),
                    row["start_time_utc"],
                    round(probability, 4),
                    json.dumps({"source": "odds_normalized", "rows": len(_latest_rows(conn, row["id"]))}),
                ),
            )
            stored += 1
    return {"events": len(rows), "stored": stored}


def divergence(conn, prediction_id: str) -> dict | None:
    row = conn.execute(
        "SELECT p.event_id, p.probability, p.selection, c.consensus_probability, c.captured_at "
        "FROM predictions p JOIN closing_snapshots c ON c.event_id = p.event_id "
        "WHERE p.id = ? AND p.market = 'moneyline' ORDER BY c.captured_at DESC LIMIT 1",
        (prediction_id,),
    ).fetchone()
    if not row:
        return None
    home_probability = float(row["probability"]) if row["selection"] == "home" else 1 - float(row["probability"])
    market = float(row["consensus_probability"])
    return {
        "event_id": row["event_id"],
        "model_home_probability": round(home_probability, 4),
        "market_home_probability": round(market, 4),
        "divergence": round(home_probability - market, 4),
        "captured_at": row["captured_at"],
    }
