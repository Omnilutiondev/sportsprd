from __future__ import annotations

import csv
import io
import logging
from datetime import date

import requests

from .. import db
from ..services import game

log = logging.getLogger("sportsprd.moneypuck")

BASE = "https://moneypuck.com/moneypuck/playerData/seasonSummary/{season}/regular/{name}.csv"
SOURCE = "moneypuck"
LICENSE = "MoneyPuck open data"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )
}


def season_year(day: date | None = None) -> int:
    day = day or date.today()
    return day.year if day.month >= 9 else day.year - 1


def _rows(name: str, season: int) -> list[dict]:
    resp = requests.get(
        BASE.format(season=season, name=name), headers=HEADERS, timeout=30
    )
    resp.raise_for_status()
    if "Data License" in resp.text[:500] or "<html" in resp.text[:200].lower():
        raise RuntimeError("moneypuck returned the data-license page")
    return list(csv.DictReader(io.StringIO(resp.text)))


def _float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def team_stats(season: int) -> dict:
    teams = {}
    for row in _rows("teams", season):
        if row.get("situation") != "5on5":
            continue
        team = row.get("team")
        if not team:
            continue
        teams[team] = {
            "name": row.get("name") or team,
            "games_played": _float(row.get("games_played")),
            "xgoals_pct": _float(row.get("xGoalsPercentage")),
            "corsi_pct": _float(row.get("corsiPercentage")),
            "fenwick_pct": _float(row.get("fenwickPercentage")),
            "xgoals_for": _float(row.get("xGoalsFor")),
            "xgoals_against": _float(row.get("xGoalsAgainst")),
            "goals_for": _float(row.get("goalsFor")),
            "goals_against": _float(row.get("goalsAgainst")),
        }
    return teams


def goalie_stats(season: int) -> dict:
    by_team: dict[str, dict] = {}
    for row in _rows("goalies", season):
        if row.get("situation") not in ("all", "5on5"):
            continue
        team = row.get("team")
        if not team:
            continue
        games = _float(row.get("games_played")) or 0.0
        xgoals = _float(row.get("xGoals"))
        goals = _float(row.get("goals"))
        ongoal = _float(row.get("ongoal"))
        if xgoals is None or goals is None:
            continue
        current = by_team.get(team)
        if current and current["games_played"] >= games:
            continue
        by_team[team] = {
            "name": row.get("name") or "Goalie",
            "games_played": games,
            "gsae": round(xgoals - goals, 2),
            "save_pct": round(1 - goals / ongoal, 4) if ongoal else None,
        }
    return by_team


def refresh_history(conn, seasons: list[int] | None = None) -> dict:
    """Backfill prior-season team and goalie quality for point-in-time features."""
    target = seasons or list(range(2018, season_year()))
    rows = []
    loaded = []
    for season in target:
        try:
            teams = team_stats(season)
            goalies = goalie_stats(season)
        except Exception as exc:  # noqa: BLE001
            log.warning("moneypuck_history_failed", extra={"season": season, "error": str(exc)[:120]})
            continue
        if not teams:
            continue
        loaded.append(season)
        for team, stats in teams.items():
            goalie = goalies.get(team) or {}
            rows.append(
                (
                    season,
                    team,
                    stats.get("xgoals_pct"),
                    stats.get("corsi_pct"),
                    stats.get("goals_for"),
                    stats.get("goals_against"),
                    goalie.get("gsae"),
                    goalie.get("save_pct"),
                    db.utcnow(),
                )
            )
    if not rows:
        return {"seasons": [], "teams": 0, "error": "no historical rows"}
    with db.tx(conn):
        conn.executemany(
            "INSERT OR REPLACE INTO hockey_team_seasons "
            "(season, team, xgoals_pct, corsi_pct, goals_for, goals_against, gsae, save_pct, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            rows,
        )
    result = {"seasons": loaded, "teams": len(rows)}
    game.set_fact(conn, "moneypuck_history", result)
    return result


def refresh(conn) -> dict:
    season = season_year()
    teams = team_stats(season)
    goalies = goalie_stats(season)
    if not teams or not goalies:
        return {"season": season, "teams": len(teams), "goalies": len(goalies), "error": "empty payload"}
    game.set_fact(conn, "moneypuck_team_stats", {"season": season, "as_of": db.utcnow(), "teams": teams})
    game.set_fact(conn, "moneypuck_goalie_stats", {"season": season, "as_of": db.utcnow(), "goalies": goalies})
    log.info("moneypuck_refresh", extra={"status": "ok", "event_id": str(len(teams))})
    return {"season": season, "teams": len(teams), "goalies": len(goalies)}
