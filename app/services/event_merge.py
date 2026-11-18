from __future__ import annotations

from datetime import datetime

from .. import db

SOURCE_RANK = {
    "pandascore": 4,
    "opendota": 3,
    "liquipedia": 2,
    "espn": 1,
}


def _start(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _score(row: dict) -> tuple[int, str]:
    start = _start(row["start_time_utc"])
    midnight = start is not None and start.hour == 0 and start.minute == 0
    source = SOURCE_RANK.get((row["source"] or "").lower(), 0)
    venue = 1 if row["venue"] else 0
    return (0 if midnight else 100) + source * 10 + venue, row["updated_at"] or ""


def merge_repeated_events(conn, now: str | None = None) -> dict:
    """Point repeated upcoming fixtures at one canonical event and unpublish the rest."""
    now = now or db.utcnow()
    rows = [
        dict(r)
        for r in conn.execute(
            "SELECT e.id, e.sport, e.home_team_id, e.away_team_id, e.start_time_utc, "
            "e.source, e.venue, e.updated_at FROM events e "
            "WHERE e.is_final = 0 AND e.start_time_utc >= ? AND e.merged_into IS NULL "
            "AND e.home_team_id NOT LIKE 'espn--%' AND e.away_team_id NOT LIKE 'espn--%'",
            (now,),
        ).fetchall()
    ]
    groups: dict[tuple, list[dict]] = {}
    for row in rows:
        start = _start(row["start_time_utc"])
        if start is None:
            continue
        key = (
            row["sport"],
            row["home_team_id"],
            row["away_team_id"],
            start.date().isoformat(),
        )
        groups.setdefault(key, []).append(row)

    merged = unpublished = 0
    with db.tx(conn):
        for group in groups.values():
            if len(group) < 2:
                continue
            group.sort(key=_score, reverse=True)
            canonical = group[0]
            canonical_start = _start(canonical["start_time_utc"])
            for row in group[1:]:
                row_start = _start(row["start_time_utc"])
                if canonical_start and row_start:
                    delta = abs((row_start - canonical_start).total_seconds())
                    canonical_midnight = canonical_start.hour == 0 and canonical_start.minute == 0
                    row_midnight = row_start.hour == 0 and row_start.minute == 0
                    if not (canonical_midnight or row_midnight) and delta > 6 * 3600:
                        continue
                changed = conn.execute(
                    "UPDATE events SET merged_into = ?, updated_at = ? "
                    "WHERE id = ? AND merged_into IS NULL",
                    (canonical["id"], now, row["id"]),
                )
                if not changed.rowcount:
                    continue
                merged += 1
                dropped = conn.execute(
                    "UPDATE predictions SET status = 'skipped', abstain_reason = 'merged_event', "
                    "published_at = NULL WHERE event_id = ? AND status = 'published'",
                    (row["id"],),
                )
                unpublished += dropped.rowcount

    if merged:
        from . import reconciliation

        reconciliation.close_orphan_clocks(conn)
    return {"merged": merged, "unpublished": unpublished, "groups": len(groups)}


def summary(conn, now: str | None = None) -> dict:
    now = now or db.utcnow()
    repeats = conn.execute(
        "SELECT COUNT(*) AS n FROM ("
        " SELECT sport, home_team_id, away_team_id, substr(start_time_utc, 1, 10) d, COUNT(*) c"
        " FROM events WHERE is_final = 0 AND start_time_utc >= ? AND merged_into IS NULL"
        " AND home_team_id NOT LIKE 'espn--%' AND away_team_id NOT LIKE 'espn--%'"
        " GROUP BY sport, home_team_id, away_team_id, d HAVING c > 1)",
        (now,),
    ).fetchone()["n"]
    cards = conn.execute(
        "SELECT COUNT(*) AS n FROM ("
        " SELECT p.sport, e.home_team_id, e.away_team_id, substr(e.start_time_utc, 1, 10) d, COUNT(*) c"
        " FROM predictions p JOIN events e ON e.id = p.event_id"
        " WHERE p.status = 'published' AND p.market = 'moneyline' AND e.merged_into IS NULL"
        " GROUP BY p.sport, e.home_team_id, e.away_team_id, d HAVING c > 1)"
    ).fetchone()["n"]
    placeholders = conn.execute(
        "SELECT COUNT(*) AS n FROM events e "
        "JOIN teams th ON th.id = e.home_team_id JOIN teams ta ON ta.id = e.away_team_id "
        "WHERE e.is_final = 0 AND e.start_time_utc >= ? AND e.merged_into IS NULL "
        "AND (th.name LIKE 'TBD%' OR ta.name LIKE 'TBD%')",
        (now,),
    ).fetchone()["n"]
    return {"repeat_groups": repeats, "published_pairs": cards, "placeholder_events": placeholders}
