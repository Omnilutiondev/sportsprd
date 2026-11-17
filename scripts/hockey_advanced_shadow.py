from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.config import settings  # noqa: E402
from app.services import calibration  # noqa: E402
from app.services.features import (  # noqa: E402
    HOCKEY_ADVANCED_FEATURES,
    HOCKEY_FEATURES,
    HOCKEY_PRIOR_FEATURES,
    build_hockey_features,
)

TRAIN_END = "2024-06-30"
VAL_END = "2025-12-31"


def _context(conn):
    codes = {
        row["id"]: row["abbreviation"]
        for row in conn.execute(
            "SELECT id, abbreviation FROM teams WHERE sport = 'hockey'"
        )
    }
    season_stats = {
        (row["season"], row["team"]): dict(row)
        for row in conn.execute("SELECT * FROM hockey_team_seasons")
    }
    return codes, season_stats


def _split(records):
    train = [row for row in records if row["start_time_utc"][:10] <= TRAIN_END]
    val = [row for row in records if TRAIN_END < row["start_time_utc"][:10] <= VAL_END]
    test = [row for row in records if row["start_time_utc"][:10] > VAL_END]
    return train, val, test


def _xy(rows, features):
    return (
        np.array([[row["features"][name] for name in features] for row in rows], dtype=float),
        np.array([row["home_win"] for row in rows], dtype=int),
    )


def _variant(train, val, test, features) -> tuple[np.ndarray, str]:
    x_train, y_train = _xy(train, features)
    x_val, y_val = _xy(val, features)
    x_test, _ = _xy(test, features)
    candidates = {
        "gbm": HistGradientBoostingClassifier(
            max_iter=400, learning_rate=0.05, max_leaf_nodes=15,
            min_samples_leaf=40, l2_regularization=1.0, random_state=42,
        ),
        "logistic": Pipeline(
            [("scale", StandardScaler()), ("clf", LogisticRegression(C=0.5, max_iter=2000))]
        ),
    }
    best_name, best_model, best_loss = None, None, float("inf")
    for name, candidate in candidates.items():
        candidate.fit(x_train, y_train)
        loss = calibration.score(y_val, candidate.predict_proba(x_val)[:, 1])["log_loss"]
        if loss < best_loss:
            best_name, best_model, best_loss = name, candidate, loss
    calibrator = calibration.fit(best_model.predict_proba(x_val)[:, 1], y_val, "isotonic")
    return calibrator.predict(best_model.predict_proba(x_test)[:, 1]), best_name


def main() -> int:
    db.init_db()
    conn = db.connect()
    try:
        events = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM events WHERE sport = 'hockey' ORDER BY start_time_utc"
            ).fetchall()
        ]
        codes, season_stats = _context(conn)
    finally:
        conn.close()
    base_records = [
        row for row in build_hockey_features(events) if row.get("home_win") is not None
    ]
    advanced_records = [
        row
        for row in build_hockey_features(
            events, include_advanced=True, team_codes=codes, season_stats=season_stats
        )
        if row.get("home_win") is not None
    ]
    train, val, test = _split(base_records)
    train_advanced, val_advanced, test_advanced = _split(advanced_records)
    y_test = np.array([row["home_win"] for row in test], dtype=int)
    baseline, baseline_name = _variant(train, val, test, HOCKEY_FEATURES)
    prior, prior_name = _variant(
        train_advanced, val_advanced, test_advanced, HOCKEY_PRIOR_FEATURES
    )
    advanced, advanced_name = _variant(
        train_advanced, val_advanced, test_advanced, HOCKEY_ADVANCED_FEATURES
    )

    def result(probabilities):
        score = calibration.score(y_test, probabilities)
        score["delta_log_loss"] = calibration.bootstrap_delta(
            y_test, probabilities, baseline, samples=2000
        )
        return score

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "scope": "hockey prior-season advanced features shadow",
        "n": {"train": len(train), "val": len(val), "test": len(test)},
        "estimators": {
            "baseline": baseline_name,
            "prior": prior_name,
            "advanced": advanced_name,
        },
        "variants": {
            "baseline": result(baseline),
            "prior_season": result(prior),
            "prior_plus_schedule": result(advanced),
        },
    }
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = settings.reports_dir / "hockey_advanced_shadow.json"
    markdown_path = settings.reports_dir / "hockey_advanced_shadow.md"
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True))
    lines = [
        "# Hockey advanced features shadow",
        "",
        f"Generated: {payload['generated_at']}",
        "",
        "Shadow only. Deltas are paired bootstrap log-loss differences versus the Elo baseline.",
        "",
        "| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs baseline |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, variant in payload["variants"].items():
        delta = variant["delta_log_loss"]
        lines.append(
            f"| {name} | {variant['log_loss']:.4f} | {variant['brier']:.4f} | "
            f"{variant['calibration_slope'] if variant['calibration_slope'] is not None else '—'} | "
            f"{variant['ece']:.4f} | "
            f"{delta['delta']:+.4f} [{delta['lower']:+.4f}, {delta['upper']:+.4f}] |"
        )
    markdown_path.write_text("\n".join(lines))
    print(json.dumps(payload["variants"]))
    print(f"wrote {json_path} and {markdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
