from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

import requests

from .. import db
from ..config import settings
from ..services import settlement

log = logging.getLogger("sportsprd.pandascore")

BASE = "https://api.pandascore.co"
SOURCE = "pandascore"
LICENSE = "PandaScore API - internal use only"
VIDEOGAME = "dota2"


def configured() -> bool:
    return bool(settings.pandascore_api_key)


def _get(path: str, params: dict | None = None, timeout: int = 25) -> list[dict]:
    resp = requests.get(
        f"{BASE}{path}",
        headers={"Authorization": f"Bearer {settings.pandascore_api_key}", "Accept": "application/json"},
        params=params or {},
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json()
    return data if isinstance(data, list) else []


def _slug(name: str) -> str:
    return "".join(ch for ch in (name or "").lower() if ch.isalnum())


def _team_lookup(conn) -> dict[str, str]:
    lookup = {}
    for row in conn.execute("SELECT id, name FROM teams WHERE sport = 'esports'").fetchall():
        key = _slug(row["name"])
        if key:
            lookup.setdefault(key, row["id"])
    return lookup


def _resolve(lookup: dict[str, str], name: str) -> str | None:
    key = _slug(name)
    if not key:
        return None
    if key in lookup:
        return lookup[key]
    matches = [
        (candidate, team_id)
        for candidate, team_id in lookup.items()
        if len(candidate) > 3 and (candidate in key or key in candidate)
    ]
    if matches:
        return max(matches, key=lambda pair: len(pair[0]))[1]
    return None


def _opponents(match: dict) -> tuple[dict | None, dict | None]:
    opponents = [item.get("opponent") or {} for item in match.get("opponents") or []]
    if len(opponents) < 2:
        return None, None
    return opponents[0], opponents[1]


def _best_of(match: dict) -> str | None:
    games = match.get("number_of_games")
    return f"Bo{games}" if games else None


def _league(match: dict) -> str:
    league = (match.get("league") or {}).get("name")
    serie = (match.get("serie") or {}).get("full_name") or (match.get("serie") or {}).get("name")
    return (serie or league or "Dota 2")[:80]


def _start(match: dict) -> datetime | None:
    value = match.get("begin_at") or match.get("scheduled_at")
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _find_events(conn, home_id: str, away_id: str, start: datetime, open_only: bool = False):
    query = (
        "SELECT id, start_time_utc, home_team_id, away_team_id, is_final, home_score, away_score "
        "FROM events WHERE sport = 'esports' "
        "AND ((home_team_id = ? AND away_team_id = ?) OR (home_team_id = ? AND away_team_id = ?))"
    )
    if open_only:
        query += " AND is_final = 0"
    rows = conn.execute(query, (home_id, away_id, away_id, home_id)).fetchall()
    matches = []
    for row in rows:
        try:
            gap = abs((datetime.fromisoformat(row["start_time_utc"].replace("Z", "+00:00")) - start).total_seconds())
        except ValueError:
            continue
        if gap <= 48 * 3600:
            matches.append((gap, row))
    return [row for _, row in sorted(matches, key=lambda item: item[0])]


def _find_event(conn, home_id: str, away_id: str, start: datetime, open_only: bool = False):
    matches = _find_events(conn, home_id, away_id, start, open_only=open_only)
    return matches[0] if matches else None


def refresh(conn) -> dict:
    """Upcoming Dota 2 fixtures and finished results, no prices."""
    if not configured():
        return {"skipped": "no api key"}
    lookup = _team_lookup(conn)
    now = db.utcnow()
    inserted = updated = skipped = 0
    errors: list[str] = []
    try:
        upcoming = _get(f"/{VIDEOGAME}/matches/upcoming", {"page[size]": 50})
    except Exception as exc:  # noqa: BLE001
        errors.append(str(exc)[:150])
        upcoming = []
    with db.tx(conn):
        for match in upcoming:
            home, away = _opponents(match)
            start = _start(match)
            if not home or not away or not start:
                skipped += 1
                continue
            home_id = _resolve(lookup, home.get("name") or "")
            away_id = _resolve(lookup, away.get("name") or "")
            if not home_id or not away_id:
                skipped += 1
                continue
            existing = _find_event(conn, home_id, away_id, start)
            if existing:
                skipped += 1
                continue
            event_id = f"ps-dota-{match.get('id')}"
            if conn.execute("SELECT 1 FROM events WHERE id = ?", (event_id,)).fetchone():
                skipped += 1
                continue
            start_s = start.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
            detail = json.dumps({"source": SOURCE, "best_of": _best_of(match), "pandascore_id": match.get("id")})
            conn.execute(
                "INSERT INTO events (id, sport, league, season, start_time_utc, home_team_id, away_team_id, venue, "
                "status, is_final, score_detail, source, source_url, license, ingested_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,NULL,'scheduled',0,?,?,?,?,?,?)",
                (
                    event_id,
                    "esports",
                    _league(match),
                    str(start.year),
                    start_s,
                    home_id,
                    away_id,
                    detail,
                    SOURCE,
                    "https://www.pandascore.co/dota2/matches",
                    LICENSE,
                    now,
                    now,
                ),
            )
            inserted += 1

    try:
        past = _get(f"/{VIDEOGAME}/matches/past", {"page[size]": 50, "sort": "-begin_at"})
    except Exception as exc:  # noqa: BLE001
        errors.append(str(exc)[:150])
        past = []
    corrections: list[str] = []
    with db.tx(conn):
        for match in past:
            home, away = _opponents(match)
            start = _start(match)
            if not home or not away or not start:
                continue
            home_id = _resolve(lookup, home.get("name") or "")
            away_id = _resolve(lookup, away.get("name") or "")
            if not home_id or not away_id:
                continue
            events = _find_events(conn, home_id, away_id, start)
            if not events:
                continue
            results = match.get("results") or []
            scores = {str(item.get("team_id")): item.get("score") for item in results}
            try:
                fixture_home_score = int(scores.get(str(home.get("id"))))
                fixture_away_score = int(scores.get(str(away.get("id"))))
            except (TypeError, ValueError):
                continue
            if fixture_home_score == fixture_away_score:
                continue
            for event in events:
                if event["home_team_id"] == home_id:
                    home_score, away_score = fixture_home_score, fixture_away_score
                else:
                    home_score, away_score = fixture_away_score, fixture_home_score
                changed = event["home_score"] != home_score or event["away_score"] != away_score
                if event["is_final"] and not changed:
                    continue
                conn.execute(
                    "UPDATE events SET home_score = ?, away_score = ?, status = 'final', is_final = 1, "
                    "score_detail = ?, updated_at = ? WHERE id = ?",
                    (home_score, away_score, json.dumps({"source": SOURCE, "best_of": _best_of(match)}), now, event["id"]),
                )
                updated += 1
                if event["is_final"] and changed:
                    corrections.append(event["id"])
    for event_id in corrections:
        settlement.resettle_event(conn, event_id)
    log.info("pandascore_refresh", extra={"status": "ok", "event_id": str(inserted)})
    return {"inserted": inserted, "updated": updated, "skipped": skipped, "errors": errors[:3]}
