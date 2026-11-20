"""Per-sport GBM experiment for the private sportsprd multisport v2 dataset."""

import json
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

OUT = "/kaggle/working"


def _data_dir():
    for root, _dirs, files in os.walk("/kaggle/input"):
        if "soccer.csv" in files:
            print("data dir", root, sorted(files))
            return root
    print("input tree")
    for root, dirs, files in os.walk("/kaggle/input"):
        print(root, dirs, files[:5])
    return "/kaggle/input/sportsprd-multisport-v2"


DATA = _data_dir()
FEATURES = [
    "elo_diff",
    "elo_home",
    "elo_away",
    "form5_diff",
    "form10_diff",
    "win_rate_diff",
    "rest_diff",
    "matches_diff",
    "month",
]
BOOTSTRAP = 1000


def _logit(probs):
    probs = np.clip(probs, 1e-6, 1 - 1e-6)
    return np.log(probs / (1 - probs))


def _calibration(y, probs):
    slope_model = LogisticRegression(C=1e6, solver="lbfgs")
    slope_model.fit(_logit(probs).reshape(-1, 1), y)
    return float(slope_model.coef_[0][0]), float(slope_model.intercept_[0])


def _bootstrap_delta(y, model_probs, base_probs, rng):
    deltas = []
    n = len(y)
    for _ in range(BOOTSTRAP):
        idx = rng.integers(0, n, n)
        if y[idx].min() == y[idx].max():
            continue
        deltas.append(log_loss(y[idx], model_probs[idx]) - log_loss(y[idx], base_probs[idx]))
    return float(np.percentile(deltas, 2.5)), float(np.percentile(deltas, 97.5))


def evaluate(sport):
    frame = pd.read_csv(f"{DATA}/{sport}.csv")
    train = frame[frame["split"] == "train"]
    val = frame[frame["split"] == "val"]
    test = frame[frame["split"] == "test"]
    y_train = train["target_home_win"].to_numpy()
    y_val = val["target_home_win"].to_numpy()
    y_test = test["target_home_win"].to_numpy()

    baseline_rate = float(y_train.mean())
    baseline_test = np.full(len(y_test), baseline_rate)

    elo_model = LogisticRegression(C=1.0, solver="lbfgs")
    elo_model.fit(train[["elo_diff"]], y_train)
    elo_val = elo_model.predict_proba(val[["elo_diff"]])[:, 1]
    elo_test = elo_model.predict_proba(test[["elo_diff"]])[:, 1]

    model = HistGradientBoostingClassifier(
        max_iter=300,
        learning_rate=0.05,
        max_leaf_nodes=31,
        l2_regularization=1.0,
        min_samples_leaf=40,
        random_state=42,
    )
    model.fit(train[FEATURES], y_train)
    val_probs = model.predict_proba(val[FEATURES])[:, 1]
    test_probs = model.predict_proba(test[FEATURES])[:, 1]

    slope, intercept = _calibration(y_test, test_probs)
    elo_slope, _ = _calibration(y_test, elo_test)
    lo, hi = _bootstrap_delta(y_test, test_probs, elo_test, np.random.default_rng(42))
    lo_base, hi_base = _bootstrap_delta(y_test, test_probs, baseline_test, np.random.default_rng(43))

    return {
        "sport": sport,
        "rows": {"train": len(train), "val": len(val), "test": len(test)},
        "test_home_rate": round(float(y_test.mean()), 4),
        "train_home_rate": round(baseline_rate, 4),
        "log_loss": {
            "constant": round(float(log_loss(y_test, baseline_test)), 4),
            "elo": round(float(log_loss(y_test, elo_test)), 4),
            "gbm": round(float(log_loss(y_test, test_probs)), 4),
        },
        "brier": {
            "constant": round(float(brier_score_loss(y_test, baseline_test)), 4),
            "elo": round(float(brier_score_loss(y_test, elo_test)), 4),
            "gbm": round(float(brier_score_loss(y_test, test_probs)), 4),
        },
        "auc": {
            "elo": round(float(roc_auc_score(y_test, elo_test)), 4),
            "gbm": round(float(roc_auc_score(y_test, test_probs)), 4),
        },
        "val_log_loss": {
            "elo": round(float(log_loss(y_val, elo_val)), 4),
            "gbm": round(float(log_loss(y_val, val_probs)), 4),
        },
        "calibration_slope": {"elo": round(elo_slope, 3), "gbm": round(slope, 3)},
        "calibration_intercept": round(intercept, 3),
        "gbm_minus_elo_log_loss_ci95": [round(lo, 4), round(hi, 4)],
        "gbm_minus_constant_log_loss_ci95": [round(lo_base, 4), round(hi_base, 4)],
        "test_seasons": sorted(test["season"].astype(str).unique().tolist()),
    }


def main():
    results = []
    for sport in ("soccer", "baseball", "americanfootball", "basketball", "rugby", "handball"):
        result = evaluate(sport)
        results.append(result)
        print(json.dumps(result, indent=2))

    with open(f"{OUT}/multisport_gbm_results.json", "w") as handle:
        json.dump(results, handle, indent=2)

    lines = [
        "# sportsprd multisport v2 — GBM experiment",
        "",
        "Walk-forward split; test seasons only. Lower log loss is better.",
        "",
        "| Sport | Test rows | Constant LL | Elo LL | GBM LL | GBM−Elo CI95 | GBM AUC | Elo AUC | GBM slope |",
        "|---|---:|---:|---:|---:|---|---:|---:|---:|",
    ]
    for r in results:
        ci = r["gbm_minus_elo_log_loss_ci95"]
        lines.append(
            f"| {r['sport']} | {r['rows']['test']} | {r['log_loss']['constant']} | "
            f"{r['log_loss']['elo']} | {r['log_loss']['gbm']} | [{ci[0]}, {ci[1]}] | "
            f"{r['auc']['gbm']} | {r['auc']['elo']} | {r['calibration_slope']['gbm']} |"
        )
    lines += [
        "",
        "A sport is a candidate only when the GBM−Elo confidence interval excludes",
        "zero on the negative side and the calibration slope sits in 0.8–1.2.",
    ]
    with open(f"{OUT}/multisport_gbm_results.md", "w") as handle:
        handle.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
