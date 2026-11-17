from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests

from .. import db

log = logging.getLogger("sportsprd.hockey_europe")

LICENSE = "League public API - internal use only"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}

SHL_LAYOUT = "https://www.shl.se/api/statistics-v2/layout-info"
SHL_SCHEDULE = "https://www.shl.se/api/sports-v2/game-schedule"
LIIGA_SCHEDULE = "https://liiga.fi/api/v2/schedule"
DEL_SCHEDULE = "https://s3.eu-west-1.amazonaws.com/de.hokejovyzapis.cz/league-matches/{season}/1.json"

BERLIN = ZoneInfo("Europe/Berlin")


def _get(url: str, params: dict | None = None) -> dict:
    resp = requests.get(url, params=params or {}, headers=UA, timeout=60)
    resp.raise_for_status()
    return resp.json()


def _iso(value: str) -> str:
    text = value.replace(" ", "T")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _team(conn, league: str, team_key: str, name: str, now: str) -> str:
    team_id = f"{league}-{team_key}"
    conn.execute(
        "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) "
        "VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
        "name = excluded.name, abbreviation = excluded.abbreviation, updated_at = excluded.updated_at",
        (team_id, "hockey", league, name, team_key[:8].upper(), "hockey-europe", now),
    )
    return team_id


def _upsert(
    conn,
    *,
    event_id: str,
    league: str,
    competition_id: str,
    country: str,
    season: str,
    start: str,
    home_id: str,
    away_id: str,
    venue: str | None,
    final: bool,
    home_score: int | None,
    away_score: int | None,
    detail: dict,
    source_url: str,
    now: str,
) -> bool:
    values = (
        start,
        "final" if final else "scheduled",
        1 if final else 0,
        home_score,
        away_score,
        json.dumps(detail),
        venue,
        competition_id,
        "Europe",
        country,
        now,
    )
    existing = conn.execute("SELECT id FROM events WHERE id = ?", (event_id,)).fetchone()
    if existing:
        conn.execute(
            "UPDATE events SET start_time_utc = ?, status = ?, is_final = ?, home_score = ?, away_score = ?, "
            "score_detail = ?, venue = COALESCE(?, venue), competition_id = ?, region = ?, country = ?, "
            "updated_at = ? WHERE id = ?",
            (*values, event_id),
        )
        return False
    conn.execute(
        "INSERT INTO events (id, sport, league, competition_id, region, country, season, start_time_utc, "
        "home_team_id, away_team_id, venue, status, is_final, home_score, away_score, score_detail, "
        "source, source_url, license, ingested_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            event_id,
            "hockey",
            league,
            competition_id,
            "Europe",
            country,
            season,
            start,
            home_id,
            away_id,
            venue,
            "final" if final else "scheduled",
            1 if final else 0,
            home_score,
            away_score,
            json.dumps(detail),
            "hockey-europe",
            source_url,
            LICENSE,
            now,
            now,
        ),
    )
    return True


def _shl_games() -> list[tuple[int, str, str, str]]:
    layout = _get(SHL_LAYOUT)
    rows = (layout[0] if layout else {}).get("originalSeasonSeriesGameTypeTeams") or []
    seasons = {}
    for row in rows:
        season = row.get("season") or {}
        series = row.get("series") or {}
        game_type = row.get("gameType") or {}
        code = str(season.get("code") or "")
        if series.get("code") == "SHL" and game_type.get("code") == "regular" and code.isdigit():
            seasons[int(code)] = (season["uuid"], series["uuid"], game_type["uuid"])
    current = datetime.now(timezone.utc).year
    selected = sorted(year for year in seasons if current - 5 <= year <= current)
    out = []
    for year in selected:
        season_uuid, series_uuid, game_type_uuid = seasons[year]
        payload = _get(
            SHL_SCHEDULE,
            {
                "seasonUuid": season_uuid,
                "seriesUuid": series_uuid,
                "gameTypeUuid": game_type_uuid,
            },
        )
        for game in payload.get("gameInfo") or []:
            home = game.get("homeTeamInfo") or {}
            away = game.get("awayTeamInfo") or {}
            if not home.get("code") or not away.get("code"):
                continue
            out.append((year, game, home, away))
    return out


def refresh_shl(conn, now: str | None = None) -> dict:
    now = now or db.utcnow()
    inserted = updated = 0
    with db.tx(conn):
        for year, game, home, away in _shl_games():
            home_name = (home.get("names") or {}).get("full") or home.get("code")
            away_name = (away.get("names") or {}).get("full") or away.get("code")
            home_id = _team(conn, "SHL", home["code"], home_name, now)
            away_id = _team(conn, "SHL", away["code"], away_name, now)
            final = game.get("state") == "post-game"
            detail = {
                "source": "shl",
                "overtime": bool(game.get("overtime")),
                "shootout": bool(game.get("shootout")),
                "round": game.get("roundNumber"),
            }
            if _upsert(
                conn,
                event_id=f"shl-{game.get('uuid')}",
                league="SHL",
                competition_id="shl",
                country="SE",
                season=f"{year}{year + 1}",
                start=_iso(game["rawStartDateTime"]),
                home_id=home_id,
                away_id=away_id,
                venue=game.get("venueName"),
                final=final,
                home_score=home.get("score") if final else None,
                away_score=away.get("score") if final else None,
                detail=detail,
                source_url="https://www.shl.se/",
                now=now,
            ):
                inserted += 1
            else:
                updated += 1
    log.info("shl_refresh", extra={"status": "ok", "event_id": str(inserted)})
    return {"inserted": inserted, "updated": updated}


def refresh_liiga(conn, now: str | None = None) -> dict:
    now = now or db.utcnow()
    current_end = datetime.now(timezone.utc).year + (1 if datetime.now(timezone.utc).month >= 8 else 0)
    inserted = updated = 0
    with db.tx(conn):
        for end_year in range(current_end - 4, current_end + 1):
            payload = _get(LIIGA_SCHEDULE, {"season": end_year, "tournament": "runkosarja"})
            for game in payload:
                home_key = str(game.get("homeTeamId") or "").split(":")[-1]
                away_key = str(game.get("awayTeamId") or "").split(":")[-1]
                if not home_key or not away_key:
                    continue
                home_id = _team(conn, "Liiga", home_key, game["homeTeamName"], now)
                away_id = _team(conn, "Liiga", away_key, game["awayTeamName"], now)
                final = bool(game.get("ended"))
                detail = {
                    "source": "liiga",
                    "xg_home": game.get("expectedHomeTeamGoals"),
                    "xg_away": game.get("expectedAwayTeamGoals"),
                    "finished_type": game.get("finishedType"),
                }
                if _upsert(
                    conn,
                    event_id=f"liiga-{end_year}-{game.get('id')}",
                    league="Liiga",
                    competition_id="liiga",
                    country="FI",
                    season=f"{end_year - 1}{end_year}",
                    start=_iso(game["start"]),
                    home_id=home_id,
                    away_id=away_id,
                    venue=(game.get("iceRink") or {}).get("name"),
                    final=final,
                    home_score=game.get("homeTeamGoals") if final else None,
                    away_score=game.get("awayTeamGoals") if final else None,
                    detail=detail,
                    source_url="https://liiga.fi/",
                    now=now,
                ):
                    inserted += 1
                else:
                    updated += 1
    log.info("liiga_refresh", extra={"status": "ok", "event_id": str(inserted)})
    return {"inserted": inserted, "updated": updated}


def refresh_del(conn, now: str | None = None) -> dict:
    now = now or db.utcnow()
    current = datetime.now(timezone.utc).year
    inserted = updated = 0
    with db.tx(conn):
        for year in range(current - 4, current + 1):
            payload = _get(DEL_SCHEDULE.format(season=year))
            for game in payload.get("matches") or []:
                home = game.get("home") or {}
                away = game.get("guest") or {}
                if not home.get("id") or not away.get("id"):
                    continue
                home_id = _team(conn, "DEL", str(home["id"]), home.get("name") or str(home["id"]), now)
                away_id = _team(conn, "DEL", str(away["id"]), away.get("name") or str(away["id"]), now)
                final = game.get("status") == "AFTER_MATCH"
                score = ((game.get("results") or {}).get("score") or {}).get("final") or {}
                detail = {
                    "source": "del",
                    "overtime": bool((game.get("results") or {}).get("extra_time")),
                    "shootout": bool((game.get("results") or {}).get("shooting")),
                    "round": game.get("round"),
                }
                if _upsert(
                    conn,
                    event_id=f"del-{game.get('id')}",
                    league="DEL",
                    competition_id="del",
                    country="DE",
                    season=f"{year}{year + 1}",
                    start=_berlin_to_utc(game["start_date"]),
                    home_id=home_id,
                    away_id=away_id,
                    venue=None,
                    final=final,
                    home_score=score.get("score_home") if final else None,
                    away_score=score.get("score_guest") if final else None,
                    detail=detail,
                    source_url="https://www.del.org/",
                    now=now,
                ):
                    inserted += 1
                else:
                    updated += 1
    log.info("del_refresh", extra={"status": "ok", "event_id": str(inserted)})
    return {"inserted": inserted, "updated": updated}


def _berlin_to_utc(value: str) -> str:
    parsed = datetime.fromisoformat(value).replace(tzinfo=BERLIN)
    return parsed.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def refresh(conn, now: str | None = None) -> dict:
    now = now or db.utcnow()
    out = {}
    for name, fn in (("shl", refresh_shl), ("liiga", refresh_liiga), ("del", refresh_del)):
        try:
            out[name] = fn(conn, now)
        except Exception as exc:  # noqa: BLE001
            out[name] = {"error": str(exc)[:200]}
    return out
