from __future__ import annotations

import math
from datetime import datetime, timezone

import numpy as np

from .. import db
from ..config import settings
from . import calibration, sport_profile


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


def window_metrics(conn, sport: str, market: str, limit: int = 100, title: str | None = None) -> dict:
    rows = conn.execute(
        "SELECT p.probability, s.outcome, s.correct, s.brier_component, s.log_loss_component "
        "FROM predictions p JOIN settlements s ON s.prediction_id = p.id "
        "LEFT JOIN events e ON e.id = p.event_id "
        "WHERE p.sport = ? AND p.market = ? AND (? IS NULL OR e.title = ?) "
        "ORDER BY s.settled_at DESC LIMIT ?",
        (sport, market, title, title, limit),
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
            "log_loss_lower": None,
            "log_loss_upper": None,
            "bootstrap_samples": 0,
        }
    probabilities = [float(row["probability"]) for row in rows]
    outcomes = [1 if row["correct"] else 0 for row in rows]
    losses = [float(row["log_loss_component"]) for row in rows]
    log_loss = sum(losses) / len(rows)
    brier = sum(float(row["brier_component"]) for row in rows) / len(rows)
    interval = calibration.bootstrap_mean_ci(
        losses,
        samples=settings.retrain_bootstrap_samples,
        alpha=settings.retrain_significance_alpha,
    )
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
        "log_loss_lower": interval["lower"],
        "log_loss_upper": interval["upper"],
        "bootstrap_samples": interval["samples"],
    }


def _baseline_log_loss(conn, sport: str, market: str, title: str | None = None) -> float | None:
    if title:
        return None
    row = conn.execute(
        "SELECT AVG(log_loss) AS value FROM backtest_predictions WHERE sport = ? AND market = ?",
        (sport, market),
    ).fetchone()
    return float(row["value"]) if row and row["value"] is not None else None


def _last_training_at(conn, sport: str, market: str, title: str | None = None) -> str | None:
    version = conn.execute(
        "SELECT MAX(trained_at) AS ts FROM model_versions "
        "WHERE sport = ? AND market = ? AND COALESCE(title, '') = COALESCE(?, '')",
        (sport, market, title),
    ).fetchone()
    run = conn.execute(
        "SELECT MAX(started_at) AS ts FROM retraining_runs "
        "WHERE sport = ? AND market = ? AND COALESCE(title, '') = COALESCE(?, '')",
        (sport, market, title),
    ).fetchone()
    values = [value for value in (version["ts"] if version else None, run["ts"] if run else None) if value]
    return max(values) if values else None


def _new_settled_since(conn, sport: str, market: str, title: str | None = None) -> int:
    last = _last_training_at(conn, sport, market, title)
    if last:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM predictions p JOIN settlements s ON s.prediction_id = p.id "
            "LEFT JOIN events e ON e.id = p.event_id "
            "WHERE p.sport = ? AND p.market = ? AND (? IS NULL OR e.title = ?) AND s.settled_at > ?",
            (sport, market, title, title, last),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM predictions p JOIN settlements s ON s.prediction_id = p.id "
            "LEFT JOIN events e ON e.id = p.event_id "
            "WHERE p.sport = ? AND p.market = ? AND (? IS NULL OR e.title = ?)",
            (sport, market, title, title),
        ).fetchone()
    return int(row["n"] or 0)


def _cooldown_active(conn, sport: str, market: str, title: str | None = None) -> bool:
    last = _last_training_at(conn, sport, market, title)
    if not last:
        return False
    moment = datetime.fromisoformat(last.replace("Z", "+00:00"))
    elapsed = (datetime.now(timezone.utc) - moment).total_seconds() / 3600
    return elapsed < settings.retrain_cooldown_hours


def evaluate(conn) -> dict:
    active = conn.execute(
        "SELECT version, sport, market, title FROM model_versions WHERE status = 'active' "
        "ORDER BY sport, market, title"
    ).fetchall()
    windows = []
    triggers = []
    for model in active:
        sport, market, title = model["sport"], model["market"], model["title"]
        metrics = window_metrics(conn, sport, market, title=title)
        metrics["new_settled"] = _new_settled_since(conn, sport, market, title)
        metrics["significant"] = 0
        min_new = sport_profile.min_new_settled(sport)
        status = "insufficient_sample"
        if metrics["n"] >= settings.retrain_min_settled:
            status = "no_new_data" if metrics["new_settled"] < min_new else "ok"
        windows.append(
            {
                "sport": sport,
                "market": market,
                "title": title,
                "model_version": model["version"],
                **metrics,
                "status": status,
            }
        )
        if metrics["n"] < settings.retrain_min_settled or metrics["new_settled"] < min_new:
            continue
        hard = []
        soft = []
        slope = metrics["calibration_slope"]
        if slope is not None and not 0.8 <= slope <= 1.2:
            hard.append("calibration_slope")
        baseline = _baseline_log_loss(conn, sport, market, title)
        if (
            baseline is not None
            and metrics["log_loss_lower"] is not None
            and metrics["log_loss_lower"] > baseline + 0.01
        ):
            soft.append("log_loss")
        if metrics["flag_rate"] is not None and metrics["flag_rate"] > 0.20:
            soft.append("flag_rate")
        metrics["significant"] = int(bool(hard or soft))
        if not hard and len(soft) < 2:
            continue
        if _cooldown_active(conn, sport, market, title):
            status = "cooldown"
        else:
            triggers.append(
                {
                    "sport": sport,
                    "market": market,
                    "title": title,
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
                "(sport, market, title, model_version, window_end, n, log_loss, brier, calibration_slope, "
                "calibration_intercept, ece, flag_rate, new_settled, log_loss_lower, log_loss_upper, "
                "significant, status, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    window["sport"],
                    window["market"],
                    window.get("title"),
                    window["model_version"],
                    now,
                    window["n"],
                    window["log_loss"],
                    window["brier"],
                    window["calibration_slope"],
                    window["calibration_intercept"],
                    window["ece"],
                    window["flag_rate"],
                    window["new_settled"],
                    window["log_loss_lower"],
                    window["log_loss_upper"],
                    window["significant"],
                    window["status"],
                    now,
                ),
            )
    return {"windows": windows, "triggers": triggers}
