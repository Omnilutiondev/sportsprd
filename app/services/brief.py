from __future__ import annotations

import json

from . import analytics, redact


def prediction_brief(conn, prediction_id: str) -> dict | None:
    """Assemble the evidence bundle behind one published estimate."""
    row = conn.execute(
        """
        SELECT p.*, e.start_time_utc, e.league, e.venue,
               th.name AS home_name, ta.name AS away_name
        FROM predictions p
        JOIN events e ON e.id = p.event_id
        LEFT JOIN teams th ON th.id = e.home_team_id
        LEFT JOIN teams ta ON ta.id = e.away_team_id
        WHERE p.id = ?
        """,
        (prediction_id,),
    ).fetchone()
    if not row:
        return None

    model = conn.execute(
        "SELECT version, market, sha256, trained_at, train_start, train_end, metrics_json, status FROM model_versions WHERE version = ?",
        (row["model_version"],),
    ).fetchone()

    snapshot = None
    if row["feature_snapshot_id"]:
        snap = conn.execute(
            "SELECT features_json, created_at FROM feature_snapshots WHERE id = ?",
            (row["feature_snapshot_id"],),
        ).fetchone()
        if snap:
            snapshot = {"features": json.loads(snap["features_json"]), "created_at": snap["created_at"]}

    evidence = [
        {**dict(r), "snippet": redact.snippet(r["snippet"])}
        for r in conn.execute(
            "SELECT source, url, title, snippet, published_at, retrieved_at, reliability "
            "FROM evidence WHERE event_id = ? AND COALESCE(flags, '') NOT LIKE '%internal%' "
            "ORDER BY retrieved_at DESC LIMIT 5",
            (row["event_id"],),
        ).fetchall()
    ]

    calibration = analytics.calibration(conn, row["sport"], row["market"])
    record = analytics.backtest(conn, row["sport"], row["market"])

    selected_team = row["home_name"] if row["selection"] == "home" else row["away_name"]
    probability = row["probability"]
    summary = (
        f"The {row['market']} model gives {selected_team} a {probability * 100:.1f}% probability "
        f"(confidence {row['confidence'] * 100:.1f} points from even). "
        f"Model {row['model_version']} was trained through {model['train_end'] if model else 'unknown'}. "
        f"Data freshness at publication: {row['data_freshness_seconds'] or 0} seconds."
    )

    return {
        "prediction": {
            "id": row["id"],
            "event_id": row["event_id"],
            "sport": row["sport"],
            "market": row["market"],
            "selection": row["selection"],
            "selection_team": selected_team,
            "probability": probability,
            "raw_probability": row["raw_probability"],
            "confidence": row["confidence"],
            "status": row["status"],
            "created_at": row["created_at"],
            "published_at": row["published_at"],
            "data_freshness_seconds": row["data_freshness_seconds"],
        },
        "event": {
            "start_time_utc": row["start_time_utc"],
            "league": row["league"],
            "venue": row["venue"],
            "home": row["home_name"],
            "away": row["away_name"],
        },
        "model": dict(model) if model else None,
        "features": snapshot,
        "evidence": evidence,
        "calibration": {"n": calibration["n"], "bins": calibration["bins"]},
        "backtest": {k: record[k] for k in ("n", "accuracy", "log_loss", "ece") if k in record},
        "summary": summary,
    }
