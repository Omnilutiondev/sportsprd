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
from app.services import model_registry  # noqa: E402
from app.services.features import HOCKEY_FEATURES, build_hockey_features  # noqa: E402
from app.services.poisson import PoissonTotalsModel  # noqa: E402

TRAIN_END = "2024-06-30"
VAL_END = "2025-12-31"
TOTAL_LINE = 6


def ece(y_true: np.ndarray, probs: np.ndarray, bins: int = 10) -> float:
    edges = np.linspace(0.0, 1.0, bins + 1)
    total = 0.0
    for i in range(bins):
        mask = (probs >= edges[i]) & (probs < edges[i + 1] if i < bins - 1 else probs <= edges[i + 1])
        if not mask.any():
            continue
        total += mask.mean() * abs(y_true[mask].mean() - probs[mask].mean())
    return float(total)


def metrics(y_true: np.ndarray, probs: np.ndarray) -> dict:
    preds = (probs >= 0.5).astype(int)
    out = {
        "n": int(len(y_true)),
        "log_loss": float(log_loss(y_true, probs, labels=[0, 1])),
        "brier": float(brier_score_loss(y_true, probs)),
        "accuracy": float(accuracy_score(y_true, preds)),
        "ece": ece(y_true, probs),
    }
    if len(set(y_true.tolist())) > 1:
        out["auc"] = float(roc_auc_score(y_true, probs))
    return out


def load_events(conn) -> list[dict]:
    rows = conn.execute(
        "SELECT id, sport, season, start_time_utc, home_team_id, away_team_id, home_score, away_score, is_final "
        "FROM events WHERE sport = 'hockey' ORDER BY start_time_utc"
    ).fetchall()
    return [dict(r) for r in rows]


def _candidates(target: str) -> dict:
    candidates = {
        "gbm": HistGradientBoostingClassifier(
            max_iter=400,
            learning_rate=0.05,
            max_leaf_nodes=15,
            min_samples_leaf=40,
            l2_regularization=1.0,
            random_state=42,
        ),
        "logistic": Pipeline(
            [
                ("scale", StandardScaler()),
                ("clf", LogisticRegression(C=0.5, max_iter=2000, solver="lbfgs")),
            ]
        ),
    }
    if target == "moneyline":
        candidates["blend"] = VotingClassifier(
            estimators=[
                (
                    "logistic",
                    Pipeline(
                        [
                            ("scale", StandardScaler()),
                            ("clf", LogisticRegression(C=0.5, max_iter=2000, solver="lbfgs")),
                        ]
                    ),
                ),
                (
                    "gbm",
                    HistGradientBoostingClassifier(
                        max_iter=400,
                        learning_rate=0.05,
                        max_leaf_nodes=15,
                        min_samples_leaf=40,
                        l2_regularization=1.0,
                        random_state=42,
                    ),
                ),
            ],
            voting="soft",
        )
    if target == "over_total":
        candidates["poisson"] = PoissonTotalsModel()
    return candidates


def fit_head(records: list[dict], target: str) -> dict:
    train = [r for r in records if r["start_time_utc"][:10] <= TRAIN_END and r[target] is not None]
    val = [r for r in records if TRAIN_END < r["start_time_utc"][:10] <= VAL_END and r[target] is not None]
    test = [r for r in records if r["start_time_utc"][:10] > VAL_END and r[target] is not None]

    def xy(rows):
        x = np.array([[r["features"][f] for f in HOCKEY_FEATURES] for r in rows], dtype=float)
        y = np.array([r[target] for r in rows], dtype=int)
        return x, y

    x_train, y_train = xy(train)
    x_val, y_val = xy(val)
    x_test, y_test = xy(test)

    best_name = None
    best_model = None
    best_loss = float("inf")
    candidates_report = {}
    for name, candidate in _candidates(target).items():
        candidate.fit(x_train, y_train)
        val_pred = candidate.predict_proba(x_val)[:, 1]
        loss = float(log_loss(y_val, val_pred, labels=[0, 1]))
        candidates_report[name] = {"validation_log_loss": round(loss, 5)}
        if loss < best_loss:
            best_loss = loss
            best_name = name
            best_model = candidate

    val_raw = best_model.predict_proba(x_val)[:, 1]
    calibrator = IsotonicRegression(out_of_bounds="clip")
    calibrator.fit(val_raw, y_val)

    test_raw = best_model.predict_proba(x_test)[:, 1]
    test_cal = np.clip(calibrator.predict(test_raw), 0.02, 0.98)

    result = {
        "model": best_model,
        "calibrator": calibrator,
        "features": HOCKEY_FEATURES,
        "selected": best_name,
        "candidates": candidates_report,
        "metrics": {
            "train": metrics(y_train, best_model.predict_proba(x_train)[:, 1]),
            "validation_uncalibrated": metrics(y_val, val_raw),
            "validation_calibrated": metrics(y_val, np.clip(calibrator.predict(val_raw), 0.02, 0.98)),
            "test_calibrated": metrics(y_test, test_cal),
        },
        "splits": {"train_end": TRAIN_END, "val_end": VAL_END, "n_train": len(train), "n_val": len(val), "n_test": len(test)},
    }

    base_val = float(log_loss(y_val, np.full_like(val_raw, float(y_train.mean())), labels=[0, 1]))
    model_val = float(result["metrics"]["validation_calibrated"]["log_loss"])
    result["gate"] = {
        "model_val_log_loss": round(model_val, 5),
        "base_val_log_loss": round(base_val, 5),
        "pass": model_val < base_val - 0.005,
    }

    if target == "home_win":
        result["baselines"] = {
            "base_rate": metrics(y_test, np.full_like(test_cal, float(y_train.mean()))),
            "elo_favorite": metrics(
                y_test,
                np.clip(
                    np.array([1 / (1 + 10 ** (-(r["features"]["elo_diff"] + 60) / 400)) for r in test]),
                    0.02,
                    0.98,
                ),
            ),
        }
    else:
        base = float(y_train.mean())
        result["baselines"] = {"base_rate": metrics(y_test, np.full_like(test_cal, base))}
        result["base_rate"] = base
    result["metrics"]["baselines"] = result["baselines"]

    # Production artifact: refit on every completed game, including the holdout.
    # Reported metrics stay walk-forward; the deployed model uses all available data.
    all_rows = train + val + test
    x_all, y_all = xy(all_rows)
    try:
        final_model = clone(best_model)
    except TypeError:
        final_model = type(best_model)()
    final_model.fit(x_all, y_all)
    result["model"] = final_model
    result["train_end"] = max(r["start_time_utc"][:10] for r in all_rows)
    return result


def decide_status(conn, market: str, payload: dict, force: bool = False) -> str:
    if not payload["gate"]["pass"]:
        return "shadow"
    if market == "totals":
        check = model_registry.totals_gate(payload["metrics"]["test_calibrated"])
        if not check["pass"]:
            return "shadow"
    return model_registry.choose_status(
        conn,
        sport="hockey",
        market=market,
        validation_log_loss=payload["metrics"]["validation_calibrated"]["log_loss"],
        train_end=payload.get("train_end", TRAIN_END),
        force=force,
    )


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--promote", action="store_true", help="promote a passing challenger to active")
    args = parser.parse_args()

    db.init_db()
    conn = db.connect()
    try:
        events = load_events(conn)
        records = build_hockey_features(events)
        final_records = [r for r in records if r["is_final"]]
        print(f"events={len(records)} finals={len(final_records)}")

        artifacts = model_registry.artifact_dir()
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M")

        moneyline = fit_head(final_records, "home_win")
        totals_records = [dict(r, over_total=int(r["total_goals"] >= TOTAL_LINE)) for r in final_records]
        totals = fit_head(totals_records, "over_total")

        for market, payload in (("moneyline", moneyline), ("totals", totals)):
            version = f"hockey-{market}-{stamp}"
            path = artifacts / f"{version}.joblib"
            joblib.dump({k: v for k, v in payload.items() if k != "metrics"}, path)
            card = settings.reports_dir / f"model_card_hockey_{market}.md"
            card.write_text(
                "\n".join(
                    [
                        f"# Model card — hockey {market}",
                        "",
                        f"Version date: {stamp}",
                        f"Target: {'home win' if market == 'moneyline' else f'total goals >= {TOTAL_LINE}'}",
                        f"Selected estimator: {payload['selected']}",
                        f"Training window: through {payload.get('train_end', TRAIN_END)} (walk-forward evaluation from {TRAIN_END})",
                        f"Validation window: {TRAIN_END} to {VAL_END}",
                        "Calibration: isotonic, fitted on validation only",
                        "",
                        "## Candidate selection (validation log loss)",
                        "```json",
                        json.dumps(payload["candidates"], indent=2),
                        "```",
                        "",
                        "## Held-out metrics",
                        "```json",
                        json.dumps(payload["metrics"], indent=2),
                        "```",
                        "",
                        "## Intended use",
                        "Statistical estimates for display. Not betting advice. No odds are used as inputs.",
                        "Trained on NHL public API data.",
                        "",
                    ]
                )
            )
            status = decide_status(conn, market, payload, force=args.promote)
            model_registry.register(
                conn,
                version=version,
                sport="hockey",
                market=market,
                artifact=path,
                metrics=payload["metrics"],
                train_start="2017-09-01",
                train_end=payload.get("train_end", TRAIN_END),
                card=card,
                status=status,
            )
            print(market, status, payload["selected"], json.dumps(payload["gate"]))
            print(market, "test", json.dumps(payload["metrics"]["test_calibrated"]))
            print(market, "baselines", json.dumps(payload["baselines"]))

        (settings.reports_dir / "hockey_metrics.json").write_text(
            json.dumps(
                {
                    "moneyline": moneyline["metrics"],
                    "moneyline_baselines": moneyline["baselines"],
                    "moneyline_selected": moneyline["selected"],
                    "moneyline_gate": moneyline["gate"],
                    "totals": totals["metrics"],
                    "totals_baselines": totals["baselines"],
                    "totals_selected": totals["selected"],
                    "totals_gate": totals["gate"],
                    "total_line": TOTAL_LINE,
                },
                indent=2,
            )
        )
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
