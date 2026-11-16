from __future__ import annotations

import math
from datetime import datetime, timezone

import numpy as np

from .. import db
from ..config import settings


def _logit(probability: float) -> float:
    p = min(0.999, max(0.001, float(probability)))
    return math.log(p / (1 - p))


def _ece(probabilities: list[float], outcomes: list[int], bins: int = 10) -> float:
    if not probabilities:
        return 0.0
    total = len(probabilities)
    error = 0.0
    for index in range(bins):
        low, high = index / bins, (index + 1) / bins
        members = [
            (p, y)
            for p, y in zip(probabilities, outcomes)
            if (low <= p < high) or (index == bins - 1 and p == high)
        ]
        if not members:
            continue
        avg_p = sum(p for p, _ in members) / len(members)
        avg_y = sum(y for _, y in members) / len(members)
        error += (len(members) / total) * abs(avg_p - avg_y)
    return error


def window_metrics(conn, sport: str, market: str, limit: int = 100) -> dict:
    rows = conn.execute(
        "SELECT p.probability, s.outcome, s.correct, s.brier_component, s.log_loss_component "
        "FROM predictions p JOIN settlements s ON s.prediction_id = p.id "
        "WHERE p.sport = ? AND p.market = ? ORDER BY s.settled_at DESC LIMIT ?",
        (sport, market, limit),
    ).fetchall()
    if not rows:
        return {
            "n": 0,
            "log_loss": None,
            "brier": None,
            "calibration_slope": None,
            "calibration_intercept": None,
            "ece": None,
            "flag_rate": None,
        }
    probabilities = [float(row["probability"]) for row in rows]
    outcomes = [1 if row["correct"] else 0 for row in rows]
    log_loss = sum(float(row["log_loss_component"]) for row in rows) / len(rows)
    brier = sum(float(row["brier_component"]) for row in rows) / len(rows)
    logits = np.array([_logit(p) for p in probabilities])
    target = np.array(outcomes, dtype=float)
    if len(rows) >= 2 and float(np.var(logits)) > 0:
        slope, intercept = np.polyfit(logits, target, 1)
    else:
        slope, intercept = None, None
    flags = conn.execute(
        "SELECT COUNT(*) AS n, SUM(CASE WHEN d.flag != 'normal' THEN 1 ELSE 0 END) AS flagged "
        "FROM predictions p JOIN prediction_diagnostics d ON d.prediction_id = p.id "
        "WHERE p.sport = ? AND p.market = ? AND p.status = 'settled'",
        (sport, market),
    ).fetchone()
    flag_rate = (
        float(flags["flagged"] or 0) / float(flags["n"]) if flags and flags["n"] else None
    )
    return {
        "n": len(rows),
        "log_loss": round(log_loss, 4),
        "brier": round(brier, 4),
        "calibration_slope": round(float(slope), 4) if slope is not None else None,
        "calibration_intercept": round(float(intercept), 4) if intercept is not None else None,
        "ece": round(_ece(probabilities, outcomes), 4),
        "flag_rate": round(flag_rate, 4) if flag_rate is not None else None,
    }


def _baseline_log_loss(conn, sport: str, market: str) -> float | None:
    row = conn.execute(
        "SELECT AVG(log_loss) AS value FROM backtest_predictions WHERE sport = ? AND market = ?",
        (sport, market),
    ).fetchone()
    return float(row["value"]) if row and row["value"] is not None else None


def _cooldown_active(conn, sport: str, market: str) -> bool:
    row = conn.execute(
        "SELECT started_at FROM retraining_runs WHERE sport = ? AND market = ? ORDER BY started_at DESC LIMIT 1",
        (sport, market),
    ).fetchone()
    if not row:
        return False
    last = datetime.fromisoformat(row["started_at"].replace("Z", "+00:00"))
    elapsed = (datetime.now(timezone.utc) - last).total_seconds() / 3600
    return elapsed < settings.retrain_cooldown_hours


def evaluate(conn) -> dict:
    active = conn.execute(
        "SELECT version, sport, market FROM model_versions WHERE status = 'active' ORDER BY sport, market"
    ).fetchall()
    windows = []
    triggers = []
    for model in active:
        sport, market = model["sport"], model["market"]
        metrics = window_metrics(conn, sport, market)
        status = "insufficient_sample"
        if metrics["n"] >= settings.retrain_min_settled:
            status = "ok"
        windows.append({"sport": sport, "market": market, "model_version": model["version"], **metrics, "status": status})
        if metrics["n"] < settings.retrain_min_settled:
            continue
        hard = []
        soft = []
        slope = metrics["calibration_slope"]
        if slope is not None and not 0.8 <= slope <= 1.2:
            hard.append("calibration_slope")
        if metrics["ece"] is not None and metrics["ece"] > 0.10:
            hard.append("ece")
        baseline = _baseline_log_loss(conn, sport, market)
        if baseline is not None and metrics["log_loss"] is not None and metrics["log_loss"] > baseline + 0.01:
            soft.append("log_loss")
        if metrics["flag_rate"] is not None and metrics["flag_rate"] > 0.20:
            soft.append("flag_rate")
        if not hard and len(soft) < 2:
            continue
        if _cooldown_active(conn, sport, market):
            status = "cooldown"
        else:
            triggers.append(
                {
                    "sport": sport,
                    "market": market,
                    "model_version": model["version"],
                    "hard": hard,
                    "soft": soft,
                    "metrics": metrics,
                }
            )
    with db.tx(conn):
        now = db.utcnow()
        for window in windows:
            conn.execute(
                "INSERT INTO model_monitor_windows "
                "(sport, market, model_version, window_end, n, log_loss, brier, calibration_slope, "
                "calibration_intercept, ece, flag_rate, status, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    window["sport"],
                    window["market"],
                    window["model_version"],
                    now,
                    window["n"],
                    window["log_loss"],
                    window["brier"],
                    window["calibration_slope"],
                    window["calibration_intercept"],
                    window["ece"],
                    window["flag_rate"],
                    window["status"],
                    now,
                ),
            )
    return {"windows": windows, "triggers": triggers}
