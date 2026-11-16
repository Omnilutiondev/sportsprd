from __future__ import annotations

import logging
import re

import requests

from ..services import game

log = logging.getLogger("sportsprd.ncaa_volleyball")

BASE = "https://ncaa-api.henrygd.me/stats/volleyball-women/d1/current/team/{category}"
SOURCE = "ncaa-api"
LICENSE = "NCAA public statistics via henrygd/ncaa-api (MIT proxy)"
CATEGORIES = {
    45: "hitting_pct",
    48: "aces_per_set",
    49: "blocks_per_set",
    51: "win_pct",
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


def fetch_stats() -> dict:
    teams: dict[str, dict] = {}
    for category, field in CATEGORIES.items():
        page = 1
        while page <= 10:
            resp = requests.get(BASE.format(category=category), params={"page": page}, timeout=25)
            resp.raise_for_status()
            payload = resp.json()
            rows = payload.get("data") or []
            for row in rows:
                name = row.get("Team") or ""
                key = _slug(name)
                if not key:
                    continue
                entry = teams.setdefault(key, {"name": name})
                if field == "hitting_pct":
                    entry["hitting_pct"] = _value(row, "Pct.", "Pct")
                elif field == "aces_per_set":
                    entry["aces_per_set"] = _value(row, "Per Set")
                    entry["aces"] = _value(row, "Aces")
                elif field == "blocks_per_set":
                    entry["blocks_per_set"] = _value(row, "Per Set")
                elif field == "win_pct":
                    entry["win_pct"] = _value(row, "Pct.", "Pct")
                    entry["wins"] = _value(row, "W")
                    entry["losses"] = _value(row, "L")
            if page >= int(payload.get("pages") or 1):
                break
            page += 1
    return teams


def refresh(conn) -> dict:
    teams = fetch_stats()
    game.set_fact(conn, "ncaa_volleyball_stats", {"teams": teams})
    log.info("ncaa_volleyball_refresh", extra={"status": "ok", "event_id": str(len(teams))})
    return {"teams": len(teams)}
