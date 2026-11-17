from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.config import settings  # noqa: E402
from app.services import calibration  # noqa: E402
from app.services.features import (  # noqa: E402
    TEAM_FEATURES,
    TENNIS_FEATURES,
    build_team_features,
    build_tennis_features,
)
from app.services.glicko import GLICKO_FEATURES, build_glicko_features  # noqa: E402

FOLDS = 4
MIN_TRAIN_FRACTION = 0.50


def _load(conn, sport: str) -> tuple[list[dict], dict[str, dict]]:
    events = [
        dict(row)
        for row in conn.execute(
            "SELECT * FROM events WHERE sport = ? ORDER BY start_time_utc", (sport,)
        ).fetchall()
    ]
    if sport == "tennis":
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


def _logistic() -> Pipeline:
    return Pipeline(
        [("scale", StandardScaler()), ("clf", LogisticRegression(C=0.5, max_iter=2000))]
    )


def _oof(train, test, features, glicko) -> np.ndarray:
    x_train, y_train = _xy(train, features, glicko)
    x_test, _ = _xy(test, features, glicko)
    oof_raw, oof_y, _ = calibration.expanding_oof(
        _logistic, x_train, y_train, folds=4
    )
    calibrator = calibration.fit(oof_raw, oof_y, "isotonic")
    final = _logistic().fit(x_train, y_train)
    return calibrator.predict(final.predict_proba(x_test)[:, 1])


def _legacy(train, test, features, glicko) -> np.ndarray:
    calibration_rows = max(100, len(train) // 5)
    core, cal_rows = train[:-calibration_rows], train[-calibration_rows:]
    x_core, y_core = _xy(core, features, glicko)
    x_cal, y_cal = _xy(cal_rows, features, glicko)
    x_test, _ = _xy(test, features, glicko)
    model = _logistic().fit(x_core, y_core)
    calibrator = calibration.fit(model.predict_proba(x_cal)[:, 1], y_cal, "isotonic")
    return calibrator.predict(model.predict_proba(x_test)[:, 1])


def _interval(delta: np.ndarray) -> dict:
    rng = np.random.default_rng(42)
    means = delta[rng.integers(0, len(delta), size=(2000, len(delta)))].mean(axis=1)
    return {
        "delta": round(float(delta.mean()), 6),
        "lower": round(float(np.percentile(means, 2.5)), 6),
        "upper": round(float(np.percentile(means, 97.5)), 6),
    }


def _evaluate(records, glicko, sport: str) -> dict:
    folds = []
    baseline_losses = []
    candidate_losses = []
    total = len(records)
    start = int(total * MIN_TRAIN_FRACTION)
    edges = np.linspace(start, total, FOLDS + 1, dtype=int)
    for index in range(FOLDS):
        train, test = records[: int(edges[index])], records[int(edges[index]) : int(edges[index + 1])]
        if sport == "tennis":
            baseline = _oof(train, test, TENNIS_FEATURES, glicko)
            candidate = _oof(train, test, TENNIS_FEATURES + GLICKO_FEATURES, glicko)
        else:
            baseline = _legacy(train, test, TEAM_FEATURES, glicko)
            candidate = _legacy(train, test, GLICKO_FEATURES, glicko)
        y_test = np.array([row["home_win"] for row in test], dtype=int)
        base_loss = calibration._losses(y_test, baseline)
        candidate_loss = calibration._losses(y_test, candidate)
        baseline_losses.extend(base_loss.tolist())
        candidate_losses.extend(candidate_loss.tolist())
        folds.append(
            {
                "fold": index + 1,
                "train": len(train),
                "test": len(test),
                "baseline_log_loss": round(float(base_loss.mean()), 6),
                "candidate_log_loss": round(float(candidate_loss.mean()), 6),
                "delta": round(float((candidate_loss - base_loss).mean()), 6),
            }
        )
    base = np.array(baseline_losses)
    candidate = np.array(candidate_losses)
    delta = candidate - base
    interval = _interval(delta)
    wins = sum(1 for fold in folds if fold["delta"] < 0)
    return {
        "folds": folds,
        "aggregate": {
            "rows": int(len(delta)),
            "baseline_log_loss": round(float(base.mean()), 6),
            "candidate_log_loss": round(float(candidate.mean()), 6),
            "delta": interval["delta"],
            "lower": interval["lower"],
            "upper": interval["upper"],
            "fold_wins": wins,
            "fold_count": FOLDS,
            "stable": bool(delta.mean() < 0 and interval["upper"] < 0 and wins >= 3),
        },
    }


def _markdown(payload: dict) -> str:
    lines = [
        "# Glicko-2 rolling-origin shadow",
        "",
        f"Generated: {payload['generated_at']}",
        "",
        "Tennis: base vs base + Glicko, both with OOF isotonic calibration.",
        "Esports: base vs Glicko-only, both with legacy isotonic calibration.",
        "",
    ]
    for sport, result in payload["sports"].items():
        lines.extend([f"## {sport}", "", "| Fold | Train | Test | Baseline | Candidate | Δ |", "|---|---:|---:|---:|---:|---:|"])
        for fold in result["folds"]:
            lines.append(
                f"| {fold['fold']} | {fold['train']} | {fold['test']} | "
                f"{fold['baseline_log_loss']:.4f} | {fold['candidate_log_loss']:.4f} | "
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
        results = {}
        for sport in ("tennis", "esports"):
            records, glicko = _load(conn, sport)
            results[sport] = _evaluate(records, glicko, sport)
    finally:
        conn.close()
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "scope": "Glicko-2 rolling-origin stability",
        "sports": results,
    }
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = settings.reports_dir / "glicko_rolling_shadow.json"
    markdown_path = settings.reports_dir / "glicko_rolling_shadow.md"
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True))
    markdown_path.write_text(_markdown(payload))
    print(json.dumps({sport: result["aggregate"] for sport, result in results.items()}))
    print(f"wrote {json_path} and {markdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
