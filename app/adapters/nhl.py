from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta, timezone
from typing import Iterable

import requests

from .. import db
from ..config import settings
from ..services import game, journal

log = logging.getLogger("sportsprd.nhl")

SOURCE = "nhl-api"
LICENSE = "NHL public API terms"
FINAL_STATES = {"OFF", "FINAL"}
LIVE_STATES = {"LIVE", "CRIT"}


STATS_URL = "https://api.nhle.com/stats/rest/en/team/summary"


def season_id(day: date | None = None) -> int:
    day = day or date.today()
    start = day.year if day.month >= 7 else day.year - 1
    return int(f"{start}{start + 1}")


def team_summary(season: int | None = None) -> dict:
    season = season or season_id()
    resp = requests.get(STATS_URL, params={"cayenneExp": f"seasonId={season}"}, timeout=25)
    resp.raise_for_status()
    rows = resp.json().get("data") or []
    teams = {}
    for row in rows:
        teams[f"nhl-{row['teamId']}"] = {
            "name": row["teamFullName"],
            "power_play_pct": row["powerPlayPct"],
            "penalty_kill_pct": row["penaltyKillPct"],
            "shots_for_pg": row["shotsForPerGame"],
            "shots_against_pg": row["shotsAgainstPerGame"],
            "goals_for_pg": row["goalsForPerGame"],
            "goals_against_pg": row["goalsAgainstPerGame"],
            "games_played": row["gamesPlayed"],
            "point_pct": row["pointPct"],
        }
    if teams:
        def rank(key: str, reverse: bool) -> dict[str, int]:
            order = sorted(teams, key=lambda tid: teams[tid][key], reverse=reverse)
            return {tid: i + 1 for i, tid in enumerate(order)}

        pp = rank("power_play_pct", True)
        pk = rank("penalty_kill_pct", True)
        sf = rank("shots_for_pg", True)
        sa = rank("shots_against_pg", False)
        pt = rank("point_pct", True)
        for tid, row in teams.items():
            row["power_play_rank"] = pp[tid]
            row["penalty_kill_rank"] = pk[tid]
            row["shots_for_rank"] = sf[tid]
            row["shots_against_rank"] = sa[tid]
            row["point_pct_rank"] = pt[tid]
    return teams


def refresh_team_stats(conn) -> dict:
    season = season_id()
    teams = team_summary(season)
    game.set_fact(conn, "nhl_team_stats", {"season": season, "teams": teams})
    return {"season": season, "teams": len(teams)}


class NHLClient:
    def __init__(self, base: str | None = None, pause: float = 0.15) -> None:
        self.base = (base or settings.nhl_api_base).rstrip("/")
        self.pause = pause
        self.on_attempt = None
        self.session = requests.Session()
        self.session.headers.update(
            {"User-Agent": "sportsprd/0.1 (data ingestion; contact via site)", "Accept": "application/json"}
        )

    def _get(self, path: str) -> dict:
        url = f"{self.base}{path}"
        last: Exception | None = None
        started = time.perf_counter()
        for attempt in range(3):
            try:
                resp = self.session.get(url, timeout=20)
                if resp.status_code == 200:
                    if self.on_attempt:
                        self.on_attempt(path, "ok", int((time.perf_counter() - started) * 1000), None)
                    return resp.json()
                last = RuntimeError(f"HTTP {resp.status_code} for {url}")
            except Exception as exc:  # noqa: BLE001
                last = exc
            time.sleep(0.6 * (attempt + 1))
        if self.on_attempt:
            self.on_attempt(path, "error", int((time.perf_counter() - started) * 1000), str(last)[:200])
        raise RuntimeError(f"NHL request failed: {last}")

    def schedule(self, day: str | date) -> dict:
        value = day.isoformat() if isinstance(day, date) else day
        return self._get(f"/v1/schedule/{value}")


def _team_row(team: dict, now: str) -> tuple:
    name = team.get("commonName", {}).get("default") or team.get("abbrev", "")
    return (
        f"nhl-{team['id']}",
        "hockey",
        "NHL",
        name,
        team.get("abbrev"),
        SOURCE,
        "https://api-web.nhle.com",
        LICENSE,
        now,
    )


def _event_row(game: dict, now: str) -> tuple | None:
    state = game.get("gameState", "")
    if "homeTeam" not in game or "awayTeam" not in game:
        return None
    final = 1 if state in FINAL_STATES else 0
    home_score = game["homeTeam"].get("score") if final else None
    away_score = game["awayTeam"].get("score") if final else None
    status = "final" if final else ("live" if state in LIVE_STATES else "scheduled")
    return (
        f"nhl-{game['id']}",
        "hockey",
        "NHL",
        str(game.get("season", "")),
        game["startTimeUTC"],
        f"nhl-{game['homeTeam']['id']}",
        f"nhl-{game['awayTeam']['id']}",
        (game.get("venue") or {}).get("default"),
        status,
        home_score,
        away_score,
        final,
        SOURCE,
        "https://api-web.nhle.com",
        LICENSE,
        now,
        now,
    )


def ingest_week(conn, client: NHLClient, day: str | date) -> dict:
    payload = client.schedule(day)
    now = db.utcnow()
    teams = 0
    events = 0
    finals = 0
    with db.tx(conn):
        for week_day in payload.get("gameWeek", []):
            for game in week_day.get("games", []):
                row = _event_row(game, now)
                if row is None:
                    continue
                for side in ("homeTeam", "awayTeam"):
                    conn.execute(
                        "INSERT OR REPLACE INTO teams (id, sport, league, name, abbreviation, source, source_url, license, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                        _team_row(game[side], now),
                    )
                    teams += 1
                conn.execute(
                    "INSERT OR REPLACE INTO events (id, sport, league, season, start_time_utc, home_team_id, away_team_id, venue, status, home_score, away_score, is_final, source, source_url, license, ingested_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    row,
                )
                events += 1
                finals += row[11]
    return {"events": events, "teams": teams, "finals": finals, "next": payload.get("nextStartDate")}


def backfill(conn, start: date, end: date | None = None, client: NHLClient | None = None) -> dict:
    client = client or NHLClient()
    client.on_attempt = lambda operation, status, latency_ms, detail=None: journal.record_provider_attempt(
        conn, "nhl-api", operation, status, latency_ms, detail
    )
    cursor = start
    stop = end or date.today()
    total = {"events": 0, "teams": 0, "finals": 0, "weeks": 0}
    while cursor <= stop:
        result = ingest_week(conn, client, cursor)
        total["events"] += result["events"]
        total["teams"] += result["teams"]
        total["finals"] += result["finals"]
        total["weeks"] += 1
        cursor = cursor + timedelta(days=7)
        time.sleep(client.pause)
    log.info("nhl_backfill", extra={"status": "ok", "event_id": str(total["events"])})
    return total


def fetch_upcoming(conn, client: NHLClient | None = None) -> dict:
    client = client or NHLClient()
    return backfill(conn, date.today() - timedelta(days=2), date.today() + timedelta(days=14), client)
