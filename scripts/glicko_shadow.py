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
    HOCKEY_FEATURES,
    TEAM_FEATURES,
    TENNIS_FEATURES,
    build_hockey_features,
    build_team_features,
    build_tennis_features,
)
from app.services.glicko import GLICKO_FEATURES, build_glicko_features  # noqa: E402

SPORTS = ("hockey", "tennis", "volleyball", "esports")
FIXED_SPLITS = {
    "hockey": ("2024-06-30", "2025-12-31"),
    "tennis": ("2024-12-31", "2025-12-31"),
}
BASE_FEATURES = {
    "hockey": HOCKEY_FEATURES,
    "tennis": TENNIS_FEATURES,
    "volleyball": TEAM_FEATURES,
    "esports": TEAM_FEATURES,
}


def _load(conn, sport: str) -> tuple[list[dict], dict[str, dict]]:
    events = [
        dict(row)
        for row in conn.execute(
            "SELECT * FROM events WHERE sport = ? ORDER BY start_time_utc", (sport,)
        ).fetchall()
    ]
    if sport == "hockey":
        records = build_hockey_features(events)
        records = [row for row in records if row.get("home_win") is not None]
    elif sport == "tennis":
        events = [event for event in events if event.get("source") != "the-odds-api"]
        records = build_tennis_features(events)
        records = [
            row
            for row in records
            if row.get("is_final")
            and row.get("home_win") is not None
            and row["features"]["home_cold"] == 0
            and row["features"]["away_cold"] == 0
        ]
    else:
        records = build_team_features(events, sport)
        records = [
            row
            for row in records
            if row.get("home_win") is not None
            and row["features"]["home_cold"] == 0
            and row["features"]["away_cold"] == 0
        ]
    return records, build_glicko_features(events)


def _split(records: list[dict], sport: str) -> tuple[list[dict], list[dict], list[dict]]:
    if sport in FIXED_SPLITS:
        train_end, val_end = FIXED_SPLITS[sport]
    else:
        days = sorted({row["start_time_utc"][:10] for row in records})
        train_end = days[max(0, int(len(days) * 0.65) - 1)]
        val_end = days[max(1, int(len(days) * 0.82) - 1)]
    train = [row for row in records if row["start_time_utc"][:10] <= train_end]
    val = [
        row
        for row in records
        if train_end < row["start_time_utc"][:10] <= val_end
    ]
    test = [row for row in records if row["start_time_utc"][:10] > val_end]
    return train, val, test


def _xy(rows, features, glicko):
    matrix = []
    for row in rows:
        values = dict(row["features"])
        values.update(glicko[row["event_id"]])
        matrix.append([values[name] for name in features])
    return (
        np.array(matrix, dtype=float),
        np.array([row["home_win"] for row in rows], dtype=int),
    )


def _candidates(sport: str) -> dict:
    if sport == "hockey":
        gbm = HistGradientBoostingClassifier(
            max_iter=400, learning_rate=0.05, max_leaf_nodes=15,
            min_samples_leaf=40, l2_regularization=1.0, random_state=42,
        )
    else:
        gbm = HistGradientBoostingClassifier(
            max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
            min_samples_leaf=40, random_state=42,
        )
    return {
        "gbm": gbm,
        "logistic": Pipeline(
            [("scale", StandardScaler()), ("clf", LogisticRegression(C=0.5, max_iter=2000))]
        ),
    }


def _variant(train, val, test, sport, features, glicko) -> tuple[np.ndarray, str]:
    x_train, y_train = _xy(train, features, glicko)
    x_val, y_val = _xy(val, features, glicko)
    x_test, y_test = _xy(test, features, glicko)
    best_name, best_model, best_loss = None, None, float("inf")
    for name, candidate in _candidates(sport).items():
        candidate.fit(x_train, y_train)
        loss = calibration.score(y_val, candidate.predict_proba(x_val)[:, 1])["log_loss"]
        if loss < best_loss:
            best_name, best_model, best_loss = name, candidate, loss
    calibrator = calibration.fit(best_model.predict_proba(x_val)[:, 1], y_val, "isotonic")
    return calibrator.predict(best_model.predict_proba(x_test)[:, 1]), best_name


def run_sport(conn, sport: str) -> dict:
    records, glicko = _load(conn, sport)
    train, val, test = _split(records, sport)
    if min(len(train), len(val), len(test)) < 100:
        return {"error": "splits too small", "n": [len(train), len(val), len(test)]}
    y_test = np.array([row["home_win"] for row in test], dtype=int)
    baseline, baseline_name = _variant(
        train, val, test, sport, BASE_FEATURES[sport], glicko
    )
    combined, combined_name = _variant(
        train, val, test, sport, BASE_FEATURES[sport] + GLICKO_FEATURES, glicko
    )
    only, only_name = _variant(train, val, test, sport, GLICKO_FEATURES, glicko)

    def result(probabilities):
        score = calibration.score(y_test, probabilities)
        score["delta_log_loss"] = calibration.bootstrap_delta(
            y_test, probabilities, baseline, samples=2000
        )
        return score

    return {
        "n": {"train": len(train), "val": len(val), "test": len(test)},
        "baseline_estimator": baseline_name,
        "combined_estimator": combined_name,
        "glicko_only_estimator": only_name,
        "variants": {
            "baseline": result(baseline),
            "base_plus_glicko": result(combined),
            "glicko_only": result(only),
        },
    }


def _markdown(payload: dict) -> str:
    lines = [
        "# Glicko-2 shadow",
        "",
        f"Generated: {payload['generated_at']}",
        "",
        "Shadow only. Deltas are paired bootstrap log-loss differences versus the Elo baseline.",
        "Negative is better; a 95% interval entirely below zero is significant.",
        "",
    ]
    for sport, result in payload["sports"].items():
        lines.extend([f"## {sport}", ""])
        if "error" in result:
            lines.extend([f"Skipped: {result['error']}", ""])
            continue
        lines.append(
            f"Rows train/val/test {result['n']['train']}/{result['n']['val']}/"
            f"{result['n']['test']}."
        )
        lines.extend(
            [
                "",
                "| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs baseline |",
                "|---|---:|---:|---:|---:|---:|",
            ]
        )
        for name, variant in result["variants"].items():
            delta = variant["delta_log_loss"]
            lines.append(
                f"| {name} | {variant['log_loss']:.4f} | {variant['brier']:.4f} | "
                f"{variant['calibration_slope'] if variant['calibration_slope'] is not None else '—'} | "
                f"{variant['ece']:.4f} | "
                f"{delta['delta']:+.4f} [{delta['lower']:+.4f}, {delta['upper']:+.4f}] |"
            )
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    db.init_db()
    conn = db.connect()
    try:
        results = {sport: run_sport(conn, sport) for sport in SPORTS}
    finally:
        conn.close()
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "scope": "Glicko-2 rating shadow",
        "sports": results,
    }
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = settings.reports_dir / "glicko_shadow.json"
    markdown_path = settings.reports_dir / "glicko_shadow.md"
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True))
    markdown_path.write_text(_markdown(payload))
    print(json.dumps({sport: result.get("variants", result) for sport, result in results.items()}))
    print(f"wrote {json_path} and {markdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
