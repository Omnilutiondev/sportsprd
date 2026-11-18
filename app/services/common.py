from __future__ import annotations

import json
import re
from datetime import datetime

_SLUG_RE = re.compile(r"[^a-z0-9]+")

TOURNAMENT_ALIASES = {
    "atp finals": ("tour finals",),
    "wta finals": ("riyadh finals",),
}

UNCALIBRATED = {
    "avsl-men": "Outside the model's training population; no league-specific calibration yet.",
    "avsl-women": "Outside the model's training population; no league-specific calibration yet.",
}


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def slug(value: str) -> str:
    return _SLUG_RE.sub("", (value or "").lower())


def same_team(a: str, b: str) -> bool:
    left, right = slug(a), slug(b)
    if not left or not right:
        return False
    return left == right or left in right or right in left


def fact(conn, key: str) -> dict:
    row = conn.execute("SELECT value_json FROM board_facts WHERE key = ?", (key,)).fetchone()
    if not row:
        return {}
    try:
        return json.loads(row["value_json"]) or {}
    except (TypeError, ValueError):
        return {}


def court_speed(conn, venue: str | None) -> dict | None:
    events = fact(conn, "tennis_surface_speed").get("events") or {}
    key = slug(venue)
    if not key:
        return None
    if "atpfinals" in key:
        key = "tourfinals"
    if key in events:
        return events[key]
    matches = [
        (candidate, value)
        for candidate, value in events.items()
        if len(candidate) > 4 and (candidate in key or key in candidate)
    ]
    if matches:
        return max(matches, key=lambda pair: len(pair[0]))[1]
    return None


def venue_keys(venue: str | None) -> set[str]:
    value = (venue or "").strip().lower()
    if not value:
        return set()
    value = value.removeprefix("nitto ").strip()
    keys = {value}
    head = value.split(" - ")[0].strip()
    if head:
        keys.add(head)
    for key, aliases in TOURNAMENT_ALIASES.items():
        if key in value:
            keys.update(aliases)
    return keys


def venue_matches(stored: str | None, keys: set[str]) -> bool:
    value = (stored or "").strip().lower()
    if not value:
        return False
    for key in keys:
        if value == key:
            return True
        if len(key) > 4 and (key in value or value in key):
            return True
    return False


def event(conn, event_id: str):
    return conn.execute(
        "SELECT e.*, th.name AS home_name, th.abbreviation AS home_abbrev, "
        "ta.name AS away_name, ta.abbreviation AS away_abbrev FROM events e "
        "LEFT JOIN teams th ON th.id = e.home_team_id LEFT JOIN teams ta ON ta.id = e.away_team_id "
        "WHERE e.id = ?",
        (event_id,),
    ).fetchone()
