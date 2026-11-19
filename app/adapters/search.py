from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone

import requests

from .. import db
from ..config import settings
from ..services import game, journal
from ..services.common import event as _load_event
from . import source_catalog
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
    row = _load_event(conn, event_id)
    return dict(row) if row else None


def _query(event: dict) -> str:
    if event["sport"] == "tennis":
        return f"{event['away_name']} vs {event['home_name']} tennis match preview injury surface"
    if event["sport"] == "volleyball":
        return f"{event['away_name']} vs {event['home_name']} volleyball match preview injury report"
    if event["sport"] == "esports":
        return f"{event['away_name']} vs {event['home_name']} Dota 2 match preview roster"
    region = event.get("region")
    if region == "Europe":
        return f"{event['away_name']} vs {event['home_name']} hockey match preview injury lineup form"
    if region == "Australia":
        return f"{event['away_name']} vs {event['home_name']} AIHL hockey match preview injury lineup form"
    return f"{event['away_name']} at {event['home_name']} NHL injury report probable goalie lineup"


def _fetch(conn, event: dict, now: str, max_queries: int | None = None) -> tuple[int, str | None, int]:
    limit = max_queries if max_queries is not None else settings.search_max_queries_per_event
    queries = source_catalog.queries_for_event(event, max(0, limit - 1))
    queries.append({"source": "web", "query": _query(event), "internal": False})
    queries = queries[:limit]

    found: dict[str, tuple[dict, str, str, float]] = {}
    providers: list[str] = []
    used = 0
    for item_query in queries:
        used += 1
        started = time.perf_counter()
        try:
            results, provider = search(item_query["query"], limit=3 if item_query["source"] != "web" else 5)
        except Exception as exc:  # noqa: BLE001
            journal.record_provider_attempt(
                conn,
                "search",
                f"{item_query['source']}:{item_query['query'][:50]}",
                "error",
                int((time.perf_counter() - started) * 1000),
                str(exc)[:200],
            )
            continue
        journal.record_provider_attempt(
            conn,
            "search",
            f"{item_query['source']}:{item_query['query'][:50]}",
            "ok",
            int((time.perf_counter() - started) * 1000),
            provider,
        )
        if provider and provider not in providers:
            providers.append(provider)
        for item in results:
            url = str(item.get("url") or "")
            if not url.lower().startswith(("http://", "https://")) or not item.get("title"):
                continue
            source = source_catalog.source_for_url(url)
            internal = (
                item_query["internal"]
                or (source and source["display"] == "internal")
                or source_catalog.is_internal_url(url)
            )
            flags = "search,internal" if internal else "search"
            source_id = source["id"] if source else provider
            reliability = source["reliability"] if source else (0.7 if provider == "tavily" else 0.6)
            found.setdefault(url, (item, source_id, flags, reliability))

    linked = 0
    with db.tx(conn):
        for url, (item, source_id, flags, reliability) in found.items():
            evidence_id = hashlib.sha256(f"{event['id']}:{url}".encode()).hexdigest()[:24]
            conn.execute(
                "INSERT OR REPLACE INTO evidence (id, event_id, sport, source, url, title, snippet, published_at, retrieved_at, reliability, flags) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    evidence_id,
                    event["id"],
                    event["sport"],
                    source_id,
                    url,
                    item["title"],
                    item["snippet"],
                    item["published"],
                    now,
                    reliability,
                    flags,
                ),
            )
            linked += 1
    return linked, ",".join(providers) or None, used


def _budget(conn) -> tuple[str, int]:
    row = conn.execute("SELECT value_json FROM board_facts WHERE key = 'research_budget'").fetchone()
    today = datetime.now(timezone.utc).date().isoformat()
    try:
        budget = json.loads(row["value_json"]) if row else {}
    except (TypeError, ValueError):
        budget = {}
    used = int(budget.get("count") or 0) if budget.get("date") == today else 0
    return today, used


def _spend(conn, today: str, used: int, queries: int) -> None:
    game.set_fact(conn, "research_budget", {"date": today, "count": used + queries})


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
    today, used = _budget(conn)
    remaining = settings.search_daily_query_budget - used
    if remaining <= 0:
        return {"linked": 0, "existing": 0, "provider": "budget"}
    with db.tx(conn):
        conn.execute(
            "INSERT OR REPLACE INTO research_requests (event_id, requested_at) VALUES (?, ?)",
            (event_id, db.utcnow()),
        )
    linked, provider, queries = _fetch(
        conn,
        event,
        db.utcnow(),
        max_queries=min(settings.search_max_queries_per_event, remaining),
    )
    _spend(conn, today, used, queries)
    return {"linked": linked, "existing": 0, "provider": provider, "queries": queries}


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

    today, used = _budget(conn)
    start_used = used
    linked = queries = 0
    sources: dict[str, int] = {}
    for event in events:
        remaining = settings.search_daily_query_budget - used
        if remaining <= 0:
            break
        count, provider, spent = _fetch(
            conn,
            event,
            now,
            max_queries=min(settings.search_max_queries_per_event, remaining),
        )
        used += spent
        queries += spent
        linked += count
        if provider:
            sources[provider] = sources.get(provider, 0) + 1
    _spend(conn, today, start_used, queries)
    log.info("search_refresh", extra={"status": "ok", "event_id": str(linked)})
    return {"events": len(events), "linked": linked, "queries": queries, "sources": sources}
