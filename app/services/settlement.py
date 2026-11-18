from __future__ import annotations

import json
import logging
import math

from .. import db
from . import game

log = logging.getLogger("sportsprd.settlement")


def _outcome(market: str, selection: str, home_score: int, away_score: int, line: float | None) -> str:
    if market == "moneyline":
        return "home" if home_score > away_score else "away"
    total = home_score + away_score
    threshold = line if line is not None else 5.5
    return "over" if total > threshold else "under"


def resettle_event(conn, event_id: str) -> dict:
    """Recompute settlements after a corrected final score."""
    event = conn.execute(
        "SELECT id, sport, home_score, away_score FROM events WHERE id = ?", (event_id,)
    ).fetchone()
    if not event or event["home_score"] is None or event["away_score"] is None:
        return {"event_id": event_id, "updated": 0}
    rows = conn.execute(
        "SELECT p.id, p.market, p.selection, p.line, p.probability, p.confidence "
        "FROM predictions p JOIN settlements s ON s.prediction_id = p.id "
        "WHERE p.event_id = ?",
        (event_id,),
    ).fetchall()
    now = db.utcnow()
    updated = 0
    with db.tx(conn):
        for row in rows:
            if row["market"] == "moneyline" and event["home_score"] == event["away_score"]:
                conn.execute("UPDATE predictions SET status = 'void' WHERE id = ?", (row["id"],))
                conn.execute("DELETE FROM settlements WHERE prediction_id = ?", (row["id"],))
                continue
            outcome = _outcome(
                row["market"], row["selection"], event["home_score"], event["away_score"], row["line"]
            )
            correct = 1 if row["selection"] == outcome else 0
            probability = float(row["probability"])
            brier = (probability - correct) ** 2
            log_loss = -math.log(
                probability if correct else max(1e-12, 1 - probability)
            )
            conn.execute(
                "UPDATE settlements SET outcome = ?, correct = ?, brier_component = ?, "
                "log_loss_component = ?, settled_at = ? WHERE prediction_id = ?",
                (outcome, correct, brier, log_loss, now, row["id"]),
            )
            confident = float(row["confidence"] or 0) >= 0.25
            taxonomy = f"{'correct' if correct else 'incorrect'}_{'high' if confident else 'low'}_confidence"
            notes = json.dumps(
                {
                    "market": row["market"],
                    "selection": row["selection"],
                    "probability": round(probability, 4),
                    "outcome": outcome,
                }
            )
            conn.execute(
                "UPDATE debriefs SET taxonomy = ?, notes = ?, created_at = ? WHERE prediction_id = ?",
                (taxonomy, notes, now, row["id"]),
            )
            conn.execute(
                "UPDATE predictions SET status = 'settled' WHERE id = ?", (row["id"],)
            )
            updated += 1
        if updated:
            conn.execute(
                "INSERT OR REPLACE INTO outcomes "
                "(event_id, sport, home_score, away_score, total_goals, winner, settled_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (
                    event_id,
                    event["sport"],
                    event["home_score"],
                    event["away_score"],
                    event["home_score"] + event["away_score"],
                    "home" if event["home_score"] > event["away_score"] else "away",
                    now,
                ),
            )
    log.info("resettled", extra={"status": "ok", "event_id": f"{event_id}:{updated}"})
    return {"event_id": event_id, "updated": updated}


def settle(conn) -> dict:
    rows = conn.execute(
        """
        SELECT p.id, p.event_id, p.market, p.selection, p.line, p.probability, p.confidence,
               e.home_score, e.away_score, e.sport
        FROM predictions p
        JOIN events e ON e.id = p.event_id
        WHERE e.is_final = 1 AND e.home_score IS NOT NULL
          AND p.status IN ('published', 'unresolved')
          AND NOT EXISTS (SELECT 1 FROM settlements s WHERE s.prediction_id = p.id)
        """
    ).fetchall()

    settled = 0
    now = db.utcnow()
    with db.tx(conn):
        for row in rows:
            if row["market"] == "moneyline" and row["home_score"] == row["away_score"]:
                conn.execute("UPDATE predictions SET status = 'void' WHERE id = ?", (row["id"],))
                continue
            outcome = _outcome(row["market"], row["selection"], row["home_score"], row["away_score"], row["line"])
            correct = 1 if row["selection"] == outcome else 0
            p = float(row["probability"])
            brier = (p - correct) ** 2
            log_loss = -math.log(p if correct else max(1e-12, 1 - p))
            conn.execute(
                "INSERT OR IGNORE INTO settlements (prediction_id, outcome, correct, brier_component, log_loss_component, settled_at) VALUES (?,?,?,?,?,?)",
                (row["id"], outcome, correct, brier, log_loss, now),
            )
            conn.execute("UPDATE predictions SET status = 'settled' WHERE id = ?", (row["id"],))
            confident = float(row["confidence"] or 0) >= 0.25
            taxonomy = f"{'correct' if correct else 'incorrect'}_{'high' if confident else 'low'}_confidence"
            conn.execute(
                "INSERT INTO debriefs (prediction_id, taxonomy, notes, created_at) VALUES (?,?,?,?)",
                (
                    row["id"],
                    taxonomy,
                    json.dumps(
                        {
                            "market": row["market"],
                            "selection": row["selection"],
                            "probability": round(p, 4),
                            "outcome": outcome,
                        }
                    ),
                    now,
                ),
            )
            conn.execute(
                "INSERT OR REPLACE INTO outcomes (event_id, sport, home_score, away_score, total_goals, winner, settled_at) VALUES (?,?,?,?,?,?,?)",
                (
                    row["event_id"],
                    row["sport"],
                    row["home_score"],
                    row["away_score"],
                    row["home_score"] + row["away_score"],
                    "home" if row["home_score"] > row["away_score"] else "away",
                    now,
                ),
            )
            game.resolve_clock(conn, "settle", f"{row['event_id']}:{row['market']}")
            conn.execute(
                "UPDATE vetting_queue SET status = 'closed' WHERE prediction_id = ? AND status = 'open'",
                (row["id"],),
            )
            settled += 1

        conn.execute(
            "UPDATE predictions SET status = 'skipped' WHERE status = 'abstain' "
            "AND event_id IN (SELECT id FROM events WHERE is_final = 1)"
        )

    log.info("settled", extra={"status": "ok", "event_id": str(settled)})
    return {"settled": settled}
