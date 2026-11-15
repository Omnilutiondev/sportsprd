from __future__ import annotations

import math

from .. import db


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


def _settled(conn, sport: str | None, market: str | None) -> list[dict]:
    query = (
        "SELECT p.probability, s.correct, p.market, p.sport, p.confidence, p.selection "
        "FROM predictions p JOIN settlements s ON s.prediction_id = p.id WHERE 1=1"
    )
    params: list = []
    if sport:
        query += " AND p.sport = ?"
        params.append(sport)
    if market:
        query += " AND p.market = ?"
        params.append(market)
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


def calibration(conn, sport: str, market: str) -> dict:
    rows = _settled(conn, sport, market)
    return {"sport": sport, "market": market, "n": len(rows), "bins": _bins(rows)}


def track_record(conn, sport: str | None = None) -> dict:
    rows = _settled(conn, sport, None)
    by_market: dict[str, dict] = {}
    for market in sorted({r["market"] for r in rows}):
        by_market[market] = _summary([r for r in rows if r["market"] == market])
    buckets = []
    for lo, hi, label in ((0.5, 0.55, "50-55%"), (0.55, 0.6, "55-60%"), (0.6, 1.01, "60%+")):
        subset = [r for r in rows if lo <= r["confidence"] < hi]
        buckets.append({"bucket": label, **_summary(subset)})
    return {"overall": _summary(rows), "by_market": by_market, "by_confidence": buckets}


def coverage(conn) -> dict:
    sports = [
        dict(r)
        for r in conn.execute(
            "SELECT sport, COUNT(*) AS events, SUM(is_final) AS finals, MIN(start_time_utc) AS first_event, "
            "MAX(start_time_utc) AS last_event FROM events GROUP BY sport ORDER BY sport"
        ).fetchall()
    ]
    upcoming = [
        dict(r)
        for r in conn.execute(
            "SELECT sport, COUNT(*) AS n FROM events WHERE is_final = 0 AND start_time_utc >= ? GROUP BY sport",
            (db.utcnow(),),
        ).fetchall()
    ]
    return {"sports": sports, "upcoming": upcoming}
