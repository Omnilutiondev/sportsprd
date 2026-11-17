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
from app.services import calibration, ensemble, training  # noqa: E402
from app.services.features import (  # noqa: E402
    HOCKEY_ADVANCED_FEATURES,
    HOCKEY_FEATURES,
    TEAM_ADVANCED_FEATURES,
    TEAM_FEATURES,
    TENNIS_ADVANCED_FEATURES,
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
BASE_FEATURES = {
    "hockey": HOCKEY_FEATURES,
    "tennis": TENNIS_FEATURES,
    "volleyball": TEAM_FEATURES,
    "esports": TEAM_FEATURES,
}
ADVANCED_FEATURES = {
    "hockey": HOCKEY_ADVANCED_FEATURES,
    "tennis": TENNIS_ADVANCED_FEATURES,
    "volleyball": TEAM_ADVANCED_FEATURES,
    "esports": TEAM_ADVANCED_FEATURES,
}
HALF_LIVES = {"hockey": 365.0, "tennis": 365.0, "volleyball": 180.0, "esports": 120.0}


def _tennis_stats(conn) -> dict:
    rows = conn.execute(
        "SELECT event_id, player_id, aces, double_faults, serve_points, first_in, "
        "first_won, second_won, bp_saved, bp_faced FROM tennis_match_stats"
    ).fetchall()
    return {(row["event_id"], row["player_id"]): dict(row) for row in rows}


def _load_records(conn, sport: str) -> list[dict]:
    if sport == "hockey":
        events = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM events WHERE sport = 'hockey' ORDER BY start_time_utc"
            ).fetchall()
        ]
        return [
            row
            for row in build_hockey_features(events, include_advanced=True)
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
            for row in build_tennis_features(
                events, _tennis_stats(conn), include_advanced=True
            )
            if row.get("is_final")
            and row.get("home_win") is not None
            and row["features"]["home_cold"] == 0
            and row["features"]["away_cold"] == 0
        ]
    events = [
        dict(row)
        for row in conn.execute(
            "SELECT * FROM events WHERE sport = ? ORDER BY start_time_utc", (sport,)
        ).fetchall()
    ]
    return [
        row
        for row in build_team_features(events, sport, include_advanced=True)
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


def _xy(rows: list[dict], features: list[str]) -> tuple[np.ndarray, np.ndarray]:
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


def _fit_pair(sport: str, x_train, y_train, weights) -> dict:
    models = {}
    for name, candidate in _candidates(sport).items():
        model = clone(candidate)
        if weights is None:
            model.fit(x_train, y_train)
        else:
            training.fit_with_weights(model, x_train, y_train, weights)
        models[name] = model
    return models


def _calibrated_test(models, x_val, y_val, x_test) -> tuple[np.ndarray, np.ndarray, str]:
    probabilities = {name: model.predict_proba(x_val)[:, 1] for name, model in models.items()}
    best_name = min(
        probabilities,
        key=lambda name: calibration.score(y_val, probabilities[name])["log_loss"],
    )
    calibrator = calibration.fit(probabilities[best_name], y_val, "isotonic")
    test = calibrator.predict(models[best_name].predict_proba(x_test)[:, 1])
    return test, probabilities[best_name], best_name


def _ensemble_test(models, x_val, y_val, x_test) -> tuple[np.ndarray, list[float]]:
    names = list(models)
    weights, _ = ensemble.blend_weights(
        [models[names[0]], models[names[1]]], x_val, y_val
    )
    blended = ensemble.BlendedModel([models[names[0]], models[names[1]]], weights)
    calibrator = calibration.fit(blended.predict_proba(x_val)[:, 1], y_val, "isotonic")
    return calibrator.predict(blended.predict_proba(x_test)[:, 1]), weights


def _variant(y_test, probabilities, baseline) -> dict:
    result = calibration.score(y_test, probabilities)
    result["delta_log_loss"] = calibration.bootstrap_delta(
        y_test, probabilities, baseline, samples=2000
    )
    return result


def run_sport(conn, sport: str) -> dict:
    records = _load_records(conn, sport)
    train, val, test = _split(records, sport)
    if min(len(train), len(val), len(test)) < 100:
        return {"error": "splits too small", "n": [len(train), len(val), len(test)]}

    x_train_base, y_train = _xy(train, BASE_FEATURES[sport])
    x_val_base, y_val = _xy(val, BASE_FEATURES[sport])
    x_test_base, y_test = _xy(test, BASE_FEATURES[sport])

    baseline_models = _fit_pair(sport, x_train_base, y_train, None)
    baseline_test, _, baseline_name = _calibrated_test(
        baseline_models, x_val_base, y_val, x_test_base
    )
    variants = {"baseline_current": _variant(y_test, baseline_test, baseline_test)}

    x_train, _ = _xy(train, ADVANCED_FEATURES[sport])
    x_val, _ = _xy(val, ADVANCED_FEATURES[sport])
    x_test, _ = _xy(test, ADVANCED_FEATURES[sport])
    dates = [row["start_time_utc"] for row in train]
    weights = training.time_decay_weights(dates, HALF_LIVES[sport])

    advanced_models = _fit_pair(sport, x_train, y_train, None)
    advanced_test, _, advanced_name = _calibrated_test(
        advanced_models, x_val, y_val, x_test
    )
    variants["advanced_single"] = _variant(y_test, advanced_test, baseline_test)

    weighted_models = _fit_pair(sport, x_train, y_train, weights)
    weighted_test, _, weighted_name = _calibrated_test(
        weighted_models, x_val, y_val, x_test
    )
    variants["advanced_weighted"] = _variant(y_test, weighted_test, baseline_test)

    ensemble_test, ensemble_weights = _ensemble_test(
        weighted_models, x_val, y_val, x_test
    )
    variants["ensemble_weighted"] = _variant(y_test, ensemble_test, baseline_test)

    unweighted_ensemble_test, unweighted_weights = _ensemble_test(
        advanced_models, x_val, y_val, x_test
    )
    variants["ensemble_unweighted"] = _variant(
        y_test, unweighted_ensemble_test, baseline_test
    )

    return {
        "n": {"train": len(train), "val": len(val), "test": len(test)},
        "baseline_estimator": baseline_name,
        "advanced_estimator": advanced_name,
        "weighted_estimator": weighted_name,
        "ensemble_weights": ensemble_weights,
        "unweighted_ensemble_weights": unweighted_weights,
        "half_life_days": HALF_LIVES[sport],
        "variants": variants,
    }


def _markdown(payload: dict) -> str:
    lines = [
        "# Model structure shadow experiment",
        "",
        f"Generated: {payload['generated_at']}",
        "",
        "Scope: moneyline, all four sports. Shadow only; no model was registered or promoted.",
        "All variants use legacy isotonic calibration to isolate features, weighting and blending.",
        "Deltas are paired bootstrap log-loss differences versus the current baseline.",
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
                f"Rows train/val/test {result['n']['train']}/{result['n']['val']}/"
                f"{result['n']['test']}; half-life {result['half_life_days']} days; "
                f"ensemble weights {result['ensemble_weights']}.",
                "",
                "| Variant | Log loss | Brier | Slope | ECE | Δ log loss vs baseline (95% CI) |",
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
        "scope": "moneyline model structure shadow experiment",
        "sports": results,
    }
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = settings.reports_dir / "model_structure_shadow.json"
    markdown_path = settings.reports_dir / "model_structure_shadow.md"
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True))
    markdown_path.write_text(_markdown(payload))
    print(json.dumps({sport: result.get("variants", result) for sport, result in results.items()}))
    print(f"wrote {json_path} and {markdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
