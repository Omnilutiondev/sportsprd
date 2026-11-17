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
BLOCKS = 10
MIN_ADAPTIVE_ROWS = 150


def _load(conn, sport: str):
    events = [
        dict(row)
        for row in conn.execute(
            "SELECT * FROM events WHERE sport = ? ORDER BY start_time_utc", (sport,)
        ).fetchall()
    ]
    if sport == "hockey":
        records = build_hockey_features(events)
        return [row for row in records if row.get("home_win") is not None]
    if sport == "tennis":
        events = [event for event in events if event.get("source") != "the-odds-api"]
        records = build_tennis_features(events)
        return [
            row
            for row in records
            if row.get("is_final")
            and row.get("home_win") is not None
            and row["features"]["home_cold"] == 0
            and row["features"]["away_cold"] == 0
        ]
    records = build_team_features(events, sport)
    return [
        row
        for row in records
        if row.get("home_win") is not None
        and row["features"]["home_cold"] == 0
        and row["features"]["away_cold"] == 0
    ]


def _split(records, sport):
    if sport in FIXED_SPLITS:
        train_end, val_end = FIXED_SPLITS[sport]
    else:
        days = sorted({row["start_time_utc"][:10] for row in records})
        train_end = days[max(0, int(len(days) * 0.65) - 1)]
        val_end = days[max(1, int(len(days) * 0.82) - 1)]
    train = [row for row in records if row["start_time_utc"][:10] <= train_end]
    val = [row for row in records if train_end < row["start_time_utc"][:10] <= val_end]
    test = [row for row in records if row["start_time_utc"][:10] > val_end]
    return train, val, test


def _xy(rows, features):
    return (
        np.array([[row["features"][name] for name in features] for row in rows], dtype=float),
        np.array([row["home_win"] for row in rows], dtype=int),
    )


def _fit(train, val, test, features, sport):
    x_train, y_train = _xy(train, features)
    x_val, y_val = _xy(val, features)
    x_test, _ = _xy(test, features)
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
    candidates = {
        "gbm": gbm,
        "logistic": Pipeline(
            [("scale", StandardScaler()), ("clf", LogisticRegression(C=0.5, max_iter=2000))]
        ),
    }
    best, best_loss = None, float("inf")
    for candidate in candidates.values():
        candidate.fit(x_train, y_train)
        loss = calibration.score(y_val, candidate.predict_proba(x_val)[:, 1])["log_loss"]
        if loss < best_loss:
            best, best_loss = candidate, loss
    return best.predict_proba(x_val)[:, 1], y_val, best.predict_proba(x_test)[:, 1]


def _evaluate(conn, sport: str) -> dict:
    records = _load(conn, sport)
    train, val, test = _split(records, sport)
    if min(len(train), len(val), len(test)) < 100:
        return {"error": "splits too small"}
    val_raw, y_val, test_raw = _fit(train, val, test, FEATURES[sport], sport)
    static = calibration.fit(val_raw, y_val, "isotonic")
    y_test = np.array([row["home_win"] for row in test], dtype=int)

    static_losses = []
    adaptive_losses = []
    history_raw = list(val_raw)
    history_y = list(y_val)
    edges = np.linspace(0, len(test), BLOCKS + 1, dtype=int)
    blocks = []
    for index in range(BLOCKS):
        start, end = int(edges[index]), int(edges[index + 1])
        if end <= start:
            continue
        block_raw = test_raw[start:end]
        block_y = y_test[start:end]
        static_p = static.predict(block_raw)
        if len(history_y) >= MIN_ADAPTIVE_ROWS:
            adaptive = calibration.fit(history_raw, history_y, "beta")
            adaptive_p = adaptive.predict(block_raw)
        else:
            adaptive_p = static_p
        static_loss = calibration._losses(block_y, static_p)
        adaptive_loss = calibration._losses(block_y, adaptive_p)
        static_losses.extend(static_loss.tolist())
        adaptive_losses.extend(adaptive_loss.tolist())
        blocks.append(
            {
                "block": index + 1,
                "n": int(end - start),
                "static_log_loss": round(float(static_loss.mean()), 6),
                "adaptive_log_loss": round(float(adaptive_loss.mean()), 6),
                "delta": round(float((adaptive_loss - static_loss).mean()), 6),
            }
        )
        history_raw.extend(block_raw.tolist())
        history_y.extend(block_y.tolist())

    static_array = np.array(static_losses)
    adaptive_array = np.array(adaptive_losses)
    delta = adaptive_array - static_array
    rng = np.random.default_rng(42)
    means = delta[rng.integers(0, len(delta), size=(2000, len(delta)))].mean(axis=1)
    return {
        "blocks": blocks,
        "aggregate": {
            "n": int(len(delta)),
            "static_log_loss": round(float(static_array.mean()), 6),
            "adaptive_log_loss": round(float(adaptive_array.mean()), 6),
            "delta": round(float(delta.mean()), 6),
            "lower": round(float(np.percentile(means, 2.5)), 6),
            "upper": round(float(np.percentile(means, 97.5)), 6),
        },
    }


def _markdown(payload: dict) -> str:
    lines = [
        "# Adaptive calibration shadow",
        "",
        f"Generated: {payload['generated_at']}",
        "",
        "Static isotonic fitted on validation vs beta recalibration updated after each block.",
        f"Recalibration starts after {MIN_ADAPTIVE_ROWS} historical outcomes.",
        "",
    ]
    for sport, result in payload["sports"].items():
        lines.extend([f"## {sport}", ""])
        if "error" in result:
            lines.extend([f"Skipped: {result['error']}", ""])
            continue
        aggregate = result["aggregate"]
        lines.extend(
            [
                f"Static {aggregate['static_log_loss']:.4f}; adaptive "
                f"{aggregate['adaptive_log_loss']:.4f}; delta {aggregate['delta']:+.4f} "
                f"[{aggregate['lower']:+.4f}, {aggregate['upper']:+.4f}].",
                "",
                "| Block | n | Static | Adaptive | Δ |",
                "|---|---:|---:|---:|---:|",
            ]
        )
        for block in result["blocks"]:
            lines.append(
                f"| {block['block']} | {block['n']} | {block['static_log_loss']:.4f} | "
                f"{block['adaptive_log_loss']:.4f} | {block['delta']:+.4f} |"
            )
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    db.init_db()
    conn = db.connect()
    try:
        results = {sport: _evaluate(conn, sport) for sport in SPORTS}
    finally:
        conn.close()
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "scope": "adaptive calibration shadow",
        "sports": results,
    }
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = settings.reports_dir / "adaptive_calibration_shadow.json"
    markdown_path = settings.reports_dir / "adaptive_calibration_shadow.md"
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True))
    markdown_path.write_text(_markdown(payload))
    print(json.dumps({sport: result.get("aggregate", result) for sport, result in results.items()}))
    print(f"wrote {json_path} and {markdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
