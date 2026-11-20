from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, VotingClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.base import clone
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.config import settings  # noqa: E402
from app.services import calibration, model_registry, sport_profile  # noqa: E402
from app.services.features import TENNIS_FEATURES, build_tennis_features  # noqa: E402

TRAIN_END = "2024-12-31"
VAL_END = "2025-12-31"


def ece(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    edges = np.linspace(0.0, 1.0, bins + 1)
    total = 0.0
    for i in range(bins):
        mask = (p >= edges[i]) & (p < edges[i + 1] if i < bins - 1 else p <= edges[i + 1])
        if not mask.any():
            continue
        total += mask.mean() * abs(y[mask].mean() - p[mask].mean())
    return float(total)


def metrics(y: np.ndarray, p: np.ndarray) -> dict:
    out = {
        "n": int(len(y)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "brier": float(brier_score_loss(y, p)),
        "accuracy": float(accuracy_score(y, (p >= 0.5).astype(int))),
        "ece": ece(y, p),
    }
    if len(set(y.tolist())) > 1:
        out["auc"] = float(roc_auc_score(y, p))
    return out


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--promote", action="store_true")
    args = parser.parse_args()

    db.init_db()
    conn = db.connect()
    try:
        events = [
            dict(r)
            for r in conn.execute(
                "SELECT e.id, e.sport, e.league, e.start_time_utc, e.home_team_id, e.away_team_id, "
                "e.home_score, e.away_score, e.is_final, th.hand AS home_hand, ta.hand AS away_hand "
                "FROM events e "
                "LEFT JOIN teams th ON th.id = e.home_team_id "
                "LEFT JOIN teams ta ON ta.id = e.away_team_id "
                "WHERE e.sport = 'tennis' AND e.source != 'the-odds-api' ORDER BY e.start_time_utc"
            ).fetchall()
        ]
        records = [
            r
            for r in build_tennis_features(events)
            if r["is_final"]
            and r["home_win"] is not None
            and r["features"]["home_cold"] == 0
            and r["features"]["away_cold"] == 0
        ]

        train = [r for r in records if r["start_time_utc"][:10] <= TRAIN_END]
        val = [r for r in records if TRAIN_END < r["start_time_utc"][:10] <= VAL_END]
        test = [r for r in records if r["start_time_utc"][:10] > VAL_END]

        def xy(rows):
            return (
                np.array([[r["features"][f] for f in TENNIS_FEATURES] for r in rows], dtype=float),
                np.array([r["home_win"] for r in rows], dtype=int),
            )

        x_train, y_train = xy(train)
        x_val, y_val = xy(val)
        x_test, y_test = xy(test)
        print(f"train={len(train)} val={len(val)} test={len(test)}")

        candidates = {
            "gbm": HistGradientBoostingClassifier(
                max_iter=300, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=40, random_state=42
            ),
            "logistic": Pipeline(
                [("scale", StandardScaler()), ("clf", LogisticRegression(C=0.5, max_iter=2000))]
            ),
            "blend": VotingClassifier(
                estimators=[
                    (
                        "logistic",
                        Pipeline(
                            [("scale", StandardScaler()), ("clf", LogisticRegression(C=0.5, max_iter=2000))]
                        ),
                    ),
                    (
                        "gbm",
                        HistGradientBoostingClassifier(
                            max_iter=300,
                            learning_rate=0.05,
                            max_leaf_nodes=15,
                            min_samples_leaf=40,
                            random_state=42,
                        ),
                    ),
                ],
                voting="soft",
            ),
        }
        best_name, best_model, best_loss, report = None, None, float("inf"), {}
        for name, candidate in candidates.items():
            candidate.fit(x_train, y_train)
            loss = float(log_loss(y_val, candidate.predict_proba(x_val)[:, 1], labels=[0, 1]))
            report[name] = {"validation_log_loss": round(loss, 5)}
            if loss < best_loss:
                best_name, best_model, best_loss = name, candidate, loss

        val_raw = best_model.predict_proba(x_val)[:, 1]
        calibrator = IsotonicRegression(out_of_bounds="clip")
        calibrator.fit(val_raw, y_val)

        test_raw = best_model.predict_proba(x_test)[:, 1]
        test_cal = np.clip(calibrator.predict(test_raw), 0.02, 0.98)

        base_val = float(log_loss(y_val, np.full(len(y_val), float(y_train.mean())), labels=[0, 1]))
        model_val = float(log_loss(y_val, np.clip(calibrator.predict(val_raw), 0.02, 0.98), labels=[0, 1]))
        gate = {
            "model_val_log_loss": round(model_val, 5),
            "base_val_log_loss": round(base_val, 5),
            "pass": model_val < base_val - 0.005,
        }

        all_rows = train + val + test
        x_all, y_all = xy(all_rows)
        dates = [row["start_time_utc"][:10] for row in all_rows]
        x_dev = np.vstack([x_train, x_val])
        y_dev = np.concatenate([y_train, y_val])

        calibration_config = sport_profile.calibration_config("tennis")
        served_calibrator = calibrator
        calibration_used = "legacy"
        oof_test_metrics = None
        if calibration_config["mode"] == "oof":
            try:
                dev_calibrator, served_calibrator = calibration.fit_oof_pair(
                    lambda: clone(best_model),
                    x_all,
                    y_all,
                    dates,
                    VAL_END,
                    calibration_config["method"],
                )
                dev_model = clone(best_model).fit(x_dev, y_dev)
                oof_test_cal = dev_calibrator.predict(dev_model.predict_proba(x_test)[:, 1])
                oof_test_metrics = metrics(y_test, oof_test_cal)
                calibration_used = f"oof_{calibration_config['method']}"
            except (TypeError, ValueError) as exc:
                print(f"tennis calibration fallback: {exc}")
                served_calibrator = calibrator

        try:
            final_model = clone(best_model)
        except TypeError:
            final_model = type(best_model)()
        final_model.fit(x_all, y_all)
        train_end = max(r["start_time_utc"][:10] for r in all_rows)

        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M")
        version = f"tennis-moneyline-{stamp}"
        path = model_registry.artifact_dir() / f"{version}.joblib"
        joblib.dump({"model": final_model, "calibrator": served_calibrator, "features": TENNIS_FEATURES}, path)

        metrics_all = {
            "train": metrics(y_train, best_model.predict_proba(x_train)[:, 1]),
            "validation_calibrated": metrics(y_val, np.clip(calibrator.predict(val_raw), 0.02, 0.98)),
            "test_calibrated": metrics(y_test, test_cal),
            "test_oof_calibrated": oof_test_metrics,
            "calibration": {"mode": calibration_used, "method": calibration_config["method"]},
            "baselines": {"base_rate": metrics(y_test, np.full(len(y_test), float(y_train.mean())))},
        }
        if oof_test_metrics is not None:
            gate["oof_test_log_loss"] = oof_test_metrics["log_loss"]
        card = settings.reports_dir / "model_card_tennis_live.md"
        card.write_text(
            "\n".join(
                [
                    "# Model card — tennis moneyline (live)",
                    "",
                    f"Selected estimator: {best_name}",
                    f"Training window: through {train_end} (walk-forward evaluation from {TRAIN_END})",
                    f"Validation window: {TRAIN_END} to {VAL_END}",
                    f"Served calibration: {calibration_used} ({calibration_config['method']})",
                    "Features: causal Elo, form, matches, rest, tour. No odds inputs.",
                    "",
                    "## Gate",
                    "```json",
                    json.dumps(gate, indent=2),
                    "```",
                    "",
                    "## Metrics",
                    "```json",
                    json.dumps(metrics_all, indent=2),
                    "```",
                    "",
                    "Not betting advice. No odds are used as inputs.",
                    "",
                ]
            )
        )

        status = (
            model_registry.choose_status(
                conn,
                sport="tennis",
                market="moneyline",
                validation_log_loss=model_val,
                train_end=train_end,
                force=args.promote,
            )
            if gate["pass"]
            else "shadow"
        )
        model_registry.register(
            conn,
            version=version,
            sport="tennis",
            market="moneyline",
            artifact=path,
            metrics=metrics_all,
            train_start="2020-01-06",
            train_end=train_end,
            card=card,
            status=status,
        )
        print(json.dumps({"status": status, "selected": best_name, "gate": gate, "test": metrics_all["test_calibrated"]}))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
