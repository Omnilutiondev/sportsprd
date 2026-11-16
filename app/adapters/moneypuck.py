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


def season_year(day: date | None = None) -> int:
    day = day or date.today()
    return day.year if day.month >= 9 else day.year - 1


def _rows(name: str, season: int) -> list[dict]:
    resp = requests.get(BASE.format(season=season, name=name), timeout=30)
    resp.raise_for_status()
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
