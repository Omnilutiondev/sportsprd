from __future__ import annotations

import logging
import re
import time

import requests

from ..services import game

log = logging.getLogger("sportsprd.ncaa_volleyball")

BASE = "https://ncaa-api.henrygd.me/stats/volleyball-women/d1/current/{path}"
SOURCE = "ncaa-api"
LICENSE = "NCAA public statistics via henrygd/ncaa-api (MIT proxy)"
TEAM_CATEGORIES = {
    45: "hitting_pct",
    46: "kills_per_set",
    47: "assists_per_set",
    48: "aces_per_set",
    49: "blocks_per_set",
    50: "digs_per_set",
    51: "win_pct",
    911: "opp_hitting_pct",
}
PLAYER_CATEGORIES = {
    3: "assists_per_set",
    44: "digs_per_set",
    2: "kills_per_set",
    1: "hitting_pct",
    43: "blocks_per_set",
    42: "aces_per_set",
}
PLAYER_SLOTS = {
    "assists_per_set": "setter",
    "digs_per_set": "libero",
    "kills_per_set": "attacker",
    "hitting_pct": "hitter",
    "blocks_per_set": "blocker",
    "aces_per_set": "server",
}


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def _value(row: dict, *keys: str):
    for key in keys:
        raw = row.get(key)
        if raw is None:
            continue
        try:
            return float(str(raw).replace("%", ""))
        except ValueError:
            continue
    return None


def _height_inches(value) -> int | None:
    if not value:
        return None
    match = re.match(r"(\d+)-(\d+)", str(value))
    if not match:
        return None
    return int(match.group(1)) * 12 + int(match.group(2))


def _pages(path: str) -> list[dict]:
    rows: list[dict] = []
    page = 1
    while page <= 10:
        time.sleep(0.25)  # public mirror limit is 5 requests/second
        resp = requests.get(BASE.format(path=path), params={"page": page}, timeout=25)
        resp.raise_for_status()
        payload = resp.json()
        rows.extend(payload.get("data") or [])
        if page >= int(payload.get("pages") or 1):
            break
        page += 1
    return rows


def fetch_stats() -> dict:
    teams: dict[str, dict] = {}
    for category, field in TEAM_CATEGORIES.items():
        for row in _pages(f"team/{category}"):
            name = row.get("Team") or ""
            key = _slug(name)
            if not key:
                continue
            entry = teams.setdefault(key, {"name": name})
            if field == "hitting_pct":
                entry["hitting_pct"] = _value(row, "Pct.", "Pct")
            elif field == "opp_hitting_pct":
                entry["opp_hitting_pct"] = _value(row, "Opp Pct", "Pct.", "Pct")
            elif field == "aces_per_set":
                entry["aces_per_set"] = _value(row, "Per Set")
                entry["aces"] = _value(row, "Aces")
            elif field == "win_pct":
                entry["win_pct"] = _value(row, "Pct.", "Pct")
                entry["wins"] = _value(row, "W")
                entry["losses"] = _value(row, "L")
            else:
                entry[field] = _value(row, "Per Set")
    return teams


def fetch_players() -> dict:
    teams: dict[str, dict] = {}
    for category, field in PLAYER_CATEGORIES.items():
        slot = PLAYER_SLOTS[field]
        for row in _pages(f"individual/{category}"):
            name = row.get("Team") or ""
            key = _slug(name)
            if not key:
                continue
            value = _value(row, "Per Set", "Pct.", "Pct")
            if value is None:
                continue
            entry = teams.setdefault(key, {"name": name})
            current = entry.get(slot)
            if current is None or value > current["value"]:
                entry[slot] = {
                    "name": row.get("Name") or "",
                    "position": row.get("Position") or "",
                    "height_in": _height_inches(row.get("Height")),
                    "value": value,
                    "category": field,
                }
    return teams


def refresh(conn) -> dict:
    teams = fetch_stats()
    players = fetch_players()
    game.set_fact(conn, "ncaa_volleyball_stats", {"teams": teams})
    game.set_fact(conn, "ncaa_volleyball_players", {"teams": players})
    log.info(
        "ncaa_volleyball_refresh",
        extra={"status": "ok", "event_id": f"{len(teams)}/{len(players)}"},
    )
    return {"teams": len(teams), "player_teams": len(players)}
