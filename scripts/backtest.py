from __future__ import annotations

import hashlib
import math
import sys
from pathlib import Path

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "analysis"))

from app import db  # noqa: E402
from app.config import settings  # noqa: E402
from app.services.features import HOCKEY_FEATURES, build_hockey_features  # noqa: E402

HOCKEY_TEST_START = "2026-01-01"
TENNIS_TEST_START = "2025-01-01"


def _row(sport, market, key, version, start, prob, outcome, split, now):
    """Store the selected side's probability, matching live prediction semantics."""
    selected = prob >= 0.5
    correct = 1 if selected == bool(outcome) else 0
    p_selected = prob if selected else 1 - prob
    brier = (p_selected - correct) ** 2
    log_loss = -math.log(p_selected if correct else max(1e-12, 1 - p_selected))
    return (
        hashlib.sha256(f"{sport}:{market}:{key}".encode()).hexdigest()[:24],
        sport,
        market,
        version,
        start,
        round(p_selected, 4),
        int(outcome),
        correct,
        round(brier, 6),
        round(log_loss, 6),
        split,
        now,
    )


def hockey_rows(conn, now: str) -> list[tuple]:
    model_row = conn.execute(
        "SELECT * FROM model_versions WHERE sport = 'hockey' AND market = 'moneyline' AND status = 'active'"
    ).fetchone()
    if not model_row:
        return []
    payload = joblib.load(model_row["artifact_path"])
    events = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM events WHERE sport = 'hockey' ORDER BY start_time_utc"
        ).fetchall()
    ]
    records = [
        r
        for r in build_hockey_features(events)
        if r["is_final"] and r["home_win"] is not None and r["start_time_utc"] >= HOCKEY_TEST_START
    ]
    if not records:
        return []
    x = np.array([[r["features"][f] for f in HOCKEY_FEATURES] for r in records], dtype=float)
    raw = payload["model"].predict_proba(x)[:, 1]
    probs = np.clip(payload["calibrator"].predict(raw), 0.02, 0.98)
    return [
        _row("hockey", "moneyline", r["event_id"], model_row["version"], r["start_time_utc"], float(p), r["home_win"], "2026 holdout", now)
        for r, p in zip(records, probs)
    ]


def tennis_rows(now: str) -> list[tuple]:
    import run_analysis  # noqa: PLC0415

    artifact = settings.model_dir / "tennis_baseline.joblib"
    if not artifact.exists():
        return []
    payload = joblib.load(artifact)
    frame = run_analysis.build_tennis_frame()
    test = frame[frame["date"] >= TENNIS_TEST_START].copy()
    if test.empty:
        return []
    probs = payload["model"].predict_proba(test[payload["features"]])[:, 1]
    return [
        _row(
            "tennis",
            "moneyline",
            f"{row.date.date()}-{row.tour}-{idx}",
            "tennis-moneyline-2026-11-15",
            f"{row.date.date()}T12:00:00Z",
            float(p),
            int(row.a_wins),
            "2025-2026 holdout",
            now,
        )
        for idx, (row, p) in enumerate(zip(test.itertuples(index=False), probs))
    ]


def main() -> int:
    db.init_db()
    conn = db.connect()
    now = db.utcnow()
    try:
        rows = hockey_rows(conn, now) + tennis_rows(now)
        with db.tx(conn):
            conn.execute("DELETE FROM backtest_predictions")
            conn.executemany(
                "INSERT OR REPLACE INTO backtest_predictions (id, sport, market, model_version, start_time_utc, probability, outcome, correct, brier, log_loss, split, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                rows,
            )
        for sport in ("hockey", "tennis"):
            n = sum(1 for r in rows if r[1] == sport)
            print(sport, n)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
