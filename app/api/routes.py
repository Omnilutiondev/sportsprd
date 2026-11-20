from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query

from .. import db
from ..adapters import search as search_adapter
from ..services import analytics, brief, common, factors, game, insights, journal, queue, reasoning, redact

router = APIRouter(prefix="/api/v1")


def _conn():
    return db.connect()


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _ts_bound(value: str | None) -> str | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid date range") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return _iso(parsed)


@router.get("/competitions")
def competitions(
    sport: str | None = Query(None, pattern="^(hockey|tennis|volleyball|esports)$"),
    region: str | None = Query(None, pattern="^(US|Europe|Australia|Global)$"),
):
    clauses = ["1=1"]
    params: list = []
    if sport:
        clauses.append("c.sport = ?")
        params.append(sport)
    if region:
        clauses.append("c.region = ?")
        params.append(region)
    conn = _conn()
    try:
        rows = conn.execute(
            "SELECT c.*, COUNT(e.id) AS events, "
            "SUM(CASE WHEN e.is_final = 1 THEN 1 ELSE 0 END) AS finals "
            "FROM competitions c LEFT JOIN events e ON e.competition_id = c.id AND e.merged_into IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM teams th WHERE th.id = e.home_team_id AND th.name LIKE 'TBD%') "
            "AND NOT EXISTS (SELECT 1 FROM teams ta WHERE ta.id = e.away_team_id AND ta.name LIKE 'TBD%') "
            f"WHERE {' AND '.join(clauses)} "
            "GROUP BY c.id ORDER BY c.sport, c.region, c.name",
            params,
        ).fetchall()
    finally:
        conn.close()
    return {"count": len(rows), "competitions": [dict(row) for row in rows]}


@router.get("/events")
def events(
    sport: str = Query("hockey", pattern="^(hockey|tennis|volleyball|esports)$"),
    status: str = Query("upcoming", pattern="^(upcoming|recent|all)$"),
    competition: str | None = Query(None, max_length=120),
    region: str | None = Query(None, pattern="^(US|Europe|Australia|Global)$"),
    country: str | None = Query(None, max_length=12),
    limit: int = Query(50, ge=1, le=200),
):
    now = _iso(datetime.now(timezone.utc))
    clauses = ["e.sport = ?", "e.merged_into IS NULL"]
    params: list = [sport]
    if competition:
        clauses.append("e.competition_id = ?")
        params.append(competition)
    if region:
        clauses.append("e.region = ?")
        params.append(region)
    if country:
        clauses.append("e.country = ?")
        params.append(country)
    if status == "upcoming":
        clauses.append("e.is_final = 0 AND e.start_time_utc >= ?")
        clauses.append(
            "NOT EXISTS (SELECT 1 FROM teams th WHERE th.id = e.home_team_id AND th.name LIKE 'TBD%')"
        )
        clauses.append(
            "NOT EXISTS (SELECT 1 FROM teams ta WHERE ta.id = e.away_team_id AND ta.name LIKE 'TBD%')"
        )
        params.append(now)
        order = "e.start_time_utc ASC"
    elif status == "recent":
        clauses.append("is_final = 1")
        order = "start_time_utc DESC"
    else:
        order = "start_time_utc DESC"
    params.append(limit)
    conn = _conn()
    try:
        rows = conn.execute(
            f"SELECT e.*, th.name AS home_name, ta.name AS away_name FROM events e "
            f"LEFT JOIN teams th ON th.id = e.home_team_id LEFT JOIN teams ta ON ta.id = e.away_team_id "
            f"WHERE {' AND '.join(clauses)} ORDER BY {order} LIMIT ?",
            params,
        ).fetchall()
    finally:
        conn.close()
    return {"sport": sport, "status": status, "count": len(rows), "events": [dict(r) for r in rows]}


@router.get("/predictions")
def predictions(
    sport: str = Query("hockey", pattern="^(hockey|tennis|volleyball|esports)$"),
    market: str | None = Query(None, pattern="^(moneyline|totals)$"),
    status: str = Query("open", pattern="^(open|all|settled)$"),
    competition: str | None = Query(None, max_length=120),
    region: str | None = Query(None, pattern="^(US|Europe|Australia|Global)$"),
    country: str | None = Query(None, max_length=12),
    limit: int = Query(60, ge=1, le=200),
):
    now = _iso(datetime.now(timezone.utc))
    clauses = ["p.sport = ?", "e.merged_into IS NULL"]
    params: list = [sport]
    if competition:
        clauses.append("e.competition_id = ?")
        params.append(competition)
    if region:
        clauses.append("e.region = ?")
        params.append(region)
    if country:
        clauses.append("e.country = ?")
        params.append(country)
    if market:
        clauses.append("p.market = ?")
        params.append(market)
    if status == "open":
        clauses.append("p.status = 'published' AND e.start_time_utc >= ?")
        params.append(now)
    elif status == "settled":
        clauses.append("p.status = 'settled'")
    params.append(limit)
    conn = _conn()
    try:
        rows = conn.execute(
            f"""
            SELECT p.*, e.start_time_utc, e.league, e.title, e.competition_id, e.region, e.country, e.home_team_id, e.away_team_id,
                   th.name AS home_name, ta.name AS away_name,
                   th.abbreviation AS home_abbrev, ta.abbreviation AS away_abbrev,
                   d.lean_score, d.lean_confidence, d.lean_coverage,
                   s.correct, s.outcome
            FROM predictions p
            JOIN events e ON e.id = p.event_id
            LEFT JOIN teams th ON th.id = e.home_team_id
            LEFT JOIN teams ta ON ta.id = e.away_team_id
            LEFT JOIN prediction_diagnostics d ON d.prediction_id = p.id
            LEFT JOIN settlements s ON s.prediction_id = p.id
            WHERE {' AND '.join(clauses)}
            ORDER BY e.start_time_utc ASC LIMIT ?
            """,
            params,
        ).fetchall()
    finally:
        conn.close()
    items = []
    for row in rows:
        item = dict(row)
        item["probability"] = round(item["probability"], 4)
        item["confidence"] = round(item["confidence"], 4)
        item["warning"] = common.UNCALIBRATED.get(item.get("competition_id") or "")
        items.append(item)
    return {"sport": sport, "count": len(items), "predictions": items}


@router.get("/predictions/{prediction_id}")
def prediction_detail(prediction_id: str):
    conn = _conn()
    try:
        row = conn.execute(
            "SELECT p.*, e.start_time_utc, e.title, th.name AS home_name, ta.name AS away_name, "
            "d.lean_score, d.lean_confidence, d.lean_coverage FROM predictions p "
            "JOIN events e ON e.id = p.event_id LEFT JOIN teams th ON th.id = e.home_team_id "
            "LEFT JOIN teams ta ON ta.id = e.away_team_id "
            "LEFT JOIN prediction_diagnostics d ON d.prediction_id = p.id WHERE p.id = ?",
            (prediction_id,),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="prediction not found")
    return dict(row)


@router.get("/events/{event_id}/insights")
def event_insights(event_id: str):
    conn = _conn()
    try:
        data = insights.event_insights(conn, event_id)
    finally:
        conn.close()
    if not data:
        raise HTTPException(status_code=404, detail="event not found")
    return data


@router.post("/events/{event_id}/research")
def event_research(event_id: str):
    conn = _conn()
    try:
        result = search_adapter.fetch_event(conn, event_id)
    finally:
        conn.close()
    if not result:
        raise HTTPException(status_code=404, detail="event not found")
    return result


def _selection(conn, event_id: str) -> str | None:
    row = conn.execute(
        "SELECT selection FROM predictions WHERE event_id = ? AND market = 'moneyline' AND status = 'published' "
        "ORDER BY created_at DESC LIMIT 1",
        (event_id,),
    ).fetchone()
    return row["selection"] if row else None


@router.get("/events/{event_id}/factors")
def event_factors(event_id: str):
    conn = _conn()
    try:
        data = factors.build(conn, event_id, _selection(conn, event_id))
    finally:
        conn.close()
    if not data:
        raise HTTPException(status_code=404, detail="event not found")
    return data


@router.get("/events/{event_id}/reasoning")
def event_reasoning(event_id: str):
    conn = _conn()
    try:
        data = reasoning.build(conn, event_id, _selection(conn, event_id))
    finally:
        conn.close()
    if not data:
        raise HTTPException(status_code=404, detail="event not found")
    return data


@router.get("/predictions/{prediction_id}/brief")
def prediction_brief(prediction_id: str):
    conn = _conn()
    try:
        data = brief.prediction_brief(conn, prediction_id)
    finally:
        conn.close()
    if not data:
        raise HTTPException(status_code=404, detail="prediction not found")
    return data


@router.get("/models")
def models():
    conn = _conn()
    try:
        rows = conn.execute(
            "SELECT * FROM ("
            "  SELECT *, ROW_NUMBER() OVER (PARTITION BY sport, market ORDER BY trained_at DESC) AS rn"
            "  FROM model_versions WHERE status IN ('active', 'shadow', 'challenger')"
            ") WHERE rn = 1 ORDER BY sport, market"
        ).fetchall()
    finally:
        conn.close()
    out = []
    for row in rows:
        item = dict(row)
        item["metrics"] = json.loads(item.pop("metrics_json"))
        out.append(item)
    return {"count": len(out), "models": out}


@router.get("/calibration")
def calibration(
    sport: str | None = Query(None, pattern="^(hockey|tennis|volleyball|esports)$"),
    market: str = Query("moneyline", pattern="^(moneyline|totals)$"),
    title: str | None = Query(None, max_length=40),
):
    conn = _conn()
    try:
        return analytics.calibration(conn, sport, market, title)
    finally:
        conn.close()


@router.get("/track-record")
def track_record(
    sport: str | None = Query(None),
    title: str | None = Query(None, max_length=40),
):
    conn = _conn()
    try:
        return analytics.track_record(conn, sport, title)
    finally:
        conn.close()


@router.get("/settled")
def settled(
    sport: str | None = Query(None, pattern="^(hockey|tennis|volleyball|esports)$"),
    competition: str | None = Query(None, max_length=120),
    region: str | None = Query(None, pattern="^(US|Europe|Australia|Global)$"),
    country: str | None = Query(None, max_length=12),
    start: str | None = Query(None, max_length=40),
    end: str | None = Query(None, max_length=40),
    result: str | None = Query(None, pattern="^(matched|missed)$"),
    title: str | None = Query(None, max_length=40),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    start_bound = _ts_bound(start)
    end_bound = _ts_bound(end)
    conn = _conn()
    try:
        events = analytics.settled_events(
            conn,
            limit,
            sport,
            competition=competition,
            region=region,
            country=country,
            start=start_bound,
            end=end_bound,
            result=result,
            offset=offset,
            title=title,
        )
        summary = analytics.settled_summary(
            conn,
            sport,
            competition=competition,
            region=region,
            country=country,
            start=start_bound,
            end=end_bound,
            title=title,
            result=result,
        )
        total = summary["n"]
        return {
            "events": events,
            "summary": summary,
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(events) < total,
        }
    finally:
        conn.close()


@router.get("/backtest")
def backtest(
    sport: str = Query("hockey", pattern="^(hockey|tennis|volleyball|esports)$"),
    market: str = Query("moneyline", pattern="^(moneyline|totals)$"),
    title: str | None = Query(None, max_length=40),
):
    conn = _conn()
    try:
        return analytics.backtest(conn, sport, market, title)
    finally:
        conn.close()


@router.get("/data-quality")
def data_quality():
    conn = _conn()
    try:
        return analytics.data_quality(conn)
    finally:
        conn.close()


@router.get("/ops")
def ops():
    conn = _conn()
    try:
        subq_counts = {
            r["decision"]: r["n"]
            for r in conn.execute(
                "SELECT s.decision, COUNT(*) AS n FROM subq_decisions s "
                "JOIN predictions p ON p.id = s.prediction_id "
                "WHERE s.model_version IS p.model_version GROUP BY s.decision"
            ).fetchall()
        }
        subq_counts["pending"] = conn.execute(
            "SELECT COUNT(*) AS n FROM predictions p WHERE p.status = 'published' "
            "AND NOT EXISTS (SELECT 1 FROM subq_decisions s WHERE s.prediction_id = p.id AND s.model_version IS p.model_version)"
        ).fetchone()["n"]
        subq_recent = [
            dict(r)
            for r in conn.execute(
                "SELECT s.decision, s.risk, s.reason, s.latency_ms, s.fallback, s.created_at FROM subq_decisions s "
                "JOIN predictions p ON p.id = s.prediction_id WHERE s.model_version IS p.model_version "
                "ORDER BY s.id DESC LIMIT 5"
            ).fetchall()
        ]
        return {
            "facts": game.facts(conn),
            "clocks": game.open_clocks(conn),
            "queue": queue.stats(conn),
            "vetting": game.vetting_queue(conn),
            "runs": journal.recent_runs(conn, 8),
            "reputation": game.model_reputation(conn),
            "subq": {"counts": subq_counts, "recent": subq_recent},
        }
    finally:
        conn.close()


@router.get("/coverage")
def coverage():
    conn = _conn()
    try:
        data = analytics.coverage(conn)
        data["generated_at"] = db.utcnow()
        return data
    finally:
        conn.close()


@router.get("/evidence")
def evidence(event_id: str | None = None, limit: int = Query(20, ge=1, le=100)):
    conn = _conn()
    try:
        where = "WHERE COALESCE(flags, '') NOT LIKE '%internal%'"
        if event_id:
            where += " AND event_id = ?"
        params = (event_id, limit) if event_id else (limit,)
        rows = conn.execute(
            f"""
            SELECT url, source, title, snippet, published_at, MAX(retrieved_at) AS retrieved_at,
                   MAX(reliability) AS reliability, COUNT(DISTINCT event_id) AS linked_events
            FROM evidence {where}
            GROUP BY url
            ORDER BY retrieved_at DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
    finally:
        conn.close()
    return {
        "count": len(rows),
        "evidence": [
            {**dict(r), "snippet": redact.snippet(r["snippet"])}
            for r in rows
        ],
    }


@router.get("/status")
def status():
    conn = _conn()
    try:
        row = conn.execute(
            "SELECT MAX(updated_at) AS last_ingest FROM events WHERE is_final = 1"
        ).fetchone()
        now = db.utcnow()
        published = conn.execute(
            "SELECT COUNT(*) AS n FROM predictions p JOIN events e ON e.id = p.event_id "
            "WHERE p.status = 'published' AND e.start_time_utc >= ? AND e.merged_into IS NULL",
            (now,),
        ).fetchone()["n"]
        settled = conn.execute("SELECT COUNT(*) AS n FROM settlements").fetchone()["n"]
        upcoming = conn.execute(
            "SELECT COUNT(*) AS n FROM events e "
            "JOIN teams th ON th.id = e.home_team_id JOIN teams ta ON ta.id = e.away_team_id "
            "WHERE e.is_final = 0 AND e.start_time_utc >= ? AND e.merged_into IS NULL "
            "AND th.name NOT LIKE 'TBD%' AND ta.name NOT LIKE 'TBD%'",
            (now,),
        ).fetchone()["n"]
        return {
            "last_ingest": row["last_ingest"],
            "published_predictions": published,
            "settled_predictions": settled,
            "upcoming_events": upcoming,
            "server_time": db.utcnow(),
        }
    finally:
        conn.close()
