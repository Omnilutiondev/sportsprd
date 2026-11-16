from __future__ import annotations

import json
import logging
import re
import time
import unicodedata

import requests

from ..services import game

log = logging.getLogger("sportsprd.dailyfaceoff")

BASE = "https://www.dailyfaceoff.com"
GOALIES_URL = f"{BASE}/starting-goalies"
SOURCE = "dailyfaceoff"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml",
}


def _next_data(html: str) -> dict | None:
    match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html, re.S
    )
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except ValueError:
        return None


def _get(url: str, timeout: int = 30) -> dict | None:
    response = requests.get(url, headers=HEADERS, timeout=timeout)
    response.raise_for_status()
    return _next_data(response.text)


def team_slug(name: str) -> str:
    text = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _goalie_record(row: dict, side: str) -> dict:
    prefix = f"{side}Goalie"
    return {
        "name": row.get(f"{prefix}Name"),
        "save_pct": row.get(f"{prefix}SavePercentage"),
        "gaa": row.get(f"{prefix}GoalsAgainstAvg"),
        "wins": row.get(f"{prefix}Wins"),
        "losses": row.get(f"{prefix}Losses"),
        "ot_losses": row.get(f"{prefix}OvertimeLosses"),
        "shutouts": row.get(f"{prefix}Shutouts"),
    }


def parse_goalies(data: dict | None) -> dict:
    rows = ((data or {}).get("props", {}).get("pageProps", {}) or {}).get("data") or []
    games = []
    for row in rows:
        games.append(
            {
                "date": row.get("date"),
                "date_gmt": row.get("dateGmt"),
                "time": row.get("time"),
                "home": row.get("homeTeamAbbreviation"),
                "away": row.get("awayTeamAbbreviation"),
                "home_goalie": _goalie_record(row, "home"),
                "away_goalie": _goalie_record(row, "away"),
            }
        )
    return {"games": games, "source_url": GOALIES_URL}


def parse_teams(data: dict | None) -> dict[str, str]:
    found: list[dict] = []

    def walk(node) -> None:
        if isinstance(node, dict):
            if node.get("teamAbbreviation") and node.get("team") and node.get("teamName"):
                found.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data or {})
    return {
        row["teamAbbreviation"]: row["team"]
        for row in found
        if row["teamAbbreviation"] and row["team"]
    }


def _group(players: list[dict], category: str, group: str) -> list[dict]:
    return [
        {
            "name": player.get("name"),
            "position": player.get("positionIdentifier"),
            "injury": player.get("injuryStatus"),
            "gtd": bool(player.get("gameTimeDecision")),
        }
        for player in players
        if player.get("categoryIdentifier") == category and player.get("groupIdentifier") == group
    ]


def parse_lines(data: dict | None) -> dict | None:
    combos = ((data or {}).get("props", {}).get("pageProps", {}) or {}).get("combinations")
    if not combos:
        return None
    players = combos.get("players") or []
    return {
        "team": combos.get("teamAbbreviation"),
        "name": combos.get("teamName"),
        "updated_at": combos.get("updatedAt"),
        "source": combos.get("sourceName"),
        "forward1": _group(players, "ev", "f1"),
        "defense1": _group(players, "ev", "d1"),
        "pp1": _group(players, "pp", "pp1"),
        "goalies": _group(players, "ev", "g"),
        "injuries": _group(players, "oi", "ir"),
    }


def fetch_goalies() -> dict:
    data = _get(GOALIES_URL)
    parsed = parse_goalies(data)
    if not parsed["games"]:
        raise ValueError("no goalie rows")
    return parsed


def fetch_lines(slug: str) -> dict | None:
    data = _get(f"{BASE}/teams/{slug}/line-combinations")
    return parse_lines(data)


def refresh(conn, throttle: float = 0.4) -> dict:
    goalies = fetch_goalies()
    try:
        team_index = parse_teams(_get(f"{BASE}/teams"))
    except Exception as exc:  # noqa: BLE001
        log.warning("dailyfaceoff_teams_failed", extra={"error": str(exc)[:120]})
        team_index = {}
    teams = {}
    rows = conn.execute(
        "SELECT DISTINCT abbreviation FROM teams WHERE sport = 'hockey' AND abbreviation IS NOT NULL ORDER BY abbreviation"
    ).fetchall()
    for row in rows:
        slug = team_index.get(row["abbreviation"])
        if not slug:
            continue
        try:
            lines = fetch_lines(slug)
        except Exception as exc:  # noqa: BLE001
            log.warning("dailyfaceoff_lines_failed", extra={"slug": slug, "error": str(exc)[:120]})
            continue
        if lines and lines.get("team"):
            teams[lines["team"]] = lines
        time.sleep(throttle)
    game.set_fact(
        conn,
        "dailyfaceoff_goalies",
        {**goalies, "source": SOURCE, "license": "DailyFaceoff public projections"},
    )
    game.set_fact(
        conn,
        "dailyfaceoff_lines",
        {
            "teams": teams,
            "source": SOURCE,
            "source_url": f"{BASE}/teams",
            "license": "DailyFaceoff public projections",
        },
    )
    log.info(
        "dailyfaceoff_refresh",
        extra={"status": "ok", "games": len(goalies["games"]), "teams": len(teams)},
    )
    return {"games": len(goalies["games"]), "teams": len(teams)}
