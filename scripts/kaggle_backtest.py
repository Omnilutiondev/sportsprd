from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.config import settings  # noqa: E402
from app.services import calibration  # noqa: E402
from app.services.features import (  # noqa: E402
    build_hockey_features,
    build_team_features,
    build_tennis_features,
)

SOURCE = Path("/tmp/kaggle-multisport-out")
SPORTS = ("hockey", "tennis", "volleyball", "esports")


def _records(conn, sport: str, title: str | None = None) -> dict:
    events = [
        dict(row)
        for row in conn.execute(
            "SELECT * FROM events WHERE sport = ? AND (? IS NULL OR title = ?) "
            "ORDER BY start_time_utc",
            (sport, title, title),
        ).fetchall()
    ]
    if sport == "hockey":
        rows = build_hockey_features(events)
    elif sport == "tennis":
        events = [event for event in events if event.get("source") != "the-odds-api"]
        rows = build_tennis_features(events)
    else:
        rows = build_team_features(events, sport)
    return {row["event_id"]: row for row in rows}


def _app_probs(conn, sport: str, frame, title: str | None = None):
    active = conn.execute(
        "SELECT artifact_path FROM model_versions WHERE sport = ? "
        "AND market = 'moneyline' AND status = 'active' "
        "AND COALESCE(title, '') = COALESCE(?, '')",
        (sport, title),
    ).fetchone()
    if not active:
        return None, None, None
    payload = joblib.load(active["artifact_path"])
    records = _records(conn, sport, title)
    ids, y, p = [], [], []
    for event_id, target in zip(frame["event_id"], frame["target"]):
        record = records.get(event_id)
        if not record:
            continue
        x = [[record["features"][name] for name in payload["features"]]]
        raw = float(payload["model"].predict_proba(x)[0, 1])
        ids.append(event_id)
        y.append(int(target))
        p.append(float(min(0.98, max(0.02, payload["calibrator"].predict([raw])[0]))))
    return ids, y, p


def main() -> int:
    metrics = json.loads((SOURCE / "kaggle_multisport_metrics.json").read_text())
    conn = db.connect()
    try:
        active = {
            (row["sport"], row["title"]): json.loads(row["metrics_json"] or "{}")
            for row in conn.execute(
                "SELECT sport, title, metrics_json FROM model_versions "
                "WHERE market = 'moneyline' AND status = 'active'"
            )
        }
    finally:
        conn.close()

    report = {}
    targets = [(sport, None) for sport in SPORTS if sport != "esports"] + [
        ("esports", "Dota 2"),
        ("esports", "CS2"),
        ("esports", "League of Legends"),
    ]
    for sport, title in targets:
        slug = "".join(ch for ch in (title or "").lower() if ch.isalnum())
        key = f"{sport}_{slug}" if title else sport
        frame = pd.read_csv(SOURCE / f"{key}_test_predictions.csv")
        y = frame["target"].to_numpy(dtype=int)
        baseline = frame["baseline_probability"].to_numpy(dtype=float)
        mlp = frame["mlp_probability"].to_numpy(dtype=float)
        delta = calibration.bootstrap_delta(y, mlp, baseline, samples=2000)
        conn = db.connect()
        try:
            app_ids, app_y, app_p = _app_probs(conn, sport, frame, title)
        finally:
            conn.close()
        app_block = None
        if app_p:
            aligned = frame.set_index("event_id").loc[app_ids]
            app_mlp = aligned["mlp_probability"].to_numpy(dtype=float)
            app_baseline = aligned["baseline_probability"].to_numpy(dtype=float)
            app_block = {
                "rows": len(app_ids),
                "app": calibration.score(app_y, app_p),
                "delta_mlp_vs_app": calibration.bootstrap_delta(
                    app_y, app_mlp, app_p, samples=2000
                ),
                "delta_app_vs_baseline": calibration.bootstrap_delta(
                    app_y, app_p, app_baseline, samples=2000
                ),
            }
        report[key] = {
            "sport": sport,
            "title": title,
            "rows": int(len(frame)),
            "baseline": calibration.score(y, baseline),
            "mlp": calibration.score(y, mlp),
            "delta_log_loss_mlp_vs_baseline": delta,
            "app_comparison": app_block,
            "active_model": {
                "validation_log_loss": active.get((sport, title), {})
                .get("validation_calibrated", {})
                .get("log_loss"),
                "reported_test_log_loss": active.get((sport, title), {})
                .get("test_calibrated", {})
                .get("log_loss"),
            },
            "kaggle": metrics.get(key) or metrics.get(sport),
        }

    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = settings.reports_dir / "kaggle_multisport_backtest.json"
    markdown_path = settings.reports_dir / "kaggle_multisport_backtest.md"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True))
    lines = [
        "# Kaggle multi-sport backtest",
        "",
        "Kaggle-hosted MLP versus a gradient-boosted baseline on the same splits.",
        "Deltas are paired bootstrap log-loss differences; negative means the first model is better.",
        "",
        "| Sport | Rows | Baseline | MLP | App | Δ MLP vs baseline | Δ MLP vs app |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for key, result in report.items():
        delta = result["delta_log_loss_mlp_vs_baseline"]
        app = result.get("app_comparison")
        label = f"{result['sport']} · {result['title']}" if result.get("title") else result["sport"]
        app_loss = f"{app['app']['log_loss']:.4f}" if app else "—"
        app_delta = (
            f"{app['delta_mlp_vs_app']['delta']:+.4f} "
            f"[{app['delta_mlp_vs_app']['lower']:+.4f}, {app['delta_mlp_vs_app']['upper']:+.4f}]"
            if app
            else "—"
        )
        lines.append(
            f"| {label} | {result['rows']} | {result['baseline']['log_loss']:.4f} | "
            f"{result['mlp']['log_loss']:.4f} | {app_loss} | "
            f"{delta['delta']:+.4f} [{delta['lower']:+.4f}, {delta['upper']:+.4f}] | {app_delta} |"
        )
    markdown_path.write_text("\n".join(lines))
    print(json.dumps({sport: result["delta_log_loss_mlp_vs_baseline"] for sport, result in report.items()}))
    print(f"wrote {json_path} and {markdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
