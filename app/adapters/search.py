from __future__ import annotations

import hashlib
import logging
import os
import time
from datetime import datetime, timedelta, timezone

import requests

from .. import db
from ..services import journal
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
            WHERE e.sport IN ('hockey', 'tennis') AND e.is_final = 0 AND e.start_time_utc BETWEEN ? AND ?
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
        if event["sport"] == "tennis":
            query = f"{event['away_name']} vs {event['home_name']} tennis match preview"
        else:
            query = f"{event['away_name']} at {event['home_name']} NHL injury report lineup"
        started = time.perf_counter()
        try:
            results, provider = search(query, limit=5)
        except Exception as exc:  # noqa: BLE001
            journal.record_provider_attempt(
                conn, "search", query[:60], "error", int((time.perf_counter() - started) * 1000), str(exc)[:200]
            )
            continue
        journal.record_provider_attempt(
            conn, "search", query[:60], "ok", int((time.perf_counter() - started) * 1000), provider
        )
        sources[provider] = sources.get(provider, 0) + 1
        with db.tx(conn):
            for item in results:
                if not item["url"] or not item["title"]:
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
    log.info("search_refresh", extra={"status": "ok", "event_id": str(linked)})
    return {"events": len(events), "linked": linked, "sources": sources}
