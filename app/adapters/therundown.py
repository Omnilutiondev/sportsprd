from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timedelta, timezone

import requests

from .. import db
from ..config import settings
from ..services import settlement
from ..services.common import parse_iso as _parse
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


def _set_detail(score: dict) -> str | None:
    home = score.get("score_home_by_period") or []
    away = score.get("score_away_by_period") or []
    tokens = []
    for home_games, away_games in zip(home, away):
        if home_games is None or away_games is None:
            continue
        tokens.append(f"{int(home_games)}-{int(away_games)}")
    return " ".join(tokens) or None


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


def refresh(conn, days: int = 1, days_back: int = 2) -> dict:
    """Tennis singles fixtures and results. No prices are stored."""
    if not configured():
        return {"skipped": "no api key"}

    # Fetch everything before opening the write transaction: provider latency
    # and rate-limit sleeps must never hold the SQLite write lock.
    payloads: list[tuple[str, list[dict]]] = []
    errors: list[str] = []
    for sport_id, league in LEAGUES.items():
        for offset in range(-days_back, days + 1):
            day = (datetime.now(timezone.utc) + timedelta(days=offset)).strftime(
                "%Y-%m-%d"
            )
            time.sleep(1.0)  # free tier is request-rate limited
            try:
                payloads.append((league, _events(sport_id, day)))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{league} {day}: {str(exc)[:120]}")

    now = db.utcnow()
    inserted = updated = skipped = rescheduled = restored = 0
    corrections: list[str] = []
    with db.tx(conn):
        for league, events in payloads:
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
                detail = _set_detail(score) if final else None

                event_id = f"rundown-{event.get('event_id')}"
                existing = conn.execute(
                    "SELECT is_final, home_score, away_score, start_time_utc, score_detail FROM events WHERE id = ?",
                    (event_id,),
                ).fetchone()
                if existing:
                    if final and home_score is not None:
                        missing_detail = detail is not None and (
                            not existing["score_detail"]
                            or existing["score_detail"].startswith("{")
                        )
                        changed = (
                            existing["home_score"] != home_score
                            or existing["away_score"] != away_score
                            or missing_detail
                        )
                        if existing["is_final"] and not changed:
                            skipped += 1
                            continue
                        conn.execute(
                            "UPDATE events SET home_score = ?, away_score = ?, status = ?, is_final = 1, "
                            "score_detail = ?, updated_at = ? WHERE id = ?",
                            (
                                home_score,
                                away_score,
                                "final",
                                detail
                                or json.dumps({"source": SOURCE, "status": status}),
                                now,
                                event_id,
                            ),
                        )
                        updated += 1
                        if existing["is_final"]:
                            corrections.append(event_id)
                        continue
                    if existing["is_final"]:
                        skipped += 1
                        continue
                    try:
                        stored_start = _parse(existing["start_time_utc"])
                    except ValueError:
                        stored_start = None
                    if stored_start and abs((start - stored_start).total_seconds()) >= 300:
                        conn.execute(
                            "UPDATE events SET start_time_utc = ?, updated_at = ? WHERE id = ?",
                            (start_raw, now, event_id),
                        )
                        rescheduled += 1
                        if start > datetime.now(timezone.utc):
                            cursor = conn.execute(
                                "UPDATE predictions SET status = 'published', abstain_reason = NULL "
                                "WHERE event_id = ? AND status = 'unresolved'",
                                (event_id,),
                            )
                            restored += cursor.rowcount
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
                        (detail or json.dumps({"source": SOURCE, "status": status}))
                        if final
                        else None,
                        SOURCE,
                        "https://therundown.io",
                        LICENSE,
                        now,
                        now,
                    ),
                )
                inserted += 1
    for event_id in corrections:
        settlement.resettle_event(conn, event_id)
    log.info("therundown_refresh", extra={"status": "ok", "event_id": str(inserted)})
    return {
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "rescheduled": rescheduled,
        "restored": restored,
        "errors": errors[:3],
    }
