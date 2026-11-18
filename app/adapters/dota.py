from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from datetime import datetime, timezone

import requests

from .. import db
from ..services import settlement

log = logging.getLogger("sportsprd.dota")

OPENDOTA = "https://api.opendota.com/api/proMatches"
LIQUIPEDIA = "https://liquipedia.net/dota2/api.php"
USER_AGENT = "sportsprd/1.0 (ops@omnilutioncorp.clodhost.com)"
SOURCE = "opendota"
FIXTURE_SOURCE = "liquipedia"
LICENSE = "OpenDota public API; Liquipedia CC-BY-SA 3.0"


def _get_json(url: str, params: dict | None = None, timeout: int = 25) -> dict | list:
    resp = requests.get(url, params=params or {}, timeout=timeout)
    resp.raise_for_status()
    return resp.json()


def _iso(ts: int) -> str:
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def _series(games: list[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for game in games:
        sid = game.get("series_id")
        key = f"series-{sid}" if sid else f"match-{game.get('match_id')}"
        groups.setdefault(key, []).append(game)
    return groups


def _ensure_team(conn, team_id, name: str, now: str) -> str:
    tid = f"dota-{team_id}"
    conn.execute(
        "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES (?,?,?,?,NULL,?,?) "
        "ON CONFLICT(id) DO UPDATE SET name = excluded.name, updated_at = excluded.updated_at",
        (tid, "esports", "Dota 2", name or tid, SOURCE, now),
    )
    return tid


def _find_events(conn, home_id: str, away_id: str, start: datetime, open_only: bool = False):
    query = (
        "SELECT id, home_team_id, away_team_id, start_time_utc, is_final, home_score, away_score "
        "FROM events WHERE sport = 'esports' "
        "AND ((home_team_id = ? AND away_team_id = ?) OR (home_team_id = ? AND away_team_id = ?))"
    )
    if open_only:
        query += " AND is_final = 0"
    rows = conn.execute(query, (home_id, away_id, away_id, home_id)).fetchall()
    matches = []
    for row in rows:
        try:
            gap = abs((datetime.fromisoformat(row["start_time_utc"].replace("Z", "+00:00")) - start).total_seconds())
        except ValueError:
            continue
        if gap <= 36 * 3600:
            matches.append((gap, row))
    return [row for _, row in sorted(matches, key=lambda item: item[0])]


def _find_event(conn, home_id: str, away_id: str, start: datetime, open_only: bool = False):
    matches = _find_events(conn, home_id, away_id, start, open_only=open_only)
    return matches[0] if matches else None


def _required_wins(series_type) -> int:
    try:
        value = int(series_type)
    except (TypeError, ValueError):
        value = 1
    return {0: 1, 1: 2, 2: 3}.get(value, 2)


def _series_score(group: list[dict]):
    first = min(group, key=lambda game: game.get("start_time") or 0)
    home_raw = first["radiant_team_id"]
    away_raw = first["dire_team_id"]
    wins: dict[int, int] = {home_raw: 0, away_raw: 0}
    for game in group:
        winner = game.get("radiant_team_id") if game.get("radiant_win") else game.get("dire_team_id")
        if winner in wins:
            wins[winner] += 1
    complete = max(wins.values()) >= _required_wins(first.get("series_type"))
    return first, home_raw, away_raw, wins, complete


def _write_result(conn, event, home_raw: int, away_raw: int, wins: dict[int, int], complete: bool, detail: str, now: str) -> str:
    home_id = f"dota-{home_raw}"
    if event["home_team_id"] == home_id:
        home_score, away_score = wins[home_raw], wins[away_raw]
    else:
        home_score, away_score = wins[away_raw], wins[home_raw]
    changed = event["home_score"] != home_score or event["away_score"] != away_score
    if not complete:
        if event["is_final"]:
            return "skipped"
        conn.execute(
            "UPDATE events SET home_score = ?, away_score = ?, status = 'in_progress', "
            "is_final = 0, score_detail = ?, updated_at = ? WHERE id = ?",
            (home_score, away_score, detail, now, event["id"]),
        )
        return "updated"
    conn.execute(
        "UPDATE events SET home_score = ?, away_score = ?, status = 'final', is_final = 1, "
        "score_detail = ?, updated_at = ? WHERE id = ?",
        (home_score, away_score, detail, now, event["id"]),
    )
    return "corrected" if event["is_final"] and changed else "updated"


def history(conn, pages: int = 40, pause: float = 1.1) -> dict:
    """Ingest completed pro series from OpenDota, newest first."""
    games: list[dict] = []
    before = None
    for _ in range(pages):
        params = {"less_than_match_id": before} if before else {}
        try:
            batch = _get_json(OPENDOTA, params)
        except Exception as exc:  # noqa: BLE001
            log.warning("opendota_failed", extra={"status": "error", "detail": str(exc)[:150]})
            break
        if not batch:
            break
        games.extend(batch)
        before = min(int(g["match_id"]) for g in batch)
        time.sleep(pause)

    now = db.utcnow()
    inserted = updated = skipped = 0
    corrections: list[str] = []
    with db.tx(conn):
        for key, group in _series(games).items():
            group = [g for g in group if g.get("radiant_team_id") and g.get("dire_team_id")]
            if not group:
                skipped += 1
                continue
            first, home_raw, away_raw, wins, complete = _series_score(group)
            if wins[home_raw] == wins[away_raw]:
                skipped += 1
                continue
            home_id = _ensure_team(conn, home_raw, first.get("radiant_name"), now)
            away_id = _ensure_team(conn, away_raw, first.get("dire_name"), now)
            start = _iso(first["start_time"])
            start_dt = datetime.fromisoformat(start.replace("Z", "+00:00"))
            detail = json.dumps({"source": SOURCE, "games": len(group), "series_id": first.get("series_id")})

            existing = _find_events(conn, home_id, away_id, start_dt)
            if existing:
                for event in existing:
                    result = _write_result(conn, event, home_raw, away_raw, wins, complete, detail, now)
                    if result == "skipped":
                        skipped += 1
                    else:
                        updated += 1
                        if result == "corrected":
                            corrections.append(event["id"])
                continue

            if not complete:
                skipped += 1
                continue
            event_id = f"dota-{key}"
            exists = conn.execute("SELECT 1 FROM events WHERE id = ?", (event_id,)).fetchone()
            if exists:
                skipped += 1
                continue
            conn.execute(
                "INSERT INTO events (id, sport, league, season, start_time_utc, home_team_id, away_team_id, venue, "
                "status, is_final, home_score, away_score, score_detail, source, source_url, license, ingested_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,NULL,'final',1,?,?,?,?,?,?,?,?)",
                (
                    event_id,
                    "esports",
                    first.get("league_name") or "Dota 2",
                    str(start_dt.year),
                    start,
                    home_id,
                    away_id,
                    wins[home_raw],
                    wins[away_raw],
                    detail,
                    SOURCE,
                    "https://www.opendota.com/matches",
                    LICENSE,
                    now,
                    now,
                ),
            )
            inserted += 1
    for event_id in corrections:
        settlement.resettle_event(conn, event_id)
    log.info("dota_history", extra={"status": "ok", "event_id": str(inserted)})
    return {
        "games": len(games),
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "corrected": len(corrections),
    }


def _liquipedia_html(attempts: int = 3) -> str:
    last = None
    for attempt in range(attempts):
        try:
            resp = requests.get(
                LIQUIPEDIA,
                params={"action": "parse", "page": "Main_Page", "prop": "text", "format": "json"},
                headers={"User-Agent": USER_AGENT},
                timeout=45,
            )
            resp.raise_for_status()
            return resp.json()["parse"]["text"]["*"]
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"liquipedia: {last}")


def parse_upcoming(html: str, after: datetime) -> list[dict]:
    out = []
    for card in html.split('<div class="match-info">')[1:]:
        ts = re.search(r'data-timestamp="(\d+)"', card)
        teams = re.findall(r'<div class="block-team[^"]*">.*?<a href="[^"]+" title="([^"]+)"', card, re.S)
        if not ts or len(teams) < 2:
            continue
        start = int(ts.group(1))
        if start <= after.timestamp():
            continue
        tournament = re.search(r'match-info-tournament-name.*?<a[^>]*>(?:<span>)?([^<]+)', card, re.S)
        bo = re.search(r"\((Bo\d)\)", card)
        match_id = re.search(r"Match:ID_([A-Za-z0-9]+)", card)
        out.append(
            {
                "home": teams[0].strip(),
                "away": teams[1].strip(),
                "start": _iso(start),
                "tournament": (tournament.group(1).strip() if tournament else "Dota 2"),
                "best_of": bo.group(1) if bo else None,
                "match_id": match_id.group(1) if match_id else None,
            }
        )
    return out


def _team_lookup(conn) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for row in conn.execute("SELECT id, name FROM teams WHERE sport = 'esports'").fetchall():
        key = _slug(row["name"])
        if key:
            lookup.setdefault(key, row["id"])
    return lookup


def _resolve_team(lookup: dict[str, str], name: str) -> str | None:
    key = _slug(name)
    if not key:
        return None
    if key in lookup:
        return lookup[key]
    for candidate, team_id in lookup.items():
        if len(candidate) > 3 and (candidate in key or key in candidate):
            return team_id
    return None


def upcoming(conn) -> dict:
    try:
        html = _liquipedia_html()
    except Exception as exc:  # noqa: BLE001
        log.warning("liquipedia_failed", extra={"status": "error", "detail": str(exc)[:150]})
        return {"error": str(exc)[:150]}
    matches = parse_upcoming(html, datetime.now(timezone.utc))
    lookup = _team_lookup(conn)
    now = db.utcnow()
    inserted = skipped = 0
    with db.tx(conn):
        for match in matches:
            home_id = _resolve_team(lookup, match["home"])
            away_id = _resolve_team(lookup, match["away"])
            if not home_id or not away_id:
                skipped += 1
                continue
            event_id = (
                f"dota-lp-{match['match_id']}"
                if match["match_id"]
                else "dota-lp-" + hashlib.sha1(f"{home_id}:{away_id}:{match['start']}".encode()).hexdigest()[:16]
            )
            if conn.execute("SELECT 1 FROM events WHERE id = ?", (event_id,)).fetchone():
                skipped += 1
                continue
            start_dt = datetime.fromisoformat(match["start"].replace("Z", "+00:00"))
            conn.execute(
                "INSERT INTO events (id, sport, league, season, start_time_utc, home_team_id, away_team_id, venue, "
                "status, is_final, score_detail, source, source_url, license, ingested_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,NULL,'scheduled',0,?,?,?,?,?,?)",
                (
                    event_id,
                    "esports",
                    match["tournament"][:80],
                    str(start_dt.year),
                    match["start"],
                    home_id,
                    away_id,
                    json.dumps({"source": FIXTURE_SOURCE, "best_of": match["best_of"]}),
                    FIXTURE_SOURCE,
                    "https://liquipedia.net/dota2/Main_Page",
                    LICENSE,
                    now,
                    now,
                ),
            )
            inserted += 1
    return {"upcoming": len(matches), "inserted": inserted, "skipped": skipped}
