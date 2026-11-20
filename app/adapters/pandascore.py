from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

import requests

from .. import db
from ..config import settings
from ..services import settlement

log = logging.getLogger("sportsprd.pandascore")

BASE = "https://api.pandascore.co"
SOURCE = "pandascore"
LICENSE = "PandaScore API - internal use only"
TITLES = {
    "dota2": {"title": "Dota 2", "prefix": "ps-dota", "slug": "dota2", "create_teams": False},
    "csgo": {"title": "CS2", "prefix": "ps-csgo", "slug": "csgo", "create_teams": True},
    "lol": {"title": "League of Legends", "prefix": "ps-lol", "slug": "lol", "create_teams": True},
}
TITLE_CONFIG = {config["title"]: config for config in TITLES.values()}


def configured() -> bool:
    return bool(settings.pandascore_api_key)


def _get(path: str, params: dict | None = None, timeout: int = 25) -> list[dict]:
    resp = requests.get(
        f"{BASE}{path}",
        headers={"Authorization": f"Bearer {settings.pandascore_api_key}", "Accept": "application/json"},
        params=params or {},
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json()
    return data if isinstance(data, list) else []


def _get_one(match_id: int, timeout: int = 25) -> dict:
    resp = requests.get(
        f"{BASE}/matches/{match_id}",
        headers={"Authorization": f"Bearer {settings.pandascore_api_key}", "Accept": "application/json"},
        timeout=timeout,
    )
    if resp.status_code == 404:
        return {}
    resp.raise_for_status()
    data = resp.json()
    return data if isinstance(data, dict) else {}


def _slug(name: str) -> str:
    return "".join(ch for ch in (name or "").lower() if ch.isalnum())


def _team_lookup(conn) -> dict[str, str]:
    lookup = {}
    for row in conn.execute(
        "SELECT id, name FROM teams WHERE sport = 'esports' "
        "AND (league = 'Dota 2' OR id LIKE 'dota-%')"
    ).fetchall():
        key = _slug(row["name"])
        if key:
            lookup.setdefault(key, row["id"])
    return lookup


def _resolve(lookup: dict[str, str], name: str) -> str | None:
    key = _slug(name)
    if not key:
        return None
    if key in lookup:
        return lookup[key]
    matches = [
        (candidate, team_id)
        for candidate, team_id in lookup.items()
        if len(candidate) > 3 and (candidate in key or key in candidate)
    ]
    if matches:
        return max(matches, key=lambda pair: len(pair[0]))[1]
    return None


def _ensure_team(conn, opponent: dict, config: dict, now: str) -> str | None:
    name = (opponent.get("name") or "").strip()
    if not name or opponent.get("id") is None:
        return None
    if not config["create_teams"]:
        return None
    team_id = f"{config['prefix']}-team-{opponent.get('id')}"
    conn.execute(
        "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) "
        "VALUES (?, 'esports', ?, ?, ?, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET name = excluded.name, "
        "abbreviation = excluded.abbreviation, updated_at = excluded.updated_at",
        (team_id, config["title"], name, opponent.get("acronym"), SOURCE, now),
    )
    return team_id


def _team_id_for(opponent: dict, lookup: dict[str, str], config: dict) -> str | None:
    if config["create_teams"]:
        if opponent.get("id") is None:
            return None
        return f"{config['prefix']}-team-{opponent.get('id')}"
    return _resolve(lookup, opponent.get("name") or "")


def _config_for_title(title: str | None) -> dict | None:
    return TITLE_CONFIG.get(title or "")


def _opponents(match: dict) -> tuple[dict | None, dict | None]:
    opponents = [item.get("opponent") or {} for item in match.get("opponents") or []]
    if len(opponents) < 2:
        return None, None
    return opponents[0], opponents[1]


def _best_of(match: dict) -> str | None:
    games = match.get("number_of_games")
    return f"Bo{games}" if games else None


def _league(match: dict, default: str = "Dota 2") -> str:
    league = (match.get("league") or {}).get("name")
    serie = (match.get("serie") or {}).get("full_name") or (match.get("serie") or {}).get("name")
    return (serie or league or default)[:80]


def _start(match: dict) -> datetime | None:
    value = match.get("begin_at") or match.get("scheduled_at")
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _find_events(conn, home_id: str, away_id: str, start: datetime, open_only: bool = False, title: str | None = None):
    query = (
        "SELECT id, start_time_utc, home_team_id, away_team_id, is_final, home_score, away_score "
        "FROM events WHERE sport = 'esports' "
        "AND ((home_team_id = ? AND away_team_id = ?) OR (home_team_id = ? AND away_team_id = ?))"
    )
    params = [home_id, away_id, away_id, home_id]
    if title:
        query += " AND title = ?"
        params.append(title)
    if open_only:
        query += " AND is_final = 0"
    rows = conn.execute(query, params).fetchall()
    matches = []
    for row in rows:
        try:
            gap = abs((datetime.fromisoformat(row["start_time_utc"].replace("Z", "+00:00")) - start).total_seconds())
        except ValueError:
            continue
        if gap <= 48 * 3600:
            matches.append((gap, row))
    return [row for _, row in sorted(matches, key=lambda item: item[0])]


def _find_event(conn, home_id: str, away_id: str, start: datetime, open_only: bool = False, title: str | None = None):
    matches = _find_events(conn, home_id, away_id, start, open_only=open_only, title=title)
    return matches[0] if matches else None


def _result(match: dict, lookup: dict[str, str], config: dict):
    home, away = _opponents(match)
    if not home or not away:
        return None
    home_id = _team_id_for(home, lookup, config)
    away_id = _team_id_for(away, lookup, config)
    if not home_id or not away_id:
        return None
    scores = {str(item.get("team_id")): item.get("score") for item in match.get("results") or []}
    try:
        home_score = int(scores[str(home.get("id"))])
        away_score = int(scores[str(away.get("id"))])
    except (TypeError, ValueError):
        return None
    if home_score == away_score:
        return None
    return home_id, away_id, home_score, away_score


def _write_result(conn, events, home_id: str, home_score: int, away_score: int, match: dict, now: str):
    updated = 0
    corrections: list[str] = []
    for event in events:
        if event["home_team_id"] == home_id:
            event_home, event_away = home_score, away_score
        else:
            event_home, event_away = away_score, home_score
        changed = event["home_score"] != event_home or event["away_score"] != event_away
        if event["is_final"] and not changed:
            continue
        conn.execute(
            "UPDATE events SET home_score = ?, away_score = ?, status = 'final', is_final = 1, "
            "score_detail = ?, updated_at = ? WHERE id = ?",
            (
                event_home,
                event_away,
                json.dumps({"source": SOURCE, "best_of": _best_of(match)}),
                now,
                event["id"],
            ),
        )
        updated += 1
        if event["is_final"] and changed:
            corrections.append(event["id"])
    return updated, corrections


def _insert_past(conn, match: dict, result, start: datetime, config: dict, now: str) -> int:
    home_id, away_id, home_score, away_score = result
    event_id = f"{config['prefix']}-{match.get('id')}"
    if conn.execute("SELECT 1 FROM events WHERE id = ?", (event_id,)).fetchone():
        return 0
    start_s = start.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    detail = json.dumps({"source": SOURCE, "best_of": _best_of(match), "pandascore_id": match.get("id")})
    conn.execute(
        "INSERT INTO events (id, sport, league, title, season, start_time_utc, home_team_id, away_team_id, venue, "
        "status, is_final, home_score, away_score, score_detail, source, source_url, license, ingested_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,NULL,'final',1,?,?,?,?,?,?,?,?)",
        (
            event_id,
            "esports",
            _league(match, config["title"]),
            config["title"],
            str(start.year),
            start_s,
            home_id,
            away_id,
            home_score,
            away_score,
            detail,
            SOURCE,
            f"https://www.pandascore.co/{config['slug']}/matches",
            LICENSE,
            now,
            now,
        ),
    )
    return 1


def refresh(conn) -> dict:
    """Upcoming fixtures and finished results for each supported title, no prices."""
    if not configured():
        return {"skipped": "no api key"}
    lookup = _team_lookup(conn)
    now = db.utcnow()
    inserted = updated = skipped = 0
    errors: list[str] = []
    corrections: list[str] = []
    for slug, config in TITLES.items():
        try:
            upcoming = _get(f"/{slug}/matches/upcoming", {"page[size]": 50})
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{slug}: {str(exc)[:120]}")
            upcoming = []
        with db.tx(conn):
            for match in upcoming:
                home, away = _opponents(match)
                start = _start(match)
                if not home or not away or not start:
                    skipped += 1
                    continue
                if config["create_teams"]:
                    home_id = _ensure_team(conn, home, config, now)
                    away_id = _ensure_team(conn, away, config, now)
                else:
                    home_id = _resolve(lookup, home.get("name") or "")
                    away_id = _resolve(lookup, away.get("name") or "")
                if not home_id or not away_id:
                    skipped += 1
                    continue
                existing = _find_event(conn, home_id, away_id, start, title=config["title"])
                if existing:
                    skipped += 1
                    continue
                event_id = f"{config['prefix']}-{match.get('id')}"
                if conn.execute("SELECT 1 FROM events WHERE id = ?", (event_id,)).fetchone():
                    skipped += 1
                    continue
                start_s = start.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
                detail = json.dumps({"source": SOURCE, "best_of": _best_of(match), "pandascore_id": match.get("id")})
                conn.execute(
                    "INSERT INTO events (id, sport, league, title, season, start_time_utc, home_team_id, away_team_id, venue, "
                    "status, is_final, score_detail, source, source_url, license, ingested_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,NULL,'scheduled',0,?,?,?,?,?,?)",
                    (
                        event_id,
                        "esports",
                        _league(match, config["title"]),
                        config["title"],
                        str(start.year),
                        start_s,
                        home_id,
                        away_id,
                        detail,
                        SOURCE,
                        f"https://www.pandascore.co/{slug}/matches",
                        LICENSE,
                        now,
                        now,
                    ),
                )
                inserted += 1

        past = []
        pages = 10 if config["create_teams"] else 1
        for page in range(1, pages + 1):
            try:
                past.extend(
                    _get(
                        f"/{slug}/matches/past",
                        {
                            "page[size]": 50,
                            "page[number]": page,
                            "filter[status]": "finished",
                            "sort": "-begin_at",
                        },
                    )
                )
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{slug} p{page}: {str(exc)[:110]}")
                break
        with db.tx(conn):
            for match in past:
                result = _result(match, lookup, config)
                start = _start(match)
                if not result or not start:
                    continue
                home_id, away_id, home_score, away_score = result
                events = _find_events(conn, home_id, away_id, start, title=config["title"])
                if not events:
                    if config["create_teams"]:
                        home, away = _opponents(match)
                        if home and away:
                            _ensure_team(conn, home, config, now)
                            _ensure_team(conn, away, config, now)
                            inserted += _insert_past(conn, match, result, start, config, now)
                    continue
                written, corrected = _write_result(conn, events, home_id, home_score, away_score, match, now)
                updated += written
                corrections.extend(corrected)
    for event_id in corrections:
        settlement.resettle_event(conn, event_id)
    log.info("pandascore_refresh", extra={"status": "ok", "event_id": str(inserted)})
    return {"inserted": inserted, "updated": updated, "skipped": skipped, "errors": errors[:3]}


STALE_HOURS = 2


def _pandascore_id(event) -> int | None:
    detail = {}
    if event["score_detail"]:
        try:
            detail = json.loads(event["score_detail"])
        except (TypeError, ValueError):
            detail = {}
    value = detail.get("pandascore_id")
    if value is not None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
    if event["id"].startswith("ps-"):
        try:
            return int(event["id"].rsplit("-", 1)[-1])
        except ValueError:
            return None
    return None


def _restore_published(conn, event_ids: list[str], now: str) -> int:
    restored = 0
    for event_id in event_ids:
        cursor = conn.execute(
            "UPDATE predictions SET status = 'published', abstain_reason = NULL "
            "WHERE event_id = ? AND status = 'unresolved'",
            (event_id,),
        )
        restored += cursor.rowcount
    return restored


def refresh_stale(conn, stale_hours: int = STALE_HOURS) -> dict:
    """Resolve individual matches that list endpoints no longer return.

    The past-matches list is capped at 50, so a fixture that started before the
    page window stays open forever. The single-match route is not paginated, so
    each stale fixture can be checked directly by its PandaScore id.
    """
    if not configured():
        return {"skipped": "no api key"}
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=stale_hours)).isoformat().replace("+00:00", "Z")
    rows = conn.execute(
        "SELECT DISTINCT e.id, e.start_time_utc, e.home_team_id, e.away_team_id, "
        "e.score_detail, e.source, e.title "
        "FROM events e LEFT JOIN predictions p ON p.event_id = e.id "
        "WHERE e.sport = 'esports' AND e.is_final = 0 "
        "AND (p.status IS NULL OR p.status IN ('published', 'unresolved')) "
        "AND e.start_time_utc < ? "
        "AND (e.source = ? OR e.id LIKE 'ps-%') "
        "ORDER BY e.start_time_utc LIMIT 60",
        (cutoff, SOURCE),
    ).fetchall()
    lookup = _team_lookup(conn)
    now = db.utcnow()
    checked = updated = rescheduled = restored = 0
    errors: list[str] = []
    for event in rows:
        match_id = _pandascore_id(event)
        if match_id is None:
            continue
        config = _config_for_title(event["title"])
        if not config:
            continue
        try:
            match = _get_one(match_id)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{match_id}: {str(exc)[:120]}")
            continue
        if not match:
            continue
        checked += 1
        status = (match.get("status") or "").lower()
        try:
            old_start = datetime.fromisoformat(event["start_time_utc"].replace("Z", "+00:00"))
        except ValueError:
            old_start = None

        if status == "finished":
            result = _result(match, lookup, config)
            if not result or old_start is None:
                continue
            home_id, away_id, home_score, away_score = result
            corrections: list[str] = []
            with db.tx(conn):
                events = _find_events(conn, home_id, away_id, old_start, title=config["title"])
                if not any(item["id"] == event["id"] for item in events):
                    events.append(event)
                written, corrections = _write_result(
                    conn, events, home_id, home_score, away_score, match, now
                )
            updated += written
            for event_id in corrections:
                settlement.resettle_event(conn, event_id)
        elif status in ("not_started", "postponed"):
            new_start = _start(match)
            if new_start is None:
                continue
            if old_start and abs((new_start - old_start).total_seconds()) < 300:
                continue
            new_start_s = new_start.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
            ids = {event["id"]}
            if old_start is not None:
                for item in _find_events(conn, event["home_team_id"], event["away_team_id"], old_start, title=config["title"]):
                    ids.add(item["id"])
            with db.tx(conn):
                for event_id in ids:
                    conn.execute(
                        "UPDATE events SET start_time_utc = ?, status = 'scheduled', updated_at = ? "
                        "WHERE id = ? AND is_final = 0",
                        (new_start_s, now, event_id),
                    )
                rescheduled += len(ids)
                if new_start > datetime.now(timezone.utc):
                    restored += _restore_published(conn, sorted(ids), now)

    log.info(
        "pandascore_refresh_stale",
        extra={"status": "ok", "event_id": str(checked)},
    )
    return {
        "checked": checked,
        "updated": updated,
        "rescheduled": rescheduled,
        "restored": restored,
        "errors": errors[:3],
    }
