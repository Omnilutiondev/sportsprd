from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, log_loss
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.services.features import (  # noqa: E402
    HOCKEY_FEATURES,
    TEAM_FEATURES,
    TENNIS_FEATURES,
    build_hockey_features,
    build_team_features,
    build_tennis_features,
)

SPORTS = ("hockey", "tennis", "volleyball", "esports")
FIXED_SPLITS = {
    "hockey": {"train_end": "2024-06-30", "val_end": "2025-12-31"},
    "tennis": {"train_end": "2024-12-31", "val_end": "2025-12-31"},
}
SPLIT_LABEL = {
    "hockey": "2026 holdout",
    "tennis": "2026 holdout",
    "volleyball": "walk-forward holdout",
    "esports": "walk-forward holdout",
}


def _row(sport, market, title, key, version, start, prob, outcome, split, now):
    """Store the selected side's probability, matching live prediction semantics."""
    selected = prob >= 0.5
    correct = 1 if selected == bool(outcome) else 0
    p_selected = prob if selected else 1 - prob
    brier = (p_selected - correct) ** 2
    log_loss_value = -math.log(p_selected if correct else max(1e-12, 1 - p_selected))
    return (
        hashlib.sha256(f"{sport}:{market}:{title or ''}:{key}".encode()).hexdigest()[:24],
        sport,
        market,
        title,
        version,
        start,
        round(p_selected, 4),
        int(outcome),
        correct,
        round(brier, 6),
        round(log_loss_value, 6),
        split,
        now,
    )


def _candidates(sport: str) -> dict:
    gbm = {
        "max_iter": 400 if sport == "hockey" else 300,
        "learning_rate": 0.05,
        "max_leaf_nodes": 15,
        "min_samples_leaf": 40,
        "random_state": 42,
    }
    if sport == "hockey":
        gbm["l2_regularization"] = 1.0
    return {
        "gbm": HistGradientBoostingClassifier(**gbm),
        "logistic": Pipeline(
            [("scale", StandardScaler()), ("clf", LogisticRegression(C=0.5, max_iter=2000))]
        ),
    }


def _records(conn, sport: str, title: str | None = None) -> tuple[list[dict], list[str]]:
    if sport == "tennis":
        events = [
            dict(r)
            for r in conn.execute(
                "SELECT id, sport, league, start_time_utc, home_team_id, away_team_id, home_score, away_score, is_final "
                "FROM events WHERE sport = 'tennis' AND source != 'the-odds-api' ORDER BY start_time_utc"
            ).fetchall()
        ]
        records = build_tennis_features(events)
        features = TENNIS_FEATURES
    elif sport == "hockey":
        events = [
            dict(r)
            for r in conn.execute(
                "SELECT id, sport, season, start_time_utc, home_team_id, away_team_id, home_score, away_score, is_final "
                "FROM events WHERE sport = 'hockey' ORDER BY start_time_utc"
            ).fetchall()
        ]
        records = build_hockey_features(events)
        features = HOCKEY_FEATURES
    else:
        events = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM events WHERE sport = ? AND (? IS NULL OR title = ?) "
                "ORDER BY start_time_utc",
                (sport, title, title),
            ).fetchall()
        ]
        records = build_team_features(events, sport)
        features = TEAM_FEATURES

    usable = [r for r in records if r["home_win"] is not None]
    if sport != "hockey":
        usable = [
            r
            for r in usable
            if r["features"].get("home_cold") == 0 and r["features"].get("away_cold") == 0
        ]
    return usable, features


def _split(records: list[dict], sport: str) -> tuple[list[dict], list[dict], list[dict]]:
    if sport in FIXED_SPLITS:
        train_end = FIXED_SPLITS[sport]["train_end"]
        val_end = FIXED_SPLITS[sport]["val_end"]
        train = [r for r in records if r["start_time_utc"][:10] <= train_end]
        val = [r for r in records if train_end < r["start_time_utc"][:10] <= val_end]
        test = [r for r in records if r["start_time_utc"][:10] > val_end]
        return train, val, test

    days = sorted({r["start_time_utc"][:10] for r in records})
    train_end = days[max(0, int(len(days) * 0.65) - 1)]
    val_end = days[max(1, int(len(days) * 0.82) - 1)]
    train = [r for r in records if r["start_time_utc"][:10] <= train_end]
    val = [r for r in records if train_end < r["start_time_utc"][:10] <= val_end]
    test = [r for r in records if r["start_time_utc"][:10] > val_end]
    return train, val, test


def _fit(train, val, test, features, sport):
    def xy(rows):
        return (
            np.array([[r["features"][f] for f in features] for r in rows], dtype=float),
            np.array([r["home_win"] for r in rows], dtype=int),
        )

    x_train, y_train = xy(train)
    x_val, y_val = xy(val)
    x_test, _ = xy(test)

    best_name, best_model, best_loss = None, None, float("inf")
    for name, candidate in _candidates(sport).items():
        candidate.fit(x_train, y_train)
        loss = float(log_loss(y_val, candidate.predict_proba(x_val)[:, 1], labels=[0, 1]))
        if loss < best_loss:
            best_name, best_model, best_loss = name, candidate, loss

    calibrator = IsotonicRegression(out_of_bounds="clip")
    calibrator.fit(best_model.predict_proba(x_val)[:, 1], y_val)
    probs = np.clip(calibrator.predict(best_model.predict_proba(x_test)[:, 1]), 0.02, 0.98)
    return probs, best_name, best_loss


def rows_for_sport(conn, sport: str, now: str, title: str | None = None) -> tuple[list[tuple], dict]:
    records, features = _records(conn, sport, title)
    if len(records) < 400:
        raise RuntimeError(f"{sport}: only {len(records)} usable completed rows")

    train, val, test = _split(records, sport)
    if min(len(train), len(val), len(test)) < 100:
        raise RuntimeError(
            f"{sport}: splits too small (train={len(train)}, val={len(val)}, test={len(test)})"
        )

    probs, selected, validation_loss = _fit(train, val, test, features, sport)
    test_start = min(r["start_time_utc"] for r in test)
    suffix = "".join(ch for ch in (title or "").lower() if ch.isalnum())
    version = f"{sport}-moneyline-holdout" + (f"-{suffix}" if suffix else "")
    split = SPLIT_LABEL[sport]
    rows = [
        _row(
            sport,
            "moneyline",
            title,
            r["event_id"],
            version,
            r["start_time_utc"],
            float(p),
            r["home_win"],
            split,
            now,
        )
        for r, p in zip(test, probs)
    ]
    p = np.array([row[6] for row in rows], dtype=float)
    correct = np.array([row[8] for row in rows], dtype=int)
    summary = {
        "sport": sport,
        "title": title,
        "rows": len(rows),
        "selected": selected,
        "validation_log_loss": round(validation_loss, 5),
        "test_log_loss": round(float(log_loss(correct, p, labels=[0, 1])), 5),
        "test_accuracy": round(float(accuracy_score(correct, (p >= 0.5).astype(int))), 4),
        "test_start": test_start[:10],
        "split": split,
    }
    return rows, summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sport", choices=SPORTS, help="backtest one sport (default: all)")
    args = parser.parse_args()
    if args.sport:
        targets = [(args.sport, None)]
    else:
        targets = [(sport, None) for sport in SPORTS]
    if args.sport in (None, "esports"):
        targets = [target for target in targets if target[0] != "esports"] + [
            ("esports", "Dota 2"),
            ("esports", "CS2"),
            ("esports", "League of Legends"),
        ]

    db.init_db()
    conn = db.connect()
    now = db.utcnow()
    all_rows: list[tuple] = []
    summaries: list[dict] = []
    failures: list[str] = []
    try:
        for sport, title in targets:
            label = f"{sport}:{title}" if title else sport
            try:
                rows, summary = rows_for_sport(conn, sport, now, title)
            except Exception as exc:  # noqa: BLE001
                failures.append(f"{label}: {str(exc)[:200]}")
                continue
            all_rows.extend(rows)
            summaries.append(summary)

        if all_rows:
            with db.tx(conn):
                for summary in summaries:
                    conn.execute(
                        "DELETE FROM backtest_predictions WHERE sport = ? AND market = 'moneyline' "
                        "AND COALESCE(title, '') = COALESCE(?, '')",
                        (summary["sport"], summary["title"]),
                    )
                conn.executemany(
                    "INSERT OR REPLACE INTO backtest_predictions (id, sport, market, title, model_version, start_time_utc, probability, outcome, correct, brier, log_loss, split, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    all_rows,
                )
    finally:
        conn.close()

    print(json.dumps({"sports": summaries, "failures": failures}))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
