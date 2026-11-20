from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

import requests

from .. import db
from ..config import settings
from ..services.common import parse_iso as _parse
from ..services.tennis_geo import classify as classify_tournament
from ..services.tennis_geo import region_for_country
from .odds import _resolve_player

log = logging.getLogger("sportsprd.livetennis")

BASE = "https://api.livetennisapi.com/api/public/v1"
SOURCE = "livetennis"
LICENSE = "Live Tennis API - free tier, internal use"
HISTORY_SINCE = "2026-05-25"


def configured() -> bool:
    return bool(settings.livetennis_api_key)


def _get(path: str, params: dict | None = None, timeout: int = 30) -> dict:
    resp = requests.get(
        f"{BASE}{path}",
        headers={"X-API-Key": settings.livetennis_api_key, "Accept": "application/json"},
        params=params or {},
        timeout=timeout,
    )
    resp.raise_for_status()
    return resp.json()


def _rows(payload: dict) -> list[dict]:
    data = payload.get("data")
    return data if isinstance(data, list) else []


def _tournament_geo(conn, name: str) -> tuple[str, str | None]:
    if not name:
        return "Global", None
    key = name.strip().lower()
    for prefix in ("atp ", "wta "):
        if key.startswith(prefix):
            key = key[len(prefix) :]
    row = conn.execute(
        "SELECT country FROM tennis_tournaments WHERE lower(name) = ? OR lower(name) = ? "
        "ORDER BY updated_at DESC LIMIT 1",
        (name.strip().lower(), key),
    ).fetchone()
    if row and row["country"]:
        return region_for_country(row["country"]) or ("Global", None)
    static = classify_tournament(name)
    return static if static else ("Global", None)


def refresh_tournaments(conn) -> dict:
    stored = 0
    for tour in ("atp", "wta"):
        offset = 0
        for _ in range(5):
            payload = _get("/tournaments", {"tour": tour, "limit": 200, "offset": offset})
            rows = _rows(payload)
            if not rows:
                break
            now = db.utcnow()
            with db.tx(conn):
                for row in rows:
                    conn.execute(
                        "INSERT INTO tennis_tournaments (id, name, tour, city, country, surface, tier, updated_at) "
                        "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                        "name = excluded.name, tour = excluded.tour, city = excluded.city, "
                        "country = excluded.country, surface = excluded.surface, tier = excluded.tier, "
                        "updated_at = excluded.updated_at",
                        (
                            str(row.get("id")),
                            (row.get("name") or "").strip(),
                            row.get("tour"),
                            row.get("city"),
                            (row.get("country") or "").upper() or None,
                            row.get("surface"),
                            row.get("tier"),
                            now,
                        ),
                    )
                    stored += 1
            if not (payload.get("meta") or {}).get("has_more"):
                break
            offset += 200
            time.sleep(0.2)
    return {"stored": stored}


def _player(conn, league: str, player: dict, now: str) -> str | None:
    name = (player.get("name") or "").strip()
    if not name:
        return None
    existing = conn.execute(
        "SELECT id FROM teams WHERE sport = 'tennis' AND league = ? AND lower(name) = lower(?)",
        (league, name),
    ).fetchone()
    if existing:
        return existing["id"]
    resolved = _resolve_player(conn, league, name)
    if resolved:
        return resolved["id"]
    player_id = player.get("id")
    if player_id is None:
        return None
    team_id = f"livetennis-{player_id}"
    conn.execute(
        "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) "
        "VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name = excluded.name, updated_at = excluded.updated_at",
        (team_id, "tennis", league, name, None, SOURCE, now),
    )
    return team_id


def _find_event(conn, home_id: str, away_id: str, start: datetime):
    rows = conn.execute(
        "SELECT id, start_time_utc, is_final, source FROM events WHERE sport = 'tennis' "
        "AND ((home_team_id = ? AND away_team_id = ?) OR (home_team_id = ? AND away_team_id = ?))",
        (home_id, away_id, away_id, home_id),
    ).fetchall()
    for row in rows:
        try:
            gap = abs((_parse(row["start_time_utc"]) - start).total_seconds())
        except ValueError:
            continue
        if gap <= 36 * 3600:
            return row
    return None


def _score_detail(games: list, sets: list | None = None) -> str:
    parts = []
    valid = True
    for game in games:
        if not isinstance(game, list) or len(game) < 2:
            continue
        if game[0] == game[1]:
            valid = False
        parts.append(f"{game[0]}-{game[1]}")
    if parts and valid:
        return " ".join(parts)
    if sets and len(sets) >= 2:
        return f"{sets[0]}-{sets[1]} sets"
    return " ".join(parts)


def _process_history(conn, league: str, rows: list[dict]) -> tuple[int, int]:
    inserted = updated = 0
    now = db.utcnow()
    with db.tx(conn):
        for row in rows:
            if row.get("is_doubles") or (row.get("draw") or "").lower() == "doubles":
                continue
            if (row.get("outcome") or "").lower() != "completed":
                continue
            winner = row.get("winner")
            if winner not in (1, 2):
                continue
            players = row.get("players") or {}
            p1, p2 = players.get("p1") or {}, players.get("p2") or {}
            home_id = _player(conn, league, p1, now)
            away_id = _player(conn, league, p2, now)
            if not home_id or not away_id or home_id == away_id:
                continue
            start_raw = row.get("scheduled_time")
            if not start_raw:
                continue
            try:
                start = _parse(start_raw)
            except ValueError:
                continue
            event = _find_event(conn, home_id, away_id, start)
            home_score, away_score = (1, 0) if winner == 1 else (0, 1)
            score = row.get("score") or {}
            detail = _score_detail(score.get("games") or [], score.get("sets"))
            if event:
                if not event["is_final"]:
                    conn.execute(
                        "UPDATE events SET home_score = ?, away_score = ?, status = 'final', is_final = 1, "
                        "score_detail = ?, updated_at = ? WHERE id = ?",
                        (home_score, away_score, detail, now, event["id"]),
                    )
                    updated += 1
                elif event["source"] == SOURCE:
                    conn.execute(
                        "UPDATE events SET score_detail = ?, updated_at = ? WHERE id = ?",
                        (detail, now, event["id"]),
                    )
                continue
            tournament = (row.get("tournament") or "").strip()
            region, country = _tournament_geo(conn, tournament)
            start_s = start.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
            conn.execute(
                "INSERT INTO events (id, sport, league, competition_id, region, country, season, start_time_utc, "
                "home_team_id, away_team_id, venue, status, is_final, home_score, away_score, score_detail, "
                "surface, round, source, source_url, license, ingested_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    f"livetennis-{row.get('id')}",
                    "tennis",
                    league.upper(),
                    league,
                    region,
                    country,
                    str(start.year),
                    start_s,
                    home_id,
                    away_id,
                    tournament or None,
                    "final",
                    1,
                    home_score,
                    away_score,
                    detail,
                    row.get("surface"),
                    row.get("round"),
                    SOURCE,
                    "https://livetennisapi.com",
                    LICENSE,
                    now,
                    now,
                ),
            )
            inserted += 1
    return inserted, updated


def refresh_history(conn, since: str = HISTORY_SINCE, max_pages: int = 15) -> dict:
    inserted = updated = 0
    errors: list[str] = []
    for tour in ("atp", "wta"):
        offset = 0
        for _ in range(max_pages):
            try:
                payload = _get(
                    "/history/matches",
                    {"tour": tour, "limit": 200, "offset": offset},
                )
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{tour}: {str(exc)[:120]}")
                break
            rows = _rows(payload)
            if not rows:
                break
            recent = [row for row in rows if (row.get("scheduled_time") or "")[:10] >= since]
            added, changed = _process_history(conn, tour, recent)
            inserted += added
            updated += changed
            if not recent:
                break
            if not (payload.get("meta") or {}).get("has_more"):
                break
            offset += 200
            time.sleep(0.2)
    return {"inserted": inserted, "updated": updated, "errors": errors[:3]}


def refresh(conn) -> dict:
    if not configured():
        return {"skipped": "no api key"}
    out = {}
    try:
        out["tournaments"] = refresh_tournaments(conn)
    except Exception as exc:  # noqa: BLE001
        out["tournaments"] = {"error": str(exc)[:200]}
    if settings.livetennis_history_mode == "off":
        out["history"] = {"skipped": "disabled; history endpoint is 403 on the free tier"}
    else:
        try:
            out["history"] = refresh_history(conn)
        except Exception as exc:  # noqa: BLE001
            out["history"] = {"error": str(exc)[:200]}
    log.info("livetennis_refresh", extra={"status": "ok", "event_id": str(out)})
    return out
