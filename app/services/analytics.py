from __future__ import annotations

import math

from .. import db
from . import insights


def _bins(rows: list[dict], bins: int = 10) -> list[dict]:
    edges = [i / bins for i in range(bins + 1)]
    out = []
    for i in range(bins):
        lo, hi = edges[i], edges[i + 1]
        bucket = [
            r
            for r in rows
            if (lo <= r["probability"] < hi) or (i == bins - 1 and r["probability"] == hi)
        ]
        if not bucket:
            out.append({"bin": i, "lower": lo, "upper": hi, "n": 0, "mean_pred": None, "observed": None})
            continue
        out.append(
            {
                "bin": i,
                "lower": lo,
                "upper": hi,
                "n": len(bucket),
                "mean_pred": round(sum(r["probability"] for r in bucket) / len(bucket), 4),
                "observed": round(sum(r["correct"] for r in bucket) / len(bucket), 4),
            }
        )
    return out


def _settled(conn, sport: str | None, market: str | None, title: str | None = None) -> list[dict]:
    query = (
        "SELECT p.probability, s.correct, p.market, p.sport, p.confidence, p.selection "
        "FROM predictions p JOIN settlements s ON s.prediction_id = p.id "
        "JOIN events e ON e.id = p.event_id WHERE 1=1"
    )
    params: list = []
    if sport:
        query += " AND p.sport = ?"
        params.append(sport)
    if market:
        query += " AND p.market = ?"
        params.append(market)
    if title:
        query += " AND e.title = ?"
        params.append(title)
    return [dict(r) for r in conn.execute(query, params).fetchall()]


def _summary(rows: list[dict]) -> dict:
    n = len(rows)
    if not n:
        return {"n": 0}
    probs = [r["probability"] for r in rows]
    correct = [r["correct"] for r in rows]
    brier = sum((p - c) ** 2 for p, c in zip(probs, correct)) / n
    log_loss = -sum(
        math.log(p if c else max(1e-12, 1 - p)) for p, c in zip(probs, correct)
    ) / n
    acc = sum(correct) / n
    ece = sum(
        abs(b["observed"] - b["mean_pred"]) * b["n"] / n
        for b in _bins(rows)
        if b["n"] and b["mean_pred"] is not None
    )
    return {
        "n": n,
        "accuracy": round(acc, 4),
        "brier": round(brier, 4),
        "log_loss": round(log_loss, 4),
        "ece": round(ece, 4),
        "avg_confidence": round(sum(r["confidence"] for r in rows) / n, 4),
    }


def calibration(conn, sport: str | None, market: str, title: str | None = None) -> dict:
    rows = _settled(conn, sport, market, title)
    return {
        "sport": sport or "all",
        "market": market,
        "title": title,
        "n": len(rows),
        "bins": _bins(rows),
    }


def _settled_where(
    sport: str | None = None,
    competition: str | None = None,
    region: str | None = None,
    country: str | None = None,
    start: str | None = None,
    end: str | None = None,
    result: str | None = None,
    title: str | None = None,
) -> tuple[str, list]:
    clauses = ["1=1"]
    params: list = []
    if sport:
        clauses.append("p.sport = ?")
        params.append(sport)
    if title:
        clauses.append("e.title = ?")
        params.append(title)
    if competition:
        clauses.append("e.competition_id = ?")
        params.append(competition)
    if region:
        clauses.append("e.region = ?")
        params.append(region)
    if country:
        clauses.append("e.country = ?")
        params.append(country)
    if start:
        clauses.append("e.start_time_utc >= ?")
        params.append(start)
    if end:
        clauses.append("e.start_time_utc < ?")
        params.append(end)
    if result == "matched":
        clauses.append("s.correct = 1")
    elif result == "missed":
        clauses.append("s.correct = 0")
    return " AND ".join(clauses), params


def settled_summary(
    conn,
    sport: str | None = None,
    competition: str | None = None,
    region: str | None = None,
    country: str | None = None,
    start: str | None = None,
    end: str | None = None,
    result: str | None = None,
    title: str | None = None,
) -> dict:
    where, params = _settled_where(
        sport, competition, region, country, start, end, result, title
    )
    row = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(s.correct), 0) AS matched, "
        "COALESCE(SUM(1 - s.correct), 0) AS missed, "
        "AVG(CASE WHEN s.correct = 1 THEN "
        "CASE WHEN s.outcome = p.selection THEN p.probability ELSE 1 - p.probability END END) "
        "AS matched_avg_likelihood, "
        "AVG(CASE WHEN s.correct = 0 THEN "
        "CASE WHEN s.outcome = p.selection THEN p.probability ELSE 1 - p.probability END END) "
        "AS missed_avg_likelihood "
        "FROM predictions p JOIN settlements s ON s.prediction_id = p.id "
        "JOIN events e ON e.id = p.event_id "
        f"WHERE {where}",
        params,
    ).fetchone()
    return {
        "n": int(row["n"] or 0),
        "matched": int(row["matched"] or 0),
        "missed": int(row["missed"] or 0),
        "matched_avg_likelihood": None
        if row["matched_avg_likelihood"] is None
        else round(float(row["matched_avg_likelihood"]), 4),
        "missed_avg_likelihood": None
        if row["missed_avg_likelihood"] is None
        else round(float(row["missed_avg_likelihood"]), 4),
    }


def settled_events(
    conn,
    limit: int = 25,
    sport: str | None = None,
    competition: str | None = None,
    region: str | None = None,
    country: str | None = None,
    start: str | None = None,
    end: str | None = None,
    result: str | None = None,
    offset: int = 0,
    title: str | None = None,
) -> list[dict]:
    where, params = _settled_where(
        sport, competition, region, country, start, end, result, title
    )
    query = (
        "SELECT p.id, p.event_id, p.sport, p.market, p.selection, p.line, p.probability, p.confidence, p.published_at, "
        "p.lean, d.lean_confidence, d.lean_coverage, "
        "s.outcome, s.correct, s.brier_component, s.log_loss_component, s.settled_at, "
        "e.start_time_utc, e.league, e.competition_id, e.region, e.country, e.home_score, e.away_score, e.score_detail, "
        "th.name AS home_name, ta.name AS away_name "
        "FROM predictions p JOIN settlements s ON s.prediction_id = p.id "
        "JOIN events e ON e.id = p.event_id "
        "LEFT JOIN teams th ON th.id = e.home_team_id LEFT JOIN teams ta ON ta.id = e.away_team_id "
        "LEFT JOIN prediction_diagnostics d ON d.prediction_id = p.id "
        f"WHERE {where} ORDER BY e.start_time_utc DESC, s.settled_at DESC, p.id LIMIT ? OFFSET ?"
    )
    params.extend([limit, offset])
    out = []
    for row in conn.execute(query, params).fetchall():
        item = dict(row)
        probability = float(item["probability"])
        if item["market"] == "moneyline":
            sides = [("home", item["home_name"]), ("away", item["away_name"])]
        else:
            suffix = f" {item['line']:g}" if item["line"] is not None else ""
            sides = [("over", f"Over{suffix}"), ("under", f"Under{suffix}")]
        likelihoods = [
            {
                "selection": side,
                "label": label,
                "probability": probability if side == item["selection"] else 1 - probability,
                "selected": side == item["selection"],
                "actual": side == item["outcome"],
            }
            for side, label in sides
        ]
        item["selection_label"] = next(l["label"] for l in likelihoods if l["selected"])
        item["actual_label"] = next((l["label"] for l in likelihoods if l["actual"]), item["outcome"])
        item["likelihoods"] = likelihoods
        item["actual_probability"] = next(
            (l["probability"] for l in likelihoods if l["actual"]), None
        )
        item["score"] = f"{item['home_score']}-{item['away_score']}"
        item["derived"] = insights.derived_insights(conn, item["event_id"])
        out.append(item)
    return out


def track_record(conn, sport: str | None = None, title: str | None = None) -> dict:
    rows = _settled(conn, sport, None, title)
    by_market: dict[str, dict] = {}
    for market in sorted({r["market"] for r in rows}):
        by_market[market] = _summary([r for r in rows if r["market"] == market])
    buckets = []
    for lo, hi, label in (
        (0.0, 0.5, "0-50%"),
        (0.5, 0.55, "50-55%"),
        (0.55, 0.6, "55-60%"),
        (0.6, 1.01, "60%+"),
    ):
        subset = [r for r in rows if lo <= r["confidence"] < hi]
        buckets.append({"bucket": label, **_summary(subset)})
    return {
        "title": title,
        "overall": _summary(rows),
        "by_market": by_market,
        "by_confidence": buckets,
    }


def backtest(conn, sport: str, market: str = "moneyline", title: str | None = None) -> dict:
    if sport == "esports" and title is None:
        title = "Dota 2"
    rows = [
        dict(r)
        for r in conn.execute(
            "SELECT probability, correct FROM backtest_predictions "
            "WHERE sport = ? AND market = ? AND COALESCE(title, '') = COALESCE(?, '')",
            (sport, market, title),
        ).fetchall()
    ]
    if not rows:
        return {"sport": sport, "market": market, "title": title, "n": 0, "bins": []}
    n = len(rows)
    bins = _bins(rows)
    summary = {
        "n": n,
        "accuracy": round(sum(r["correct"] for r in rows) / n, 4),
        "brier": round(sum((r["probability"] - r["correct"]) ** 2 for r in rows) / n, 4),
        "log_loss": round(
            -sum(
                math.log(r["probability"] if r["correct"] else max(1e-12, 1 - r["probability"]))
                for r in rows
            )
            / n,
            4,
        ),
        "ece": round(
            sum(abs(b["observed"] - b["mean_pred"]) * b["n"] / n for b in bins if b["n"] and b["mean_pred"] is not None),
            4,
        ),
    }
    return {"sport": sport, "market": market, "title": title, **summary, "bins": bins}


def _score_detail(conn, sport: str, cutoff: str) -> tuple[str, str]:
    finals = conn.execute(
        "SELECT COUNT(*) AS n FROM events WHERE sport = ? AND is_final = 1 AND start_time_utc >= ?",
        (sport, cutoff),
    ).fetchone()["n"]
    if sport == "hockey":
        detailed = conn.execute(
            "SELECT COUNT(*) AS n FROM events e WHERE e.sport = 'hockey' AND e.is_final = 1 "
            "AND e.start_time_utc >= ? AND (e.score_detail IS NOT NULL OR EXISTS ("
            "SELECT 1 FROM hockey_game_stats h WHERE h.event_id = e.id AND h.period_scores IS NOT NULL))",
            (cutoff,),
        ).fetchone()["n"]
    else:
        detailed = conn.execute(
            "SELECT COUNT(*) AS n FROM events WHERE sport = ? AND is_final = 1 "
            "AND start_time_utc >= ? AND score_detail IS NOT NULL",
            (sport, cutoff),
        ).fetchone()["n"]
    ratio = (detailed / finals) if finals else 1.0
    return (
        "ok" if ratio >= 0.8 else "warn",
        f"{detailed}/{finals} recent completed events with score detail",
    )


def data_quality(conn) -> dict:
    from ..services.model_registry import sha256_file
    from pathlib import Path

    checks: list[dict] = []

    def add(name, status, detail):
        checks.append({"check": name, "status": status, "detail": detail})

    row = conn.execute("SELECT MAX(updated_at) AS ts FROM events").fetchone()
    if row and row["ts"]:
        from datetime import datetime, timezone

        age_h = (datetime.now(timezone.utc) - datetime.fromisoformat(row["ts"].replace("Z", "+00:00"))).total_seconds() / 3600
        add("ingest_freshness", "ok" if age_h < 24 else "warn", f"{age_h:.1f}h since last ingest")
    else:
        add("ingest_freshness", "fail", "no events ingested")

    missing = conn.execute(
        "SELECT COUNT(*) AS n FROM events WHERE is_final = 1 AND (home_score IS NULL OR away_score IS NULL)"
    ).fetchone()["n"]
    add("missing_scores", "ok" if missing == 0 else "fail", f"{missing} completed events without a score")

    unresolved = conn.execute(
        "SELECT COUNT(*) AS n FROM predictions WHERE status = 'unresolved'"
    ).fetchone()["n"]
    add(
        "unresolved_results",
        "ok" if unresolved == 0 else "warn",
        f"{unresolved} predictions expired without a final result",
    )

    from datetime import datetime, timedelta, timezone

    cutoff = (datetime.now(timezone.utc) - timedelta(days=120)).isoformat().replace("+00:00", "Z")
    nhl_finals = conn.execute(
        "SELECT COUNT(*) AS n FROM events WHERE sport = 'hockey' AND league = 'NHL' "
        "AND is_final = 1 AND start_time_utc >= ?",
        (cutoff,),
    ).fetchone()["n"]
    nhl_stats = conn.execute(
        "SELECT COUNT(*) AS n FROM hockey_game_stats s JOIN events e ON e.id = s.event_id "
        "WHERE e.sport = 'hockey' AND e.league = 'NHL' AND e.is_final = 1 "
        "AND e.start_time_utc >= ?",
        (cutoff,),
    ).fetchone()["n"]
    ratio = (nhl_stats / nhl_finals) if nhl_finals else 1.0
    add(
        "hockey_game_stats",
        "ok" if ratio >= 0.8 else "warn",
        f"{nhl_stats}/{nhl_finals} recent NHL finals with period, first-goal and shot detail",
    )
    vb_finals = conn.execute(
        "SELECT COUNT(*) AS n FROM events WHERE sport = 'volleyball' AND is_final = 1 "
        "AND start_time_utc >= ?",
        (cutoff,),
    ).fetchone()["n"]
    vb_points = conn.execute(
        "SELECT COUNT(*) AS n FROM events WHERE sport = 'volleyball' AND is_final = 1 "
        "AND start_time_utc >= ? AND score_detail LIKE '%linescores%'",
        (cutoff,),
    ).fetchone()["n"]
    vb_ratio = (vb_points / vb_finals) if vb_finals else 1.0
    add(
        "volleyball_linescores",
        "ok" if vb_ratio >= 0.8 else "warn",
        f"{vb_points}/{vb_finals} recent volleyball finals with per-set point detail",
    )

    future_final = conn.execute(
        "SELECT COUNT(*) AS n FROM events WHERE is_final = 1 AND start_time_utc > ?", (db.utcnow(),)
    ).fetchone()["n"]
    add("future_marked_final", "ok" if future_final == 0 else "fail", f"{future_final} future events marked final")

    dupes = conn.execute(
        "SELECT COUNT(*) AS n FROM (SELECT event_id, market, COUNT(*) c FROM predictions WHERE status IN ('published','settled') GROUP BY event_id, market HAVING c > 1)"
    ).fetchone()["n"]
    add("duplicate_predictions", "ok" if dupes == 0 else "warn", f"{dupes} event/market pairs with more than one open prediction")

    from . import event_merge

    repeats = event_merge.summary(conn)
    add(
        "merged_events",
        "ok" if repeats["published_pairs"] == 0 else "fail",
        f"{repeats['published_pairs']} repeated fixture pairs still published",
    )
    add(
        "repeat_fixtures",
        "ok" if repeats["repeat_groups"] == 0 else "warn",
        f"{repeats['repeat_groups']} upcoming fixture groups with more than one event",
    )
    models = conn.execute(
        "SELECT * FROM ("
        "  SELECT *, ROW_NUMBER() OVER (PARTITION BY sport, market ORDER BY trained_at DESC) AS rn"
        "  FROM model_versions WHERE status IN ('active','shadow','challenger')"
        ") WHERE rn = 1"
    ).fetchall()
    for model in models:
        path = Path(model["artifact_path"])
        if not path.exists():
            add(f"artifact:{model['version']}", "fail", "artifact missing")
        elif sha256_file(path) != model["sha256"]:
            add(f"artifact:{model['version']}", "fail", "hash mismatch")
        else:
            add(f"artifact:{model['version']}", "ok", "hash verified")

    active_sports = [
        row["sport"]
        for row in conn.execute(
            "SELECT DISTINCT sport FROM model_versions WHERE status = 'active' ORDER BY sport"
        )
    ]
    for sport in active_sports:
        live = _summary(_settled(conn, sport, None))
        if live.get("n", 0) >= 150:
            back = backtest(conn, sport)
            drift = abs(live["ece"] - back.get("ece", 0))
            add(f"calibration_drift:{sport}", "ok" if drift < 0.05 else "warn", f"live ECE {live['ece']} vs backtest {back.get('ece')}")
        else:
            add(f"calibration_drift:{sport}", "ok", f"insufficient live settlements ({live.get('n', 0)})")
        recent_cutoff = (datetime.now(timezone.utc) - timedelta(days=120)).isoformat().replace("+00:00", "Z")
        add(f"score_detail:{sport}", *_score_detail(conn, sport, recent_cutoff))

    from . import runpod

    checks.extend(runpod.checks(conn))
    return {"checked_at": db.utcnow(), "checks": checks}


def coverage(conn) -> dict:
    clean = (
        "e.merged_into IS NULL "
        "AND (th.name IS NULL OR th.name NOT LIKE 'TBD%') "
        "AND (ta.name IS NULL OR ta.name NOT LIKE 'TBD%')"
    )
    sports = [
        dict(r)
        for r in conn.execute(
            "SELECT e.sport, COUNT(*) AS events, SUM(e.is_final) AS finals, "
            "MIN(e.start_time_utc) AS first_event, MAX(e.start_time_utc) AS last_event "
            "FROM events e LEFT JOIN teams th ON th.id = e.home_team_id "
            "LEFT JOIN teams ta ON ta.id = e.away_team_id "
            f"WHERE {clean} GROUP BY e.sport ORDER BY e.sport"
        ).fetchall()
    ]
    upcoming = [
        dict(r)
        for r in conn.execute(
            "SELECT e.sport, COUNT(*) AS n FROM events e "
            "LEFT JOIN teams th ON th.id = e.home_team_id LEFT JOIN teams ta ON ta.id = e.away_team_id "
            f"WHERE {clean} AND e.is_final = 0 AND e.start_time_utc >= ? GROUP BY e.sport",
            (db.utcnow(),),
        ).fetchall()
    ]
    by_competition = [
        dict(r)
        for r in conn.execute(
            "SELECT e.sport, e.competition_id, c.name AS competition_name, e.region, e.country, "
            "COUNT(*) AS events, SUM(e.is_final) AS finals, MIN(e.start_time_utc) AS first_event, "
            "MAX(e.start_time_utc) AS last_event "
            "FROM events e LEFT JOIN competitions c ON c.id = e.competition_id "
            "LEFT JOIN teams th ON th.id = e.home_team_id LEFT JOIN teams ta ON ta.id = e.away_team_id "
            f"WHERE {clean} "
            "GROUP BY e.sport, e.competition_id, e.region, e.country "
            "ORDER BY e.sport, e.region, e.competition_id"
        ).fetchall()
    ]
    by_region = [
        dict(r)
        for r in conn.execute(
            "SELECT e.sport, COALESCE(e.region, 'Global') AS region, COUNT(*) AS events, "
            "SUM(e.is_final) AS finals FROM events e "
            "LEFT JOIN teams th ON th.id = e.home_team_id LEFT JOIN teams ta ON ta.id = e.away_team_id "
            f"WHERE {clean} GROUP BY e.sport, COALESCE(e.region, 'Global') "
            "ORDER BY e.sport, region"
        ).fetchall()
    ]
    return {
        "sports": sports,
        "upcoming": upcoming,
        "by_competition": by_competition,
        "by_region": by_region,
    }
