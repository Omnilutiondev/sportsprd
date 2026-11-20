from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
from sklearn.base import clone
from sklearn.ensemble import HistGradientBoostingClassifier, VotingClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.config import settings  # noqa: E402
from app.services import calibration, model_registry, sport_profile, training  # noqa: E402
from app.services.features import (  # noqa: E402
    TEAM_ADVANCED_FEATURES,
    TEAM_FEATURES,
    build_team_features,
)

SPORT_LABEL = {"volleyball": "NCAA women's volleyball", "esports": "Dota 2"}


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
    parser = argparse.ArgumentParser()
    parser.add_argument("--sport", required=True, choices=sorted(SPORT_LABEL))
    parser.add_argument("--title", help="restrict to one esports title and do not touch the live model")
    parser.add_argument("--research", action="store_true", help="write metrics only; never register")
    parser.add_argument("--advanced", action="store_true", help="research-only advanced feature set")
    parser.add_argument("--calibration-mode", choices=["legacy", "oof"])
    parser.add_argument("--calibration-method", choices=["isotonic", "platt", "beta"])
    parser.add_argument("--promote", action="store_true")
    args = parser.parse_args()
    if (args.advanced or args.calibration_mode or args.calibration_method) and not args.research:
        parser.error("research overrides require --research")
    sport = args.sport

    db.init_db()
    conn = db.connect()
    try:
        events = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM events WHERE sport = ? ORDER BY start_time_utc", (sport,)
            ).fetchall()
        ]
        titles = [args.title] if args.title else sport_profile.model_titles(sport)
        model_title = args.title or (titles[0] if len(titles) == 1 else None)
        if titles:
            events = [e for e in events if (e.get("title") or "") in titles]
        structure = sport_profile.model_structure(sport)
        if args.advanced:
            structure["features"] = "advanced"
        feature_names = (
            TEAM_ADVANCED_FEATURES if structure["features"] == "advanced" else TEAM_FEATURES
        )
        records = [
            r
            for r in build_team_features(
                events, sport, include_advanced=structure["features"] == "advanced"
            )
            if r["home_win"] is not None
            and r["features"]["home_cold"] == 0
            and r["features"]["away_cold"] == 0
        ]
        minimum_rows = 200 if args.research else 400
        if len(records) < minimum_rows:
            print(json.dumps({"sport": sport, "title": args.title, "error": f"only {len(records)} usable rows"}))
            return 1

        days = sorted({r["start_time_utc"][:10] for r in records})
        train_end = days[max(0, int(len(days) * 0.65) - 1)]
        val_end = days[max(1, int(len(days) * 0.82) - 1)]
        train = [r for r in records if r["start_time_utc"][:10] <= train_end]
        val = [r for r in records if train_end < r["start_time_utc"][:10] <= val_end]
        test = [r for r in records if r["start_time_utc"][:10] > val_end]
        if min(len(train), len(val), len(test)) < (40 if args.research else 100):
            print(json.dumps({"sport": sport, "error": "splits too small", "n": [len(train), len(val), len(test)]}))
            return 1

        def xy(rows):
            return (
                np.array([[r["features"][f] for f in feature_names] for r in rows], dtype=float),
                np.array([r["home_win"] for r in rows], dtype=int),
            )

        x_train, y_train = xy(train)
        x_val, y_val = xy(val)
        x_test, y_test = xy(test)
        train_weights = (
            training.time_decay_weights(
                [r["start_time_utc"] for r in train], structure["half_life_days"]
            )
            if structure["time_decay"]
            else None
        )
        print(f"{sport} train={len(train)} val={len(val)} test={len(test)} train_end={train_end} val_end={val_end}")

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
            if train_weights is None:
                candidate.fit(x_train, y_train)
            else:
                training.fit_with_weights(candidate, x_train, y_train, train_weights)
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

        calibration_config = sport_profile.calibration_config(sport)
        if args.calibration_mode:
            calibration_config["mode"] = args.calibration_mode
        if args.calibration_method:
            calibration_config["method"] = args.calibration_method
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
                    val_end,
                    calibration_config["method"],
                )
                dev_model = clone(best_model).fit(x_dev, y_dev)
                oof_test_cal = dev_calibrator.predict(dev_model.predict_proba(x_test)[:, 1])
                oof_test_metrics = metrics(y_test, oof_test_cal)
                calibration_used = f"oof_{calibration_config['method']}"
            except (TypeError, ValueError) as exc:
                print(f"{sport} calibration fallback: {exc}")
                served_calibrator = calibrator

        try:
            final_model = clone(best_model)
        except TypeError:
            final_model = type(best_model)()
        if structure["time_decay"]:
            all_weights = training.time_decay_weights(
                [r["start_time_utc"] for r in all_rows], structure["half_life_days"]
            )
            training.fit_with_weights(final_model, x_all, y_all, all_weights)
        else:
            final_model.fit(x_all, y_all)
        train_through = max(r["start_time_utc"][:10] for r in all_rows)

        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M")
        title_slug = "".join(ch for ch in (model_title or "").lower() if ch.isalnum())
        suffix = f"-{title_slug}" if title_slug else ""
        version = f"{sport}-moneyline{suffix}-{stamp}"
        path = model_registry.artifact_dir() / f"{version}.joblib"
        joblib.dump({"model": final_model, "calibrator": served_calibrator, "features": feature_names}, path)

        metrics_all = {
            "train": metrics(y_train, best_model.predict_proba(x_train)[:, 1]),
            "validation_calibrated": metrics(y_val, np.clip(calibrator.predict(val_raw), 0.02, 0.98)),
            "test_calibrated": metrics(y_test, test_cal),
            "test_oof_calibrated": oof_test_metrics,
            "calibration": {"mode": calibration_used, "method": calibration_config["method"]},
            "model_structure": structure,
            "baselines": {"base_rate": metrics(y_test, np.full(len(y_test), float(y_train.mean())))},
        }
        if oof_test_metrics is not None:
            gate["oof_test_log_loss"] = oof_test_metrics["log_loss"]
        card = settings.reports_dir / f"model_card_{sport}{suffix}.md"
        card.write_text(
            "\n".join(
                [
                    f"# Model card — {SPORT_LABEL[sport]} moneyline",
                    "",
                    f"Selected estimator: {best_name}",
                    f"Training window: through {train_through} (walk-forward evaluation from {train_end})",
                    f"Validation window: {train_end} to {val_end}",
                    f"Served calibration: {calibration_used} ({calibration_config['method']})",
                    f"Model structure: {structure['features']} features; "
                    f"time decay {structure['time_decay']} (half-life {structure['half_life_days']} days)",
                    "Features: causal Elo, form, rest, matches played."
                    + (
                        " Advanced schedule density, streak and margin volatility."
                        if structure["features"] == "advanced"
                        else ""
                    )
                    + " No prices.",
                    "Cold-start teams (fewer than 5 prior matches) are excluded.",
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
                    "Not betting advice.",
                    "",
                ]
            )
        )

        if args.research:
            payload = {
                "mode": "research",
                "sport": sport,
                "title": args.title,
                "selected": best_name,
                "gate": gate,
                "n": {"train": len(train), "val": len(val), "test": len(test)},
                "test": metrics_all["test_calibrated"],
                "test_oof": metrics_all["test_oof_calibrated"],
                "baselines": metrics_all["baselines"],
            }
            (settings.reports_dir / f"research_{sport}{suffix}.json").write_text(
                json.dumps(payload, indent=2, sort_keys=True) + "\n"
            )
            print(json.dumps(payload))
            return 0

        status = (
            model_registry.choose_status(
                conn,
                sport=sport,
                market="moneyline",
                validation_log_loss=model_val,
                train_end=train_through,
                force=args.promote,
                title=model_title,
            )
            if gate["pass"]
            else "shadow"
        )
        model_registry.register(
            conn,
            version=version,
            sport=sport,
            market="moneyline",
            artifact=path,
            metrics=metrics_all,
            train_start=min(r["start_time_utc"][:10] for r in all_rows),
            train_end=train_through,
            card=card,
            status=status,
            title=model_title,
        )
        print(json.dumps({"status": status, "selected": best_name, "gate": gate, "test": metrics_all["test_calibrated"]}))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
