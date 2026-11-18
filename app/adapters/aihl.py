from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone

from .. import db

log = logging.getLogger("sportsprd.aihl")

SOURCE = "flashscore"
LICENSE = "Flashscore public results (internal use only)"
PAGE_URL = "https://www.flashscore.info/ice-hockey/australia/aihl/results/"
LEAGUE = "Australian Ice Hockey League"
SEASON = "2026"

TEAM_NAMES = {
    "Adelaide": "Adelaide Adrenaline",
    "CBR Brave": "Canberra Brave",
    "Newcastle": "Newcastle Northstars",
    "Perth": "Perth Thunder",
}


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")


def fetch_rows(timeout: int = 60000) -> list[dict]:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(ignore_https_errors=True)
        page = context.new_page()
        page.goto(PAGE_URL, wait_until="networkidle", timeout=timeout)
        page.wait_for_timeout(2500)
        for _ in range(15):
            more = page.locator("text=Show more matches")
            if more.count() == 0:
                break
            try:
                more.first.click(timeout=2000)
            except Exception:
                break
            page.wait_for_timeout(1200)
        rows = page.evaluate(
            """() => Array.from(document.querySelectorAll('.event__match')).map(el => ({
                date: (el.querySelector('.event__stageTime') || {}).innerText || '',
                home: (el.querySelector('.event__homeParticipant [class*="wcl-name"]') || {}).innerText || '',
                away: (el.querySelector('.event__awayParticipant [class*="wcl-name"]') || {}).innerText || '',
                home_score: (el.querySelector('.event__score--home') || {}).innerText || '',
                away_score: (el.querySelector('.event__score--away') || {}).innerText || '',
                stage: (el.querySelector('[class*="wcl-stageContent"]') || {}).innerText || ''
            }))"""
        )
        browser.close()
    return rows


def _start_utc(value: str) -> str | None:
    match = re.match(r"(\d{2})\.(\d{2})\.\s*(\d{2}):(\d{2})", value or "")
    if not match:
        return None
    day, month, hour, minute = (int(part) for part in match.groups())
    try:
        parsed = datetime(2026, month, day, hour, minute, tzinfo=timezone.utc)
    except ValueError:
        return None
    return parsed.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _team(conn, name: str, now: str) -> str:
    team_id = f"aihl-{_slug(name)}"
    conn.execute(
        "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) "
        "VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
        "name = excluded.name, updated_at = excluded.updated_at",
        (team_id, "hockey", LEAGUE, name, name[:8].upper(), SOURCE, now),
    )
    return team_id


def refresh(conn, rows: list[dict] | None = None, now: str | None = None) -> dict:
    rows = rows if rows is not None else fetch_rows()
    now = now or db.utcnow()
    inserted = updated = skipped = 0
    with db.tx(conn):
        for row in rows:
            home_name = TEAM_NAMES.get((row.get("home") or "").strip(), (row.get("home") or "").strip())
            away_name = TEAM_NAMES.get((row.get("away") or "").strip(), (row.get("away") or "").strip())
            start = _start_utc(row.get("date") or "")
            try:
                home_score = int((row.get("home_score") or "").strip())
                away_score = int((row.get("away_score") or "").strip())
            except ValueError:
                home_score = away_score = None
            if not home_name or not away_name or not start or home_score is None or away_score is None:
                skipped += 1
                continue
            home_id = _team(conn, home_name, now)
            away_id = _team(conn, away_name, now)
            stage = (row.get("stage") or "").strip()
            detail = {
                "source": SOURCE,
                "stage": stage,
                "overtime": stage.upper() in ("AOT", "OT"),
                "shootout": stage.upper() == "SO",
            }
            event_id = f"aihl-{SEASON}-{_slug(home_name)}-{_slug(away_name)}-{start[:10].replace('-', '')}"
            existing = conn.execute("SELECT id FROM events WHERE id = ?", (event_id,)).fetchone()
            values = (
                start,
                home_score,
                away_score,
                json.dumps(detail),
                now,
                event_id,
            )
            if existing:
                conn.execute(
                    "UPDATE events SET start_time_utc = ?, home_score = ?, away_score = ?, "
                    "score_detail = ?, status = 'final', is_final = 1, updated_at = ? WHERE id = ?",
                    values,
                )
                updated += 1
            else:
                conn.execute(
                    "INSERT INTO events (id, sport, league, competition_id, region, country, season, "
                    "start_time_utc, home_team_id, away_team_id, venue, status, is_final, home_score, "
                    "away_score, score_detail, source, source_url, license, ingested_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        event_id,
                        "hockey",
                        LEAGUE,
                        "aihl",
                        "Australia",
                        "AU",
                        SEASON,
                        start,
                        home_id,
                        away_id,
                        None,
                        "final",
                        1,
                        home_score,
                        away_score,
                        json.dumps(detail),
                        SOURCE,
                        PAGE_URL,
                        LICENSE,
                        now,
                        now,
                    ),
                )
                inserted += 1
    log.info("aihl_refresh", extra={"status": "ok", "event_id": str(inserted)})
    return {"inserted": inserted, "updated": updated, "skipped": skipped, "rows": len(rows)}
