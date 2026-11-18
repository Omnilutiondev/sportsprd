from __future__ import annotations

import csv
import io
import json
import logging
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests

from .. import db

log = logging.getLogger("sportsprd.volleyball_australia")

CSV_URL = (
    "https://docs.google.com/spreadsheets/d/e/"
    "2PACX-1vRR5rRTi1Pkfnffz1KFHhdY2eizaobms49fWk1yztbp9N2DDU2eQnPUVsQ4nzCwPA/"
    "pub?gid=1437045452&single=true&output=csv"
)
PAGE_URL = "https://superleague.volleyball.org.au/2026season/fixtures/"
SOURCE = "volleyball-australia"
LICENSE = "Volleyball Australia public results (Google Sheets)"
LEAGUE = "Australian Volleyball Super League"


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")


def _fetch_rows(timeout: int = 30) -> list[dict]:
    resp = requests.get(CSV_URL, timeout=timeout)
    resp.raise_for_status()
    return list(csv.DictReader(io.StringIO(resp.text)))


def _tz_for(venue: str | None):
    text = (venue or "").lower()
    if "perth" in text or re.search(r"\bwa\b", text):
        return ZoneInfo("Australia/Perth")
    if "adelaide" in text or re.search(r"\bsa\b", text):
        return ZoneInfo("Australia/Adelaide")
    if "brisbane" in text or "qld" in text or "queensland" in text:
        return ZoneInfo("Australia/Brisbane")
    return ZoneInfo("Australia/Sydney")


def _start_utc(date_text: str, time_text: str, venue: str | None) -> str | None:
    try:
        parsed = datetime.strptime(f"{date_text} 2026 {time_text}", "%a %d %b %Y %I:%M %p")
    except ValueError:
        return None
    local = parsed.replace(tzinfo=_tz_for(venue))
    return local.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _sets(row: dict) -> tuple[int, int, list[int], list[int]]:
    home_sets = away_sets = 0
    home_lines: list[int] = []
    away_lines: list[int] = []
    for index in range(1, 6):
        try:
            home = int(row.get(f"H{index}") or 0)
            away = int(row.get(f"A{index}") or 0)
        except (TypeError, ValueError):
            continue
        if home == 0 and away == 0:
            continue
        home_lines.append(home)
        away_lines.append(away)
        if home > away:
            home_sets += 1
        elif away > home:
            away_sets += 1
    return home_sets, away_sets, home_lines, away_lines


def _team(conn, division: str, name: str, now: str) -> str:
    team_id = f"avsl-{division}-{_slug(name)}"
    conn.execute(
        "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) "
        "VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
        "name = excluded.name, league = excluded.league, updated_at = excluded.updated_at",
        (team_id, "volleyball", f"AVSL {division.title()}", name, name[:8].upper(), SOURCE, now),
    )
    return team_id


def refresh(conn, rows: list[dict] | None = None, now: str | None = None) -> dict:
    rows = rows if rows is not None else _fetch_rows()
    now = now or db.utcnow()
    inserted = updated = skipped = 0
    with db.tx(conn):
        for row in rows:
            division = (row.get("Division") or "").strip()
            home_name = (row.get("Home") or "").strip()
            away_name = (row.get("Away") or "").strip()
            date_text = (row.get("Date") or "").strip()
            time_text = (row.get("Time") or "").strip()
            if division not in ("Men", "Women") or not home_name or not away_name:
                skipped += 1
                continue
            start = _start_utc(date_text, time_text, row.get("Venue"))
            if not start:
                skipped += 1
                continue
            status = (row.get("Status") or "").strip()
            final = status.lower() == "final"
            home_sets, away_sets, home_lines, away_lines = _sets(row)
            if final and home_sets == away_sets:
                skipped += 1
                continue
            home_id = _team(conn, division.lower(), home_name, now)
            away_id = _team(conn, division.lower(), away_name, now)
            round_name = (row.get("Round") or "Round").strip()
            event_id = "-".join(
                (
                    "avsl",
                    "2026",
                    division.lower(),
                    _slug(round_name),
                    _slug(home_name),
                    _slug(away_name),
                    start[:10].replace("-", ""),
                )
            )
            detail = {
                "source": SOURCE,
                "division": division,
                "round": round_name,
                "status": status,
                "sets": [home_sets, away_sets] if final else None,
                "linescores": {"home": home_lines, "away": away_lines} if final else None,
            }
            existing = conn.execute("SELECT id FROM events WHERE id = ?", (event_id,)).fetchone()
            values = (
                start,
                "final" if final else "scheduled",
                1 if final else 0,
                home_sets if final else None,
                away_sets if final else None,
                json.dumps(detail),
                (row.get("Venue") or "").strip() or None,
                f"avsl-{division.lower()}",
                "Australia",
                "AU",
                now,
                event_id,
            )
            if existing:
                conn.execute(
                    "UPDATE events SET start_time_utc = ?, status = ?, is_final = ?, home_score = ?, "
                    "away_score = ?, score_detail = ?, venue = COALESCE(?, venue), competition_id = ?, "
                    "region = ?, country = ?, updated_at = ? WHERE id = ?",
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
                        "volleyball",
                        f"AVSL {division}",
                        f"avsl-{division.lower()}",
                        "Australia",
                        "AU",
                        "2026",
                        start,
                        home_id,
                        away_id,
                        (row.get("Venue") or "").strip() or None,
                        "final" if final else "scheduled",
                        1 if final else 0,
                        home_sets if final else None,
                        away_sets if final else None,
                        json.dumps(detail),
                        SOURCE,
                        PAGE_URL,
                        LICENSE,
                        now,
                        now,
                    ),
                )
                inserted += 1
    log.info("volleyball_australia_refresh", extra={"status": "ok", "event_id": str(inserted)})
    return {"inserted": inserted, "updated": updated, "skipped": skipped, "rows": len(rows)}
