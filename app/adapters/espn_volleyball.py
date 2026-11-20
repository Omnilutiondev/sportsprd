from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

import requests

from .. import db

log = logging.getLogger("sportsprd.espn_volleyball")

BASE = "https://site.api.espn.com/apis/site/v2/sports/volleyball/womens-college-volleyball/scoreboard"
SOURCE = "espn"
LICENSE = "ESPN public scoreboard"
LEAGUE = "NCAA"


def _get(day: str) -> dict:
    resp = requests.get(BASE, params={"dates": day, "limit": 1000}, timeout=20)
    resp.raise_for_status()
    return resp.json()


def _iso(value: str | None) -> str | None:
    if not value:
        return value
    try:
        return (
            datetime.fromisoformat(value.replace("Z", "+00:00"))
            .astimezone(timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
    except ValueError:
        return value


def _competitors(competition: dict) -> tuple[dict | None, dict | None]:
    home = away = None
    for competitor in competition.get("competitors") or []:
        if competitor.get("homeAway") == "home":
            home = competitor
        elif competitor.get("homeAway") == "away":
            away = competitor
    return home, away


def _linescores(competitor: dict) -> list[str]:
    values = []
    for row in competitor.get("linescores") or []:
        value = row.get("displayValue", row.get("value"))
        if value is not None:
            values.append(str(value))
    return values


def _is_tbd(competitor: dict) -> bool:
    team = competitor.get("team") or {}
    name = (team.get("displayName") or team.get("name") or "").strip().upper()
    return name.startswith("TBD")


def _team(conn, competitor: dict, now: str) -> str:
    team = competitor.get("team") or {}
    team_id = f"espn-{team.get('id')}"
    conn.execute(
        "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) "
        "VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
        "name = excluded.name, abbreviation = excluded.abbreviation, updated_at = excluded.updated_at",
        (
            team_id,
            "volleyball",
            LEAGUE,
            team.get("displayName") or team.get("name") or team_id,
            team.get("abbreviation"),
            SOURCE,
            now,
        ),
    )
    return team_id


def ingest_day(conn, day: str) -> dict:
    data = _get(day)
    now = db.utcnow()
    inserted = updated = 0
    with db.tx(conn):
        for event in data.get("events") or []:
            competition = (event.get("competitions") or [{}])[0]
            home, away = _competitors(competition)
            if not home or not away:
                continue
            event_id = f"espn-vb-{event.get('id')}"
            home_tbd = _is_tbd(home)
            away_tbd = _is_tbd(away)
            existing = conn.execute(
                "SELECT is_final, start_time_utc FROM events WHERE id = ?", (event_id,)
            ).fetchone()
            if (home_tbd or away_tbd) and not existing:
                continue
            home_id = None if home_tbd else _team(conn, home, now)
            away_id = None if away_tbd else _team(conn, away, now)
            status = ((competition.get("status") or event.get("status") or {}).get("type") or {})
            final = bool(status.get("completed"))
            state = status.get("state") or ""
            label = "final" if final else ("in_progress" if state == "in" else "scheduled")
            home_score = away_score = None
            if final:
                try:
                    home_score = int(home.get("score"))
                    away_score = int(away.get("score"))
                except (TypeError, ValueError):
                    home_score = away_score = None
            start = _iso(event.get("date") or competition.get("date"))
            season = str((event.get("season") or {}).get("year") or (start or "")[:4])
            venue = (competition.get("venue") or {}).get("fullName")
            home_lines = _linescores(home)
            away_lines = _linescores(away)
            detail = json.dumps(
                {
                    "source": SOURCE,
                    "status": status.get("name"),
                    "neutral_site": bool(competition.get("neutralSite")),
                    "sets": [home.get("score"), away.get("score")] if final else None,
                    "linescores": (
                        {"home": home_lines, "away": away_lines}
                        if home_lines or away_lines
                        else None
                    ),
                }
            )
            if existing:
                # Future dates sometimes arrive with a placeholder midnight start; take the
                # first real time the provider publishes.
                new_start = start
                if existing["start_time_utc"] and start and start.endswith("T00:00Z") and not existing["start_time_utc"].endswith("T00:00Z"):
                    new_start = existing["start_time_utc"]
                conn.execute(
                    "UPDATE events SET start_time_utc = ?, status = ?, is_final = ?, home_score = ?, away_score = ?, "
                    "home_team_id = COALESCE(?, home_team_id), away_team_id = COALESCE(?, away_team_id), "
                    "score_detail = ?, venue = COALESCE(?, venue), updated_at = ? WHERE id = ?",
                    (
                        new_start,
                        label,
                        1 if final else 0,
                        home_score,
                        away_score,
                        home_id,
                        away_id,
                        detail,
                        venue,
                        now,
                        event_id,
                    ),
                )
                updated += 1
            else:
                conn.execute(
                    "INSERT INTO events (id, sport, league, season, start_time_utc, home_team_id, away_team_id, venue, "
                    "status, is_final, home_score, away_score, score_detail, source, source_url, license, ingested_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        event_id,
                        "volleyball",
                        LEAGUE,
                        season,
                        start,
                        home_id,
                        away_id,
                        venue,
                        label,
                        1 if final else 0,
                        home_score,
                        away_score,
                        detail,
                        SOURCE,
                        "https://www.espn.com/college-sports/volleyball/",
                        LICENSE,
                        now,
                        now,
                    ),
                )
                inserted += 1
    log.info("espn_volleyball_day", extra={"status": "ok", "event_id": day})
    return {"day": day, "inserted": inserted, "updated": updated}


def refresh(conn, days_back: int = 1, days_ahead: int = 7) -> dict:
    today = datetime.now(timezone.utc).date()
    inserted = updated = 0
    errors: list[str] = []
    for offset in range(-days_back, days_ahead + 1):
        day = (today + timedelta(days=offset)).strftime("%Y%m%d")
        try:
            result = ingest_day(conn, day)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{day}: {str(exc)[:120]}")
            continue
        inserted += result["inserted"]
        updated += result["updated"]
    return {"inserted": inserted, "updated": updated, "errors": errors[:3]}
