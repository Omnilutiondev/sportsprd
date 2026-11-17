from __future__ import annotations

import joblib

from .. import db
from ..config import settings
from . import calibration


def _rows(conn, sport: str, market: str, model_version: str) -> list[dict]:
    return [
        dict(row)
        for row in conn.execute(
            "SELECT p.selection, p.raw_probability, p.probability, s.correct, s.settled_at "
            "FROM predictions p JOIN settlements s ON s.prediction_id = p.id "
            "WHERE p.sport = ? AND p.market = ? AND p.model_version = ? "
            "AND p.raw_probability IS NOT NULL ORDER BY s.settled_at",
            (sport, market, model_version),
        ).fetchall()
    ]


def _home_probability(row: dict) -> float:
    raw = float(row["raw_probability"])
    return raw if row["selection"] == "home" else 1.0 - raw


def _home_win(row: dict) -> int:
    return 1 if (row["selection"] == "home") == bool(row["correct"]) else 0


def refresh(conn) -> dict:
    if settings.live_calibration_mode == "off":
        return {"skipped": "live calibration disabled"}
    active = conn.execute(
        "SELECT version, sport, market FROM model_versions WHERE status = 'active' ORDER BY sport, market"
    ).fetchall()
    stored = []
    skipped = []
    for model in active:
        rows = _rows(conn, model["sport"], model["market"], model["version"])
        if len(rows) < settings.live_calibration_min_rows:
            skipped.append({"sport": model["sport"], "n": len(rows), "reason": "insufficient_rows"})
            continue
        existing = conn.execute(
            "SELECT n FROM live_calibrators WHERE sport = ? AND market = ? AND model_version = ?",
            (model["sport"], model["market"], model["version"]),
        ).fetchone()
        if existing and len(rows) - int(existing["n"] or 0) < settings.live_calibration_min_new:
            skipped.append({"sport": model["sport"], "n": len(rows), "reason": "no_new_rows"})
            continue
        probabilities = [_home_probability(row) for row in rows]
        outcomes = [_home_win(row) for row in rows]
        calibrator = calibration.fit(probabilities, outcomes, "beta")
        path = settings.model_dir / (
            f"live-calibrator-{model['sport']}-{model['market']}-{model['version']}.joblib"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(calibrator, path)
        status = "active" if settings.live_calibration_mode == "apply" else "shadow"
        with db.tx(conn):
            conn.execute(
                "INSERT INTO live_calibrators "
                "(sport, market, model_version, method, artifact_path, n, trained_at, status) "
                "VALUES (?,?,?,?,?,?,?,?) "
                "ON CONFLICT(sport, market, model_version) DO UPDATE SET "
                "method = excluded.method, artifact_path = excluded.artifact_path, "
                "n = excluded.n, trained_at = excluded.trained_at, status = excluded.status",
                (
                    model["sport"],
                    model["market"],
                    model["version"],
                    "beta",
                    str(path),
                    len(rows),
                    db.utcnow(),
                    status,
                ),
            )
        stored.append({"sport": model["sport"], "n": len(rows), "status": status})
    return {"stored": stored, "skipped": skipped}


def load(conn, sport: str, market: str, model_version: str):
    if settings.live_calibration_mode != "apply":
        return None
    row = conn.execute(
        "SELECT artifact_path FROM live_calibrators "
        "WHERE sport = ? AND market = ? AND model_version = ? AND status = 'active'",
        (sport, market, model_version),
    ).fetchone()
    if not row:
        return None
    return joblib.load(row["artifact_path"])
