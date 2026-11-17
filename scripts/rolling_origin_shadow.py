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
from app.services import calibration, training  # noqa: E402
from app.services.features import (  # noqa: E402
    TEAM_ADVANCED_FEATURES,
    TEAM_FEATURES,
    TENNIS_ADVANCED_FEATURES,
    TENNIS_FEATURES,
    build_team_features,
    build_tennis_features,
)

FOLDS = 4
MIN_TRAIN_FRACTION = 0.50


def _tennis_stats(conn) -> dict:
    rows = conn.execute(
        "SELECT event_id, player_id, aces, double_faults, serve_points, first_in, "
        "first_won, second_won, bp_saved, bp_faced FROM tennis_match_stats"
    ).fetchall()
    return {(row["event_id"], row["player_id"]): dict(row) for row in rows}


def _load_records(conn, sport: str) -> list[dict]:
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


def _xy(rows: list[dict], features: list[str]) -> tuple[np.ndarray, np.ndarray]:
    return (
        np.array([[row["features"][name] for name in features] for row in rows], dtype=float),
        np.array([row["home_win"] for row in rows], dtype=int),
    )


def _logistic() -> Pipeline:
    return Pipeline(
        [("scale", StandardScaler()), ("clf", LogisticRegression(C=0.5, max_iter=2000))]
    )


def _gbm() -> HistGradientBoostingClassifier:
    return HistGradientBoostingClassifier(
        max_iter=300, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=40, random_state=42
    )


def _fit(model, x, y, weights=None):
    if weights is None:
        model.fit(x, y)
    else:
        training.fit_with_weights(model, x, y, weights)
    return model


def _legacy_variant(train, test, features, estimator_factory, half_life=None) -> np.ndarray:
    calibration_rows = max(100, len(train) // 5)
    core = train[:-calibration_rows]
    calibration_set = train[-calibration_rows:]
    x_core, y_core = _xy(core, features)
    x_cal, y_cal = _xy(calibration_set, features)
    x_test, _ = _xy(test, features)
    weights = (
        training.time_decay_weights(
            [row["start_time_utc"] for row in core], half_life
        )
        if half_life
        else None
    )
    model = _fit(estimator_factory(), x_core, y_core, weights)
    calibrator = calibration.fit(
        model.predict_proba(x_cal)[:, 1], y_cal, "isotonic"
    )
    return calibrator.predict(model.predict_proba(x_test)[:, 1])


def _oof_variant(train, test, features, estimator_factory, half_life=None) -> np.ndarray:
    x_train, y_train = _xy(train, features)
    x_test, _ = _xy(test, features)
    weights = (
        training.time_decay_weights(
            [row["start_time_utc"] for row in train], half_life
        )
        if half_life
        else None
    )
    oof_raw, oof_y, _ = calibration.expanding_oof(
        lambda: clone(estimator_factory()), x_train, y_train, folds=4
    )
    calibrator = calibration.fit(oof_raw, oof_y, "isotonic")
    final = _fit(estimator_factory(), x_train, y_train, weights)
    return calibrator.predict(final.predict_proba(x_test)[:, 1])


def _fold_boundaries(total: int) -> list[tuple[int, int]]:
    start = int(total * MIN_TRAIN_FRACTION)
    edges = np.linspace(start, total, FOLDS + 1, dtype=int)
    return [(int(edges[index]), int(edges[index + 1])) for index in range(FOLDS)]


def _delta_interval(delta: np.ndarray, samples: int = 2000, alpha: float = 0.05) -> dict:
    rng = np.random.default_rng(42)
    indexes = rng.integers(0, len(delta), size=(samples, len(delta)))
    means = delta[indexes].mean(axis=1)
    return {
        "delta": round(float(delta.mean()), 6),
        "lower": round(float(np.percentile(means, 100 * alpha / 2)), 6),
        "upper": round(float(np.percentile(means, 100 * (1 - alpha / 2))), 6),
    }


def _evaluate(records, sport: str) -> dict:
    folds = []
    base_losses = []
    candidate_losses = []
    for index, (start, end) in enumerate(_fold_boundaries(len(records))):
        train, test = records[:start], records[start:end]
        if sport == "tennis":
            baseline = _oof_variant(train, test, TENNIS_FEATURES, _gbm)
            advanced = _oof_variant(train, test, TENNIS_ADVANCED_FEATURES, _gbm)
        else:
            baseline = _legacy_variant(train, test, TEAM_FEATURES, _logistic)
            advanced = _legacy_variant(
                train, test, TEAM_ADVANCED_FEATURES, _logistic, half_life=120.0
            )
        y_test = np.array([row["home_win"] for row in test], dtype=int)
        baseline_loss = calibration._losses(y_test, baseline)
        advanced_loss = calibration._losses(y_test, advanced)
        base_losses.extend(baseline_loss.tolist())
        candidate_losses.extend(advanced_loss.tolist())
        folds.append(
            {
                "fold": index + 1,
                "train": len(train),
                "test": len(test),
                "baseline_log_loss": round(float(baseline_loss.mean()), 6),
                "advanced_log_loss": round(float(advanced_loss.mean()), 6),
                "delta": round(float((advanced_loss - baseline_loss).mean()), 6),
            }
        )
    base = np.array(base_losses)
    candidate = np.array(candidate_losses)
    delta = candidate - base
    interval = _delta_interval(delta)
    wins = sum(1 for fold in folds if fold["delta"] < 0)
    return {
        "folds": folds,
        "aggregate": {
            "rows": int(len(delta)),
            "baseline_log_loss": round(float(base.mean()), 6),
            "advanced_log_loss": round(float(candidate.mean()), 6),
            "delta": round(float(delta.mean()), 6),
            "lower": interval["lower"],
            "upper": interval["upper"],
            "fold_wins": wins,
            "fold_count": len(folds),
            "stable": bool(delta.mean() < 0 and interval["upper"] < 0 and wins >= 3),
        },
    }


def _markdown(payload: dict) -> str:
    lines = [
        "# Rolling-origin shadow",
        "",
        f"Generated: {payload['generated_at']}",
        "",
        "Expanding-window folds; test blocks are never used for fitting or calibration.",
        "Tennis compares base + OOF isotonic with advanced + OOF isotonic.",
        "Esports compares base legacy with advanced + 120-day decay legacy.",
        "",
    ]
    for sport, result in payload["sports"].items():
        lines.extend([f"## {sport}", ""])
        lines.append(
            "| Fold | Train | Test | Baseline | Advanced | Δ |"
        )
        lines.append("|---|---:|---:|---:|---:|---:|")
        for fold in result["folds"]:
            lines.append(
                f"| {fold['fold']} | {fold['train']} | {fold['test']} | "
                f"{fold['baseline_log_loss']:.4f} | {fold['advanced_log_loss']:.4f} | "
                f"{fold['delta']:+.4f} |"
            )
        aggregate = result["aggregate"]
        lines.extend(
            [
                "",
                f"Pooled delta {aggregate['delta']:+.4f} "
                f"[{aggregate['lower']:+.4f}, {aggregate['upper']:+.4f}]; "
                f"fold wins {aggregate['fold_wins']}/{aggregate['fold_count']}; "
                f"stable={aggregate['stable']}.",
                "",
            ]
        )
    return "\n".join(lines)


def main() -> int:
    db.init_db()
    conn = db.connect()
    try:
        results = {
            sport: _evaluate(_load_records(conn, sport), sport)
            for sport in ("esports", "tennis")
        }
    finally:
        conn.close()
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "scope": "rolling-origin stability check",
        "sports": results,
    }
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = settings.reports_dir / "rolling_origin_shadow.json"
    markdown_path = settings.reports_dir / "rolling_origin_shadow.md"
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True))
    markdown_path.write_text(_markdown(payload))
    print(json.dumps({sport: result["aggregate"] for sport, result in results.items()}))
    print(f"wrote {json_path} and {markdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
