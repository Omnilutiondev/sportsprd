from __future__ import annotations

import hashlib
import json
import logging
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

import requests

from .. import db
from ..services import game

log = logging.getLogger("sportsprd.opendota")

BASE = "https://api.opendota.com/api"
SOURCE = "opendota"
LICENSE = "OpenDota public API"
HEADERS = {"User-Agent": "sportsprd/0.1 (data ingestion)"}
CACHE_HOURS = 24


def _get(path: str) -> dict | list:
    last: Exception | None = None
    for attempt in range(3):
        try:
            resp = requests.get(f"{BASE}{path}", headers=HEADERS, timeout=25)
            if resp.status_code == 429:
                time.sleep(float(resp.headers.get("Retry-After") or 5))
                continue
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1.0 * (attempt + 1))
    raise RuntimeError(f"opendota request failed: {last}")


def _id(team_id: str) -> int | None:
    if not team_id.startswith("dota-"):
        return None
    try:
        return int(team_id.split("-", 1)[1])
    except ValueError:
        return None


def _side(match: dict) -> str:
    return "radiant" if match.get("radiant") else "dire"


def _first_blood(objectives: list[dict], side: str) -> bool | None:
    for item in sorted(objectives, key=lambda row: row.get("time") or 0):
        if item.get("type") != "CHAT_MESSAGE_FIRSTBLOOD":
            continue
        radiant = int(item.get("player_slot") or 0) < 128
        return radiant == (side == "radiant")
    return None


def _first_tower(objectives: list[dict], side: str) -> bool | None:
    for item in sorted(objectives, key=lambda row: row.get("time") or 0):
        if item.get("type") != "building_kill":
            continue
        key = str(item.get("key") or "")
        if "tower1" not in key:
            continue
        radiant = key.startswith("npc_badguys")
        return radiant == (side == "radiant")
    return None


def _gold_lead(detail: dict, side: str) -> float | None:
    values = detail.get("radiant_gold_adv") or []
    if len(values) <= 10 or values[10] is None:
        return None
    value = float(values[10])
    return value if side == "radiant" else -value


def _profile(team_id: str, name: str, matches: list[dict], details: dict[int, dict], heroes: dict[int, str]) -> dict:
    wins = sum(1 for m in matches if bool(m.get("radiant_win")) == bool(m.get("radiant")))
    side_stats = {"radiant": [0, 0], "dire": [0, 0]}
    for match in matches:
        side = _side(match)
        side_stats[side][1] += 1
        if bool(match.get("radiant_win")) == (side == "radiant"):
            side_stats[side][0] += 1

    patch_games: Counter[int] = Counter()
    patch_wins: Counter[int] = Counter()
    first_blood = first_tower = 0
    fb_games = ft_games = 0
    leads: list[float] = []
    bans: Counter[int] = Counter()
    for match in matches:
        detail = details.get(int(match["match_id"]))
        if not detail:
            continue
        side = _side(match)
        patch = int(detail.get("patch") or 0)
        won = bool(match.get("radiant_win")) == (side == "radiant")
        if patch:
            patch_games[patch] += 1
            if won:
                patch_wins[patch] += 1
        fb = _first_blood(detail.get("objectives") or [], side)
        if fb is not None:
            fb_games += 1
            first_blood += 1 if fb else 0
        ft = _first_tower(detail.get("objectives") or [], side)
        if ft is not None:
            ft_games += 1
            first_tower += 1 if ft else 0
        lead = _gold_lead(detail, side)
        if lead is not None:
            leads.append(lead)
        team_index = 0 if side == "radiant" else 1
        for pick in detail.get("picks_bans") or []:
            if not pick.get("is_pick") and int(pick.get("team", -1)) == team_index:
                bans[int(pick["hero_id"])] += 1

    lineups: Counter[frozenset] = Counter()
    roster_matches = 0
    for match in matches:
        detail = details.get(int(match["match_id"]))
        if not detail:
            continue
        radiant = _side(match) == "radiant"
        ids = frozenset(
            int(player["account_id"])
            for player in detail.get("players") or []
            if player.get("account_id")
            and (int(player.get("player_slot") or 0) < 128) == radiant
        )
        if len(ids) == 5:
            lineups[ids] += 1
            roster_matches += 1
    top_lineup, top_count = lineups.most_common(1)[0] if lineups else (None, 0)

    return {
        "team_id": team_id,
        "name": name,
        "games": len(matches),
        "wins": wins,
        "win_rate": round(wins / len(matches), 4) if matches else None,
        "radiant": {
            "games": side_stats["radiant"][1],
            "wins": side_stats["radiant"][0],
        },
        "dire": {
            "games": side_stats["dire"][1],
            "wins": side_stats["dire"][0],
        },
        "patch": max(patch_games) if patch_games else None,
        "patch_games": patch_games[max(patch_games)] if patch_games else 0,
        "patch_wins": patch_wins[max(patch_games)] if patch_games else 0,
        "patch_win_rate": (
            round(patch_wins[max(patch_games)] / patch_games[max(patch_games)], 4)
            if patch_games and patch_games[max(patch_games)]
            else None
        ),
        "first_blood_rate": round(first_blood / fb_games, 4) if fb_games else None,
        "first_tower_rate": round(first_tower / ft_games, 4) if ft_games else None,
        "avg_gold_lead_10": round(sum(leads) / len(leads), 1) if leads else None,
        "lineup_id": (
            hashlib.sha256(",".join(str(pid) for pid in sorted(top_lineup)).encode()).hexdigest()[:12]
            if top_lineup
            else None
        ),
        "lineup_stability": round(top_count / roster_matches, 4) if roster_matches else None,
        "lineup_matches": roster_matches,
        "top_bans": [
            {"hero_id": hero_id, "name": heroes.get(hero_id, f"Hero {hero_id}"), "count": count}
            for hero_id, count in bans.most_common(5)
        ],
        "as_of": db.utcnow(),
    }


def _cached(profile: dict | None) -> bool:
    if not profile or not profile.get("as_of"):
        return False
    try:
        age = datetime.now(timezone.utc) - datetime.fromisoformat(profile["as_of"].replace("Z", "+00:00"))
    except ValueError:
        return False
    return age < timedelta(hours=CACHE_HOURS)


def refresh(conn, max_teams: int = 20, matches_per_team: int = 5) -> dict:
    now = db.utcnow()
    rows = conn.execute(
        "SELECT DISTINCT t.id, t.name FROM events e "
        "JOIN teams t ON t.id IN (e.home_team_id, e.away_team_id) "
        "WHERE e.sport = 'esports' AND e.is_final = 0 AND e.start_time_utc >= ? "
        "AND t.id LIKE 'dota-%' ORDER BY e.start_time_utc LIMIT ?",
        (now, max_teams * 2),
    ).fetchall()
    existing_row = conn.execute("SELECT value_json FROM board_facts WHERE key = 'opendota_profiles'").fetchone()
    try:
        existing = (json.loads(existing_row["value_json"]) or {}).get("profiles") or {} if existing_row else {}
    except (TypeError, ValueError):
        existing = {}
    heroes_row = conn.execute("SELECT value_json FROM board_facts WHERE key = 'opendota_heroes'").fetchone()
    heroes: dict[int, str] = {}
    if heroes_row:
        try:
            heroes = {int(k): v for k, v in (json.loads(heroes_row["value_json"]) or {}).items()}
        except (TypeError, ValueError):
            heroes = {}
    if not heroes:
        heroes = {int(row["id"]): row["localized_name"] for row in _get("/heroes")}
        game.set_fact(conn, "opendota_heroes", {str(k): v for k, v in heroes.items()})

    profiles = dict(existing)
    updated = skipped = 0
    for row in rows:
        if updated >= max_teams:
            break
        if _cached(profiles.get(row["id"])):
            skipped += 1
            continue
        team_id = _id(row["id"])
        if not team_id:
            continue
        try:
            matches = _get(f"/teams/{team_id}/matches")[:matches_per_team]
            details = {}
            for match in matches:
                time.sleep(1.0)
                details[int(match["match_id"])] = _get(f"/matches/{match['match_id']}")
        except Exception as exc:  # noqa: BLE001
            log.warning("opendota_team_failed", extra={"status": "error", "detail": str(exc)[:150]})
            continue
        profiles[row["id"]] = _profile(row["id"], row["name"], matches, details, heroes)
        updated += 1

    game.set_fact(conn, "opendota_profiles", {"profiles": profiles, "updated_at": now})
    log.info("opendota_refresh", extra={"status": "ok", "event_id": f"{updated}/{skipped}"})
    return {"profiles": len(profiles), "updated": updated, "skipped": skipped}
