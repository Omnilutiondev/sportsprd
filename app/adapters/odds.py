from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Iterable

import requests

from .. import db
from ..config import settings
from ..services import journal

log = logging.getLogger("sportsprd.odds")

SOURCE = "the-odds-api"
LICENSE = "The Odds API terms"
WS_RE = re.compile(r"[^a-z0-9]+")

SPORT_KEYS = {"hockey": "icehockey_nhl"}


class OddsClient:
    def __init__(self, key: str | None = None, base: str | None = None) -> None:
        self.key = key or settings.odds_api_key
        self.base = (base or settings.odds_api_base).rstrip("/")
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "sportsprd/0.1 (odds ingestion)"})

    def _get(self, path: str, params: dict | None = None) -> list | dict:
        if not self.key:
            raise RuntimeError("ODDS_API_KEY is not configured")
        query = {"apiKey": self.key, **(params or {})}
        started = time.perf_counter()
        try:
            resp = self.session.get(f"{self.base}{path}", params=query, timeout=25)
        except Exception as exc:
            raise RuntimeError(f"odds request failed: {str(exc)[:200]}".replace(self.key or "\0", "[redacted]")) from exc
        latency = int((time.perf_counter() - started) * 1000)
        if resp.status_code != 200:
            raise RuntimeError(f"odds API HTTP {resp.status_code}")
        return resp.json()

    def sports(self) -> list[dict]:
        return self._get("/sports")

    def events(self, sport_key: str) -> list[dict]:
        return self._get(f"/sports/{sport_key}/events")

    def odds(self, sport_key: str, regions: str | None = None, markets: str | None = None) -> list[dict]:
        return self._get(
            f"/sports/{sport_key}/odds",
            {
                "regions": regions or settings.odds_regions,
                "markets": markets or settings.odds_markets,
                "oddsFormat": "decimal",
                "dateFormat": "iso",
            },
        )


def _norm(value: str) -> str:
    return WS_RE.sub("", (value or "").lower())


def _same_team(a: str, b: str) -> bool:
    left, right = _norm(a), _norm(b)
    if not left or not right:
        return False
    return left == right or left in right or right in left


def _match_event(conn, sport: str, home: str, away: str, commence: str) -> str | None:
    start = datetime.fromisoformat(commence.replace("Z", "+00:00"))
    window_start = (start - timedelta(hours=12)).isoformat().replace("+00:00", "Z")
    window_end = (start + timedelta(hours=12)).isoformat().replace("+00:00", "Z")
    rows = conn.execute(
        "SELECT e.id, e.start_time_utc, th.name AS home_name, ta.name AS away_name "
        "FROM events e LEFT JOIN teams th ON th.id = e.home_team_id LEFT JOIN teams ta ON ta.id = e.away_team_id "
        "WHERE e.sport = ? AND e.is_final = 0 AND e.start_time_utc BETWEEN ? AND ?",
        (sport, window_start, window_end),
    ).fetchall()
    best = None
    best_gap = None
    for row in rows:
        if not (
            (_same_team(row["home_name"] or "", home) and _same_team(row["away_name"] or "", away))
            or (_same_team(row["home_name"] or "", away) and _same_team(row["away_name"] or "", home))
        ):
            continue
        try:
            gap = abs((datetime.fromisoformat(row["start_time_utc"].replace("Z", "+00:00")) - start).total_seconds())
        except ValueError:
            continue
        if best_gap is None or gap < best_gap:
            best, best_gap = row["id"], gap
    return best


def _validate(market: str, line: float | None, price: float) -> str | None:
    if not (1.01 <= price <= 50.0):
        return "price_out_of_range"
    if market == "totals" and (line is None or not (0.5 <= line <= 15.0)):
        return "line_out_of_range"
    if market == "spreads" and (line is None or not (-5.0 <= line <= 5.0)):
        return "line_out_of_range"
    return None


def ingest(conn, sport: str = "hockey", client: OddsClient | None = None) -> dict:
    client = client or OddsClient()
    sport_key = SPORT_KEYS.get(sport, sport)
    started = time.perf_counter()
    try:
        events = client.odds(sport_key)
    except Exception as exc:
        journal.record_provider_attempt(
            conn, SOURCE, sport_key, "error", int((time.perf_counter() - started) * 1000), str(exc)[:200]
        )
        raise
    journal.record_provider_attempt(
        conn, SOURCE, sport_key, "ok", int((time.perf_counter() - started) * 1000), None
    )

    now = db.utcnow()
    raw = normalized = validated = quarantined = unmatched = 0
    with db.tx(conn):
        for event in events:
            event_id = _match_event(
                conn, sport, event.get("home_team", ""), event.get("away_team", ""), event.get("commence_time", "")
            )
            if not event_id:
                unmatched += 1
                continue
            conn.execute(
                "INSERT INTO odds_raw (event_id, provider, market, payload_json, captured_at) VALUES (?,?,?,?,?)",
                (event_id, SOURCE, settings.odds_markets, json.dumps({"id": event.get("id"), "bookmakers": len(event.get("bookmakers", []))}), now),
            )
            raw += 1
            for bookmaker in event.get("bookmakers", []):
                for market in bookmaker.get("markets", []):
                    market_key = market.get("key", "")
                    if market_key not in ("h2h", "spreads", "totals"):
                        continue
                    prices = []
                    for outcome in market.get("outcomes", []):
                        try:
                            price = float(outcome.get("price"))
                        except (TypeError, ValueError):
                            price = None
                        line = outcome.get("point")
                        line = float(line) if isinstance(line, (int, float)) else None
                        side = str(outcome.get("name", ""))
                        if price is None:
                            continue
                        prices.append(price)
                        reason = _validate(market_key, line, price)
                        if reason:
                            quarantined += 1
                            conn.execute(
                                "INSERT INTO odds_quarantine (event_id, provider, market, reason, payload_json, captured_at) VALUES (?,?,?,?,?,?)",
                                (event_id, SOURCE, market_key, reason, json.dumps({"side": side, "price": price, "line": line}), now),
                            )
                            continue
                        conn.execute(
                            "INSERT INTO odds_normalized (event_id, provider, market, side, line, decimal_odds, captured_at) VALUES (?,?,?,?,?,?,?)",
                            (event_id, SOURCE, market_key, side, line, price, now),
                        )
                        conn.execute(
                            "INSERT INTO odds_validated (event_id, provider, market, side, line, decimal_odds, captured_at) VALUES (?,?,?,?,?,?,?)",
                            (event_id, SOURCE, market_key, side, line, price, now),
                        )
                        normalized += 1
                        validated += 1
                    if market_key == "h2h" and len(prices) >= 2:
                        overround = sum(1 / p for p in prices if p > 1)
                        if overround < 0.9 or overround > 1.2:
                            quarantined += 1
                            conn.execute(
                                "INSERT INTO odds_quarantine (event_id, provider, market, reason, payload_json, captured_at) VALUES (?,?,?,?,?,?)",
                                (event_id, SOURCE, "h2h", "implied_probability_sum", json.dumps({"overround": round(overround, 4)}), now),
                            )

    log.info("odds_ingest", extra={"status": "ok", "event_id": str(validated)})
    return {
        "events": raw,
        "normalized": normalized,
        "validated": validated,
        "quarantined": quarantined,
        "unmatched": unmatched,
    }


def _resolve_player(conn, league: str, name: str):
    row = conn.execute(
        "SELECT id, name FROM teams WHERE sport = 'tennis' AND league = ? AND lower(name) = lower(?)",
        (league, name),
    ).fetchone()
    if row:
        return row
    target = _norm(name)
    if not target:
        return None
    for candidate in conn.execute(
        "SELECT id, name FROM teams WHERE sport = 'tennis' AND league = ?", (league,)
    ).fetchall():
        other = _norm(candidate["name"])
        if other and (other in target or target in other):
            return candidate
    return None


def ingest_tennis(conn, max_tournaments: int = 1, client: OddsClient | None = None) -> dict:
    """Internal market snapshots for tennis. No prices are displayed publicly."""
    client = client or OddsClient()
    sports = client.sports()
    keys = [
        s["key"]
        for s in sports
        if s.get("active") and str(s.get("key", "")).startswith("tennis_")
    ][:max_tournaments]
    now = db.utcnow()
    stored = matched = 0
    with db.tx(conn):
        for key in keys:
            try:
                events = client.odds(key)
            except Exception:
                continue
            for event in events:
                home = event.get("home_team") or ""
                away = event.get("away_team") or ""
                commence = event.get("commence_time") or ""
                event_id = _match_event(conn, "tennis", home, away, commence)
                if not event_id:
                    continue
                matched += 1
                for bookmaker in event.get("bookmakers", []):
                    for market in bookmaker.get("markets", []):
                        market_key = market.get("key", "")
                        if market_key not in ("h2h", "spreads", "totals"):
                            continue
                        for outcome in market.get("outcomes", []):
                            try:
                                price = float(outcome.get("price"))
                            except (TypeError, ValueError):
                                continue
                            line = outcome.get("point")
                            line = float(line) if isinstance(line, (int, float)) else None
                            if _validate(market_key, line, price):
                                continue
                            conn.execute(
                                "INSERT INTO odds_normalized (event_id, provider, market, side, line, decimal_odds, captured_at) "
                                "VALUES (?,?,?,?,?,?,?)",
                                (event_id, SOURCE, market_key, str(outcome.get("name", "")), line, price, now),
                            )
                            stored += 1
    log.info("tennis_odds", extra={"status": "ok", "event_id": str(stored)})
    return {"tournaments": keys, "events": matched, "stored": stored}


def _tennis_duplicate(conn, home_id: str, away_id: str, commence: str) -> bool:
    start = datetime.fromisoformat(commence.replace("Z", "+00:00"))
    rows = conn.execute(
        "SELECT start_time_utc FROM events WHERE sport = 'tennis' "
        "AND ((home_team_id = ? AND away_team_id = ?) OR (home_team_id = ? AND away_team_id = ?))",
        (home_id, away_id, away_id, home_id),
    ).fetchall()
    for row in rows:
        try:
            gap = abs((datetime.fromisoformat(row["start_time_utc"].replace("Z", "+00:00")) - start).total_seconds())
        except ValueError:
            continue
        if gap <= 36 * 3600:
            return True
    return False


def tennis_fixtures(conn, max_tournaments: int = 3, client: OddsClient | None = None) -> dict:
    client = client or OddsClient()
    sports = client.sports()
    keys = [
        s["key"]
        for s in sports
        if s.get("active") and str(s.get("key", "")).startswith("tennis_")
    ][:max_tournaments]

    inserted = 0
    skipped = 0
    now = db.utcnow()
    with db.tx(conn):
        for key in keys:
            league = "WTA" if "wta" in key else "ATP"
            try:
                events = client.events(key)
            except Exception:
                continue
            for event in events:
                home_name = event.get("home_team") or ""
                away_name = event.get("away_team") or ""
                commence = event.get("commence_time")
                if not home_name or not away_name or not commence:
                    skipped += 1
                    continue
                home = _resolve_player(conn, league, home_name)
                away = _resolve_player(conn, league, away_name)
                if not home or not away:
                    skipped += 1
                    continue
                if _tennis_duplicate(conn, home["id"], away["id"], commence):
                    skipped += 1
                    continue
                event_id = f"odds-{event.get('id')}"
                conn.execute(
                    "INSERT OR REPLACE INTO events (id, sport, league, season, start_time_utc, home_team_id, away_team_id, venue, status, is_final, source, source_url, license, ingested_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        event_id,
                        "tennis",
                        league,
                        str(datetime.fromisoformat(commence.replace("Z", "+00:00")).year),
                        commence,
                        home["id"],
                        away["id"],
                        event.get("sport_title"),
                        "scheduled",
                        0,
                        SOURCE,
                        "https://the-odds-api.com",
                        LICENSE,
                        now,
                        now,
                    ),
                )
                inserted += 1
    log.info("tennis_fixtures", extra={"status": "ok", "event_id": str(inserted)})
    return {"tournaments": keys, "events": inserted, "skipped": skipped}
