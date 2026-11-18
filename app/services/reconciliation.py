from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from .. import db
from . import game

log = logging.getLogger("sportsprd.reconciliation")

DEFAULT_GRACE_HOURS = 12


def expire_unresolved(conn, grace_hours: int = DEFAULT_GRACE_HOURS) -> dict:
    """Move stale published predictions to unresolved without losing late results."""
    cutoff = (
        datetime.now(timezone.utc) - timedelta(hours=grace_hours)
    ).isoformat().replace("+00:00", "Z")
    rows = conn.execute(
        """
        SELECT p.id, p.event_id, p.market, p.sport, e.source, e.start_time_utc
        FROM predictions p JOIN events e ON e.id = p.event_id
        WHERE p.status = 'published' AND e.is_final = 0
          AND e.start_time_utc < ?
        ORDER BY e.start_time_utc
        """,
        (cutoff,),
    ).fetchall()
    by_sport: dict[str, int] = {}
    by_source: dict[str, int] = {}
    with db.tx(conn):
        for row in rows:
            reason = f"no final result after {grace_hours}h"
            conn.execute(
                "UPDATE predictions SET status = 'unresolved', abstain_reason = ? WHERE id = ?",
                (reason, row["id"]),
            )
            game.resolve_clock(conn, "settle", f"{row['event_id']}:{row['market']}")
            by_sport[row["sport"]] = by_sport.get(row["sport"], 0) + 1
            by_source[row["source"]] = by_source.get(row["source"], 0) + 1
    result = {
        "expired": len(rows),
        "grace_hours": grace_hours,
        "by_sport": by_sport,
        "by_source": by_source,
    }
    log.info("unresolved_expired", extra={"status": "ok", "event_id": str(len(rows))})
    return result


def close_orphan_clocks(conn) -> dict:
    """Close settle clocks that no longer have a prediction waiting on them."""
    rows = conn.execute(
        "SELECT id, subject FROM clocks WHERE kind = 'settle' AND status IN ('pending', 'breached')"
    ).fetchall()
    closed = 0
    with db.tx(conn):
        for row in rows:
            event_id, _, market = row["subject"].partition(":")
            waiting = conn.execute(
                "SELECT 1 FROM predictions WHERE event_id = ? AND market = ? "
                "AND status IN ('published', 'unresolved') LIMIT 1",
                (event_id, market),
            ).fetchone()
            if waiting:
                continue
            conn.execute(
                "UPDATE clocks SET status = 'met', updated_at = ? WHERE id = ?",
                (db.utcnow(), row["id"]),
            )
            closed += 1
    return {"closed": closed, "open": len(rows) - closed}
