from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone

import requests

from .. import db
from ..services import game, journal
from .evidence import clean

log = logging.getLogger("sportsprd.search")

TAVILY_URL = "https://api.tavily.com/search"
FIRECRAWL_URL = "https://api.firecrawl.dev/v1/search"


def _tavily(query: str, limit: int = 5) -> list[dict]:
    key = os.environ.get("TAVILY_API_KEY", "")
    if not key:
        return []
    resp = requests.post(
        TAVILY_URL,
        json={"api_key": key, "query": query, "max_results": limit, "search_depth": "basic"},
        timeout=25,
    )
    resp.raise_for_status()
    return [
        {
            "title": clean(item.get("title")),
            "url": item.get("url", ""),
            "snippet": clean(item.get("content")),
            "published": item.get("published_date"),
        }
        for item in resp.json().get("results", [])
    ]


def _firecrawl(query: str, limit: int = 5) -> list[dict]:
    key = os.environ.get("FIRECRAWL_API_KEY", "")
    if not key:
        return []
    resp = requests.post(
        FIRECRAWL_URL,
        headers={"Authorization": f"Bearer {key}"},
        json={"query": query, "limit": limit},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json().get("data", [])
    return [
        {
            "title": clean(item.get("title")),
            "url": item.get("url", ""),
            "snippet": clean(item.get("description") or item.get("markdown")),
            "published": None,
        }
        for item in data
    ]


def search(query: str, limit: int = 5) -> tuple[list[dict], str]:
    try:
        results = _tavily(query, limit)
        if results:
            return results, "tavily"
    except Exception as exc:  # noqa: BLE001
        log.warning("tavily_failed", extra={"status": "error", "detail": str(exc)[:120]})
    try:
        results = _firecrawl(query, limit)
        if results:
            return results, "firecrawl"
    except Exception as exc:  # noqa: BLE001
        log.warning("firecrawl_failed", extra={"status": "error", "detail": str(exc)[:120]})
    return [], "none"


def _event(conn, event_id: str) -> dict | None:
    row = conn.execute(
        "SELECT e.id, e.sport, e.start_time_utc, th.name AS home_name, ta.name AS away_name "
        "FROM events e LEFT JOIN teams th ON th.id = e.home_team_id LEFT JOIN teams ta ON ta.id = e.away_team_id "
        "WHERE e.id = ?",
        (event_id,),
    ).fetchone()
    return dict(row) if row else None


def _query(event: dict) -> str:
    if event["sport"] == "tennis":
        return f"{event['away_name']} vs {event['home_name']} tennis match preview injury surface"
    if event["sport"] == "volleyball":
        return f"{event['away_name']} vs {event['home_name']} volleyball match preview injury report"
    if event["sport"] == "esports":
        return f"{event['away_name']} vs {event['home_name']} Dota 2 match preview roster"
    return f"{event['away_name']} at {event['home_name']} NHL injury report probable goalie lineup"


def _fetch(conn, event: dict, now: str) -> tuple[int, str | None]:
    query = _query(event)
    started = time.perf_counter()
    try:
        results, provider = search(query, limit=5)
    except Exception as exc:  # noqa: BLE001
        journal.record_provider_attempt(
            conn, "search", query[:60], "error", int((time.perf_counter() - started) * 1000), str(exc)[:200]
        )
        return 0, None
    journal.record_provider_attempt(
        conn, "search", query[:60], "ok", int((time.perf_counter() - started) * 1000), provider
    )
    linked = 0
    with db.tx(conn):
        for item in results:
            if not item["url"] or not item["title"]:
                continue
            if not str(item["url"]).lower().startswith(("http://", "https://")):
                continue
            evidence_id = hashlib.sha256(f"{event['id']}:{item['url']}".encode()).hexdigest()[:24]
            conn.execute(
                "INSERT OR REPLACE INTO evidence (id, event_id, sport, source, url, title, snippet, published_at, retrieved_at, reliability, flags) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    evidence_id,
                    event["id"],
                    event["sport"],
                    provider,
                    item["url"],
                    item["title"],
                    item["snippet"],
                    item["published"],
                    now,
                    0.7 if provider == "tavily" else 0.6,
                    "search",
                ),
            )
            linked += 1
    return linked, provider


def fetch_event(conn, event_id: str) -> dict | None:
    event = _event(conn, event_id)
    if not event:
        return None
    published = conn.execute(
        "SELECT 1 FROM predictions WHERE event_id = ? AND status = 'published' LIMIT 1", (event_id,)
    ).fetchone()
    if not published:
        return {"linked": 0, "existing": 0, "provider": "not_published"}
    existing = conn.execute("SELECT COUNT(*) AS n FROM evidence WHERE event_id = ?", (event_id,)).fetchone()["n"]
    if existing:
        return {"linked": 0, "existing": existing, "provider": "cache"}
    last = conn.execute(
        "SELECT requested_at FROM research_requests WHERE event_id = ?", (event_id,)
    ).fetchone()
    if last:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(last["requested_at"].replace("Z", "+00:00"))).total_seconds()
        if age < 600:
            return {"linked": 0, "existing": 0, "provider": "cooldown"}
    budget_row = conn.execute("SELECT value_json FROM board_facts WHERE key = 'research_budget'").fetchone()
    today = datetime.now(timezone.utc).date().isoformat()
    try:
        budget = json.loads(budget_row["value_json"]) if budget_row else {}
    except (TypeError, ValueError):
        budget = {}
    used = int(budget.get("count") or 0) if budget.get("date") == today else 0
    if used >= 40:
        return {"linked": 0, "existing": 0, "provider": "budget"}
    with db.tx(conn):
        conn.execute(
            "INSERT OR REPLACE INTO research_requests (event_id, requested_at) VALUES (?, ?)",
            (event_id, db.utcnow()),
        )
    game.set_fact(conn, "research_budget", {"date": today, "count": used + 1})
    linked, provider = _fetch(conn, event, db.utcnow())
    return {"linked": linked, "existing": 0, "provider": provider}


def refresh(conn, max_events: int = 15) -> dict:
    now = db.utcnow()
    horizon = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat().replace("+00:00", "Z")
    events = [
        dict(r)
        for r in conn.execute(
            """
            SELECT e.id, e.sport, e.start_time_utc, th.name AS home_name, ta.name AS away_name
            FROM events e
            LEFT JOIN teams th ON th.id = e.home_team_id
            LEFT JOIN teams ta ON ta.id = e.away_team_id
            WHERE e.sport IN ('hockey', 'tennis', 'volleyball', 'esports') AND e.is_final = 0 AND e.start_time_utc BETWEEN ? AND ?
              AND EXISTS (SELECT 1 FROM predictions p WHERE p.event_id = e.id AND p.status = 'published')
              AND NOT EXISTS (SELECT 1 FROM evidence v WHERE v.event_id = e.id)
            ORDER BY e.start_time_utc LIMIT ?
            """,
            (now, horizon, max_events),
        ).fetchall()
    ]

    linked = 0
    sources: dict[str, int] = {}
    for event in events:
        count, provider = _fetch(conn, event, now)
        linked += count
        if provider:
            sources[provider] = sources.get(provider, 0) + 1
    log.info("search_refresh", extra={"status": "ok", "event_id": str(linked)})
    return {"events": len(events), "linked": linked, "sources": sources}
