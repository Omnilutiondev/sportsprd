from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.isotonic import IsotonicRegression

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.services import calibration  # noqa: E402
from app.services.features import HOCKEY_FEATURES, build_hockey_features  # noqa: E402

TRAIN_END = "2024-06-30"
VAL_END = "2025-12-31"
LEAGUES = ("nhl", "shl", "liiga", "del")


def _league(event_id: str) -> str:
    for league in LEAGUES:
        if event_id.startswith(f"{league}-"):
            return league
    return "other"


def _xy(rows):
    return (
        np.array([[r["features"][f] for f in HOCKEY_FEATURES] for r in rows], dtype=float),
        np.array([r["home_win"] for r in rows], dtype=int),
    )


def main() -> int:
    conn = db.connect()
    try:
        events = [
            dict(r)
            for r in conn.execute(
                "SELECT id, sport, season, start_time_utc, home_team_id, away_team_id, "
                "home_score, away_score, is_final FROM events WHERE sport = 'hockey' "
                "ORDER BY start_time_utc"
            )
        ]
        active = conn.execute(
            "SELECT artifact_path FROM model_versions WHERE sport='hockey' "
            "AND market='moneyline' AND status='active'"
        ).fetchone()
    finally:
        conn.close()

    records = [r for r in build_hockey_features(events) if r["is_final"]]
    train = [r for r in records if r["start_time_utc"][:10] <= TRAIN_END]
    val = [r for r in records if TRAIN_END < r["start_time_utc"][:10] <= VAL_END]
    test = [r for r in records if r["start_time_utc"][:10] > VAL_END]
    x_train, y_train = _xy(train)
    x_val, y_val = _xy(val)
    x_test, y_test = _xy(test)

    model = HistGradientBoostingClassifier(
        max_iter=400,
        learning_rate=0.05,
        max_leaf_nodes=15,
        min_samples_leaf=40,
        l2_regularization=1.0,
        random_state=42,
    ).fit(x_train, y_train)
    calibrator = IsotonicRegression(out_of_bounds="clip").fit(
        model.predict_proba(x_val)[:, 1], y_val
    )
    challenger = np.clip(calibrator.predict(model.predict_proba(x_test)[:, 1]), 0.02, 0.98)

    payload = joblib.load(active["artifact_path"]) if active else None
    if payload:
        active_raw = payload["model"].predict_proba(x_test)[:, 1]
        champion = np.clip(payload["calibrator"].predict(active_raw), 0.02, 0.98)
    else:
        champion = np.full_like(challenger, float(y_train.mean()))

    report = {
        "splits": {"train": len(train), "val": len(val), "test": len(test)},
        "overall": {
            "challenger": calibration.score(y_test, challenger),
            "champion": calibration.score(y_test, champion),
            "delta": calibration.bootstrap_delta(y_test, challenger, champion),
        },
        "leagues": {},
    }
    leagues = np.array([_league(r["event_id"]) for r in test])
    for league in LEAGUES + ("other",):
        mask = leagues == league
        if mask.sum() < 30:
            continue
        report["leagues"][league] = {
            "n": int(mask.sum()),
            "challenger": calibration.score(y_test[mask], challenger[mask]),
            "champion": calibration.score(y_test[mask], champion[mask]),
            "delta": calibration.bootstrap_delta(
                y_test[mask], challenger[mask], champion[mask]
            ),
        }

    out = ROOT / "reports" / "europe_hockey_shadow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, sort_keys=True))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
