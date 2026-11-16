from __future__ import annotations

import logging
import re

from ..services import game

log = logging.getLogger("sportsprd.tennis_surface")

URL = "https://tennisabstract.com/reports/atp_surface_speed.html"
SOURCE = "tennisabstract"
LICENSE = "Tennis Abstract public report"


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def _parse_rows(rows: list[list[str]]) -> dict[str, dict]:
    events: dict[str, dict] = {}
    for row in rows:
        if len(row) < 5:
            continue
        date, tournament, surface, ace_pct, speed = (cell.strip() for cell in row[:5])
        if not re.match(r"\d{4}-\d{2}-\d{2}", date):
            continue
        try:
            value = float(speed)
        except ValueError:
            continue
        key = _slug(tournament)
        if key:
            events[key] = {
                "tournament": tournament,
                "date": date,
                "surface": surface,
                "ace_pct": ace_pct,
                "speed": value,
            }
    return events


def fetch() -> dict[str, dict]:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(
                user_agent=(
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
                )
            )
            page.goto(URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_selector("table", timeout=30000)
            rows = page.eval_on_selector_all(
                "table tr",
                "rows => rows.map(row => Array.from(row.querySelectorAll('td,th')).map(cell => cell.innerText.trim()))",
            )
        finally:
            browser.close()
    return _parse_rows(rows)


def refresh(conn) -> dict:
    events = fetch()
    if not events:
        return {"events": 0, "error": "empty surface table"}
    game.set_fact(conn, "tennis_surface_speed", {"events": events, "source_url": URL, "license": LICENSE})
    log.info("tennis_surface_refresh", extra={"status": "ok", "event_id": str(len(events))})
    return {"events": len(events)}
