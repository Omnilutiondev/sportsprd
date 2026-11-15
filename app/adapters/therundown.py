from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timedelta, timezone

import requests

from .. import db
from ..config import settings
from .odds import _resolve_player

log = logging.getLogger("sportsprd.therundown")

BASE = "https://therundown.io/api/v2"
SOURCE = "therundown"
LICENSE = "TheRundown API - internal use only"
LEAGUES = {38: "ATP", 39: "WTA"}
FINAL_STATES = {"STATUS_FINAL", "STATUS_COMPLETED"}


def configured() -> bool:
    return bool(settings.therundown_api_key)


def _get(path: str, params: dict, timeout: int = 20, attempts: int = 3) -> dict:
    for attempt in range(attempts):
        resp = requests.get(
            f"{BASE}{path}",
            headers={"X-TheRundown-Key": settings.therundown_api_key},
            params=params,
            timeout=timeout,
        )
        if resp.status_code == 429 and attempt < attempts - 1:
            time.sleep(float(resp.headers.get("Retry-After") or 3))
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError("therundown: rate limited")


def _events(sport_id: int, day: str) -> list[dict]:
    # affiliate_ids=0 keeps schedule, status and scores but strips prices.
    data = _get(
        f"/sports/{sport_id}/events/{day}",
        {"affiliate_ids": 0, "hide_closed": "true"},
    )
    return data.get("events") or []


def _sides(event: dict) -> tuple[dict | None, dict | None]:
    teams = event.get("teams") or []
    home = next((t for t in teams if t.get("is_home")), None)
    away = next((t for t in teams if t.get("is_away")), None)
    return home, away


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _duplicate(conn, home_id: str, away_id: str, start: datetime) -> bool:
    for row in conn.execute(
        "SELECT home_team_id, away_team_id, start_time_utc FROM events "
        "WHERE sport = 'tennis' AND ((home_team_id = ? AND away_team_id = ?) OR (home_team_id = ? AND away_team_id = ?))",
        (home_id, away_id, away_id, home_id),
    ).fetchall():
        try:
            gap = abs((_parse(row["start_time_utc"]) - start).total_seconds())
        except ValueError:
            continue
        if gap <= 36 * 3600:
            return True
    return False


def refresh(conn, days: int = 1) -> dict:
    """Tennis singles fixtures and results. No prices are stored."""
    if not configured():
        return {"skipped": "no api key"}
    now = db.utcnow()
    inserted = updated = skipped = 0
    errors: list[str] = []
    with db.tx(conn):
        for sport_id, league in LEAGUES.items():
            for offset in range(days + 1):
                day = (datetime.now(timezone.utc) + timedelta(days=offset)).strftime("%Y-%m-%d")
                time.sleep(1.0)  # free tier is request-rate limited
                try:
                    events = _events(sport_id, day)
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{league} {day}: {str(exc)[:120]}")
                    continue
                for event in events:
                    home_team, away_team = _sides(event)
                    start_raw = event.get("event_date")
                    if not home_team or not away_team or not start_raw:
                        skipped += 1
                        continue
                    home_name = (home_team.get("name") or "").strip()
                    away_name = (away_team.get("name") or "").strip()
                    if "/" in home_name or "/" in away_name:
                        skipped += 1  # doubles: outside the singles model
                        continue
                    home = _resolve_player(conn, league, home_name)
                    away = _resolve_player(conn, league, away_name)
                    if not home or not away:
                        skipped += 1
                        continue
                    try:
                        start = _parse(start_raw)
                    except ValueError:
                        skipped += 1
                        continue

                    score = event.get("score") or {}
                    status = (score.get("event_status") or "").upper()
                    final = status in FINAL_STATES
                    home_score = away_score = None
                    if final:
                        if score.get("winner_home"):
                            home_score, away_score = 1, 0
                        elif score.get("winner_away"):
                            home_score, away_score = 0, 1

                    event_id = f"rundown-{event.get('event_id')}"
                    existing = conn.execute(
                        "SELECT is_final FROM events WHERE id = ?", (event_id,)
                    ).fetchone()
                    if existing:
                        if final and not existing["is_final"] and home_score is not None:
                            conn.execute(
                                "UPDATE events SET home_score = ?, away_score = ?, status = ?, is_final = 1, "
                                "score_detail = ?, updated_at = ? WHERE id = ?",
                                (
                                    home_score,
                                    away_score,
                                    "final",
                                    json.dumps({"source": SOURCE, "status": status}),
                                    now,
                                    event_id,
                                ),
                            )
                            updated += 1
                        else:
                            skipped += 1
                        continue
                    if _duplicate(conn, home["id"], away["id"], start):
                        skipped += 1
                        continue

                    conn.execute(
                        "INSERT INTO events (id, sport, league, season, start_time_utc, home_team_id, away_team_id, "
                        "venue, status, is_final, home_score, away_score, score_detail, source, source_url, license, "
                        "ingested_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            event_id,
                            "tennis",
                            league,
                            str(start.year),
                            start_raw,
                            home["id"],
                            away["id"],
                            ((event.get("schedule") or {}).get("event_name") or None),
                            "final" if final else "scheduled",
                            1 if final else 0,
                            home_score,
                            away_score,
                            json.dumps({"source": SOURCE, "status": status}) if final else None,
                            SOURCE,
                            "https://therundown.io",
                            LICENSE,
                            now,
                            now,
                        ),
                    )
                    inserted += 1
    log.info("therundown_refresh", extra={"status": "ok", "event_id": str(inserted)})
    return {"inserted": inserted, "updated": updated, "skipped": skipped, "errors": errors[:3]}
