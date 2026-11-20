from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.base import clone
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

SPORTS = ("hockey", "tennis", "volleyball", "esports")
FIXED_SPLITS = {
    "hockey": ("2024-06-30", "2025-12-31"),
    "tennis": ("2024-12-31", "2025-12-31"),
}
FEATURES = {
    "hockey": HOCKEY_FEATURES,
    "tennis": TENNIS_FEATURES,
    "volleyball": TEAM_FEATURES,
    "esports": TEAM_FEATURES,
}


def _load_records(conn, sport: str, title: str | None = None) -> list[dict]:
    if sport == "hockey":
        events = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM events WHERE sport = 'hockey' ORDER BY start_time_utc"
            ).fetchall()
        ]
        return [
            row
            for row in build_hockey_features(events)
            if row.get("home_win") is not None
        ]
    if sport == "tennis":
        events = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM events WHERE sport = 'tennis' AND source != 'the-odds-api' "
                "ORDER BY start_time_utc"
            ).fetchall()
        ]
        return [
            row
            for row in build_tennis_features(events)
            if row.get("is_final")
            and row.get("home_win") is not None
            and row["features"]["home_cold"] == 0
            and row["features"]["away_cold"] == 0
        ]
    events = [
        dict(row)
        for row in conn.execute(
            "SELECT * FROM events WHERE sport = ? AND (? IS NULL OR title = ?) "
            "ORDER BY start_time_utc",
            (sport, title, title),
        ).fetchall()
    ]
    return [
        row
        for row in build_team_features(events, sport)
        if row.get("home_win") is not None
        and row["features"]["home_cold"] == 0
        and row["features"]["away_cold"] == 0
    ]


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


def _xy(rows: list[dict], sport: str) -> tuple[np.ndarray, np.ndarray]:
    features = FEATURES[sport]
    return (
        np.array([[row["features"][name] for name in features] for row in rows], dtype=float),
        np.array([row["home_win"] for row in rows], dtype=int),
    )


def _candidates(sport: str) -> dict:
    if sport == "hockey":
        gbm = HistGradientBoostingClassifier(
            max_iter=400,
            learning_rate=0.05,
            max_leaf_nodes=15,
            min_samples_leaf=40,
            l2_regularization=1.0,
            random_state=42,
        )
    else:
        gbm = HistGradientBoostingClassifier(
            max_iter=300,
            learning_rate=0.05,
            max_leaf_nodes=15,
            min_samples_leaf=40,
            random_state=42,
        )
    return {
        "gbm": gbm,
        "logistic": Pipeline(
            [("scale", StandardScaler()), ("clf", LogisticRegression(C=0.5, max_iter=2000))]
        ),
    }


def _select(train: list[dict], val: list[dict], sport: str) -> tuple[str, object, dict]:
    x_train, y_train = _xy(train, sport)
    x_val, y_val = _xy(val, sport)
    best_name, best_model, best_loss, report = None, None, float("inf"), {}
    for name, candidate in _candidates(sport).items():
        candidate.fit(x_train, y_train)
        probabilities = candidate.predict_proba(x_val)[:, 1]
        loss = calibration.score(y_val, probabilities)["log_loss"]
        report[name] = loss
        if loss < best_loss:
            best_name, best_model, best_loss = name, candidate, loss
    return best_name, best_model, report


def _variant(outcomes, probabilities, baseline) -> dict:
    result = calibration.score(outcomes, probabilities)
    result["delta_log_loss"] = calibration.bootstrap_delta(
        outcomes, probabilities, baseline, samples=2000
    )
    return result


def run_sport(conn, sport: str, title: str | None = None) -> dict:
    records = _load_records(conn, sport, title)
    train, val, test = _split(records, sport)
    if min(len(train), len(val), len(test)) < 100:
        return {"error": "splits too small", "n": [len(train), len(val), len(test)]}

    best_name, best_model, candidate_report = _select(train, val, sport)
    x_train, y_train = _xy(train, sport)
    x_val, y_val = _xy(val, sport)
    x_test, y_test = _xy(test, sport)

    val_raw = best_model.predict_proba(x_val)[:, 1]
    legacy_calibrator = calibration.fit(val_raw, y_val, "isotonic")

    # Current production path: calibrator fitted on the train-only model,
    # then served next to a model refit on train + validation.
    test_raw_train = best_model.predict_proba(x_test)[:, 1]
    current_eval = legacy_calibrator.predict(test_raw_train)

    x_dev = np.vstack([x_train, x_val])
    y_dev = np.concatenate([y_train, y_val])
    final_model = clone(best_model).fit(x_dev, y_dev)
    test_raw_final = final_model.predict_proba(x_test)[:, 1]
    current_served = legacy_calibrator.predict(test_raw_final)

    oof_raw, oof_y, _ = calibration.expanding_oof(
        lambda: clone(best_model), x_dev, y_dev, folds=5
    )
    variants = {
        "current_eval": _variant(y_test, current_eval, current_served),
        "current_served": _variant(y_test, current_served, current_served),
        "uncalibrated": _variant(y_test, test_raw_final, current_served),
    }
    for method in calibration.METHODS:
        fitted = calibration.fit(oof_raw, oof_y, method)
        variants[f"oof_{method}"] = _variant(
            y_test, fitted.predict(test_raw_final), current_served
        )

    return {
        "selected": best_name,
        "candidates": {name: round(value, 6) for name, value in candidate_report.items()},
        "n": {"train": len(train), "val": len(val), "test": len(test)},
        "oof_rows": int(len(oof_y)),
        "variants": variants,
    }


def _markdown(payload: dict) -> str:
    lines = [
        "# Calibration shadow experiment",
        "",
        f"Generated: {payload['generated_at']}",
        "",
        "Scope: moneyline, all four sports. Shadow only; no model was registered or promoted.",
        "Deltas are paired bootstrap differences in log loss versus the current served path.",
        "Negative is better; a 95% interval entirely below zero is a significant improvement.",
        "",
    ]
    for sport, result in payload["sports"].items():
        lines.extend([f"## {sport}", ""])
        if "error" in result:
            lines.extend([f"Skipped: {result['error']} (n={result['n']})", ""])
            continue
        lines.extend(
            [
                f"Selected estimator: {result['selected']}; rows train/val/test "
                f"{result['n']['train']}/{result['n']['val']}/{result['n']['test']}; "
                f"OOF calibration rows {result['oof_rows']}.",
                "",
                "| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs served (95% CI) |",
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
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--title", help="esports title to evaluate on its own")
    args = parser.parse_args()

    db.init_db()
    conn = db.connect()
    try:
        if args.title:
            results = {"esports": run_sport(conn, "esports", args.title)}
        else:
            results = {sport: run_sport(conn, sport) for sport in SPORTS}
    finally:
        conn.close()

    slug = "".join(ch for ch in (args.title or "").lower() if ch.isalnum())
    suffix = f"_{slug}" if slug else ""
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "scope": "moneyline calibration shadow experiment",
        "sports": results,
    }
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = settings.reports_dir / f"calibration_shadow{suffix}.json"
    markdown_path = settings.reports_dir / f"calibration_shadow{suffix}.md"
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True))
    markdown_path.write_text(_markdown(payload))
    print(json.dumps({sport: result.get("variants", result) for sport, result in results.items()}))
    print(f"wrote {json_path} and {markdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
