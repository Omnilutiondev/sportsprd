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
    TEAM_FEATURES,
    TENNIS_FEATURES,
    build_team_features,
    build_tennis_features,
)

MIN_SEGMENT_ROWS = 100


def _split(records, fixed):
    if fixed:
        train_end, val_end = fixed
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
    if sport == "tennis":
        candidates = {
            "gbm": HistGradientBoostingClassifier(
                max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                min_samples_leaf=40, random_state=42,
            ),
            "logistic": Pipeline(
                [("scale", StandardScaler()), ("clf", LogisticRegression(C=0.5, max_iter=2000))]
            ),
        }
    else:
        candidates = {
            "gbm": HistGradientBoostingClassifier(
                max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                min_samples_leaf=40, random_state=42,
            ),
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
    return best, best.predict_proba(x_val)[:, 1], y_val, best.predict_proba(x_test)[:, 1]


def _evaluate(conn, sport: str, feature_list, segment_fn, fixed) -> dict:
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
    event_by_id = {event["id"]: event for event in events}
    for row in records:
        row["segment"] = segment_fn(event_by_id[row["event_id"]])
    train, val, test = _split(records, fixed)
    if min(len(train), len(val), len(test)) < 100:
        return {"error": "splits too small"}

    _, val_raw, y_val, test_raw = _fit(train, val, test, feature_list, sport)
    global_calibrator = calibration.fit(val_raw, y_val, "isotonic")
    global_test = global_calibrator.predict(test_raw)

    segment_calibrators = {}
    for segment in {row["segment"] for row in val}:
        segment_val = [row for row in val if row["segment"] == segment]
        if len(segment_val) < MIN_SEGMENT_ROWS:
            continue
        segment_val_raw = np.array(
            [
                val_raw[index]
                for index, row in enumerate(val)
                if row["segment"] == segment
            ]
        )
        segment_val_y = np.array([row["home_win"] for row in segment_val], dtype=int)
        segment_calibrators[segment] = calibration.fit(
            segment_val_raw, segment_val_y, "isotonic"
        )

    segmented_test = np.array(
        [
            segment_calibrators[row["segment"]].predict([test_raw[index]])[0]
            if row["segment"] in segment_calibrators
            else global_test[index]
            for index, row in enumerate(test)
        ]
    )
    y_test = np.array([row["home_win"] for row in test], dtype=int)
    delta = calibration.bootstrap_delta(y_test, segmented_test, global_test, samples=2000)

    segments = []
    for segment in sorted({row["segment"] for row in test}):
        indexes = [index for index, row in enumerate(test) if row["segment"] == segment]
        if not indexes:
            continue
        segment_y = y_test[indexes]
        segments.append(
            {
                "segment": segment,
                "n": len(indexes),
                "global_log_loss": round(
                    float(calibration._losses(segment_y, global_test[indexes]).mean()), 6
                ),
                "segmented_log_loss": round(
                    float(calibration._losses(segment_y, segmented_test[indexes]).mean()), 6
                ),
                "calibrated": segment in segment_calibrators,
            }
        )
    return {
        "n": {"train": len(train), "val": len(val), "test": len(test)},
        "global": calibration.score(y_test, global_test),
        "segmented": calibration.score(y_test, segmented_test),
        "delta_log_loss": delta,
        "segments": segments,
    }


def _tennis_segment(event: dict) -> str:
    surface = (event.get("surface") or "unknown").strip().title()
    return f"{event.get('league') or 'tour'}:{surface}"


def _esports_segment(event: dict) -> str:
    return (event.get("league") or "unknown").strip()


def _markdown(payload: dict) -> str:
    lines = [
        "# Segmented calibration shadow",
        "",
        f"Generated: {payload['generated_at']}",
        "",
        "Global isotonic vs segment-specific isotonic with global fallback.",
        f"Segments need at least {MIN_SEGMENT_ROWS} validation rows to be fitted.",
        "",
    ]
    for sport, result in payload["sports"].items():
        lines.extend([f"## {sport}", ""])
        if "error" in result:
            lines.extend([f"Skipped: {result['error']}", ""])
            continue
        delta = result["delta_log_loss"]
        lines.extend(
            [
                f"Global {result['global']['log_loss']:.4f}; "
                f"segmented {result['segmented']['log_loss']:.4f}; "
                f"delta {delta['delta']:+.4f} [{delta['lower']:+.4f}, {delta['upper']:+.4f}].",
                "",
                "| Segment | Test n | Global | Segmented | Calibrated |",
                "|---|---:|---:|---:|---:|",
            ]
        )
        for segment in result["segments"]:
            lines.append(
                f"| {segment['segment']} | {segment['n']} | "
                f"{segment['global_log_loss']:.4f} | {segment['segmented_log_loss']:.4f} | "
                f"{segment['calibrated']} |"
            )
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    db.init_db()
    conn = db.connect()
    try:
        results = {
            "tennis": _evaluate(
                conn, "tennis", TENNIS_FEATURES, _tennis_segment, ("2024-12-31", "2025-12-31")
            ),
            "esports": _evaluate(conn, "esports", TEAM_FEATURES, _esports_segment, None),
        }
    finally:
        conn.close()
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "scope": "segmented calibration shadow",
        "sports": results,
    }
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = settings.reports_dir / "segmented_calibration_shadow.json"
    markdown_path = settings.reports_dir / "segmented_calibration_shadow.md"
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True))
    markdown_path.write_text(_markdown(payload))
    print(json.dumps({sport: result.get("delta_log_loss", result) for sport, result in results.items()}))
    print(f"wrote {json_path} and {markdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
