from __future__ import annotations

import hashlib
import html
import logging
import re
import time
from datetime import datetime, timedelta, timezone

import requests

from .. import db
from ..services import journal

log = logging.getLogger("sportsprd.evidence")

SOURCE = "espn-nhl-news"
SOURCE_URL = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/news"
RELIABILITY = 0.6
MAX_SNIPPET = 400
TAG_RE = re.compile(r"<[^>]{0,200}>")
SCRIPT_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.IGNORECASE | re.DOTALL)
WS_RE = re.compile(r"\s+")


def clean(text: str | None) -> str:
    if not text:
        return ""
    unescaped = html.unescape(text)
    without_blocks = SCRIPT_RE.sub(" ", unescaped)
    stripped = TAG_RE.sub(" ", without_blocks)
    return WS_RE.sub(" ", stripped).strip()[:MAX_SNIPPET]


def fetch_articles(session: requests.Session | None = None, limit: int = 20) -> list[dict]:
    http = session or requests.Session()
    http.headers.setdefault("User-Agent", "sportsprd/0.1 (evidence; contact via site)")
    resp = http.get(SOURCE_URL, params={"limit": limit}, timeout=20)
    resp.raise_for_status()
    payload = resp.json()
    articles = []
    for item in payload.get("articles", []):
        link = ((item.get("links") or {}).get("web") or {}).get("href") or ""
        articles.append(
            {
                "headline": clean(item.get("headline")),
                "description": clean(item.get("description")),
                "published": item.get("published"),
                "url": link,
            }
        )
    return articles


def _matches(text: str, teams: list[dict]) -> list[str]:
    lowered = text.lower()
    hits = []
    for team in teams:
        name = (team.get("name") or "").lower()
        abbrev = (team.get("abbreviation") or "").lower()
        if name and re.search(rf"\b{re.escape(name)}\b", lowered):
            hits.append(team["event_id"])
        elif abbrev and re.search(rf"\b{re.escape(abbrev)}\b", lowered):
            hits.append(team["event_id"])
    return hits


def refresh(conn, session: requests.Session | None = None, days: int = 7) -> dict:
    now = db.utcnow()
    horizon = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat().replace("+00:00", "Z")
    teams = [
        dict(r)
        for r in conn.execute(
            """
            SELECT e.id AS event_id, e.home_team_id, th.name AS home_name, th.abbreviation AS home_abbrev,
                   ta.name AS away_name, ta.abbreviation AS away_abbrev
            FROM events e
            LEFT JOIN teams th ON th.id = e.home_team_id
            LEFT JOIN teams ta ON ta.id = e.away_team_id
            WHERE e.sport = 'hockey' AND e.is_final = 0 AND e.start_time_utc BETWEEN ? AND ?
            """,
            (now, horizon),
        ).fetchall()
    ]
    lookup: list[dict] = []
    for row in teams:
        lookup.append({"event_id": row["event_id"], "name": row["home_name"], "abbreviation": row["home_abbrev"]})
        lookup.append({"event_id": row["event_id"], "name": row["away_name"], "abbreviation": row["away_abbrev"]})

    started = time.perf_counter()
    try:
        articles = fetch_articles(session)
    except Exception as exc:
        journal.record_provider_attempt(
            conn, SOURCE, "news", "error", int((time.perf_counter() - started) * 1000), str(exc)[:200]
        )
        raise
    journal.record_provider_attempt(
        conn, SOURCE, "news", "ok", int((time.perf_counter() - started) * 1000), None
    )
    inserted = 0
    with db.tx(conn):
        conn.execute(
            "INSERT OR REPLACE INTO source_reliability (source, score, notes, updated_at) VALUES (?,?,?,?)",
            (SOURCE, RELIABILITY, "Allowlisted public news API; headlines and snippets only.", now),
        )
        for article in articles:
            if not article["url"]:
                continue
            text = f"{article['headline']} {article['description']}"
            for event_id in sorted(set(_matches(text, lookup))):
                evidence_id = hashlib.sha256(f"{event_id}:{article['url']}".encode()).hexdigest()[:24]
                conn.execute(
                    "INSERT OR REPLACE INTO evidence (id, event_id, sport, source, url, title, snippet, published_at, retrieved_at, reliability, flags) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        evidence_id,
                        event_id,
                        "hockey",
                        SOURCE,
                        article["url"],
                        article["headline"],
                        article["description"],
                        article["published"],
                        now,
                        RELIABILITY,
                        "headline_only",
                    ),
                )
                inserted += 1
    log.info("evidence_refresh", extra={"status": "ok", "event_id": str(inserted)})
    return {"articles": len(articles), "linked": inserted}
