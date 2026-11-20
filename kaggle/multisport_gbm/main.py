"""Calibrated per-sport experiment for the private sportsprd multisport v2 dataset.

Mirrors the build's process: causal features, logistic-vs-GBM selection on
validation, calibration fitted on validation, and an untouched test season.
"""

import json
import os

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.base import clone
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.ensemble import VotingClassifier

OUT = os.environ.get("SPORTSPRD_OUT", "/kaggle/working")
BOOTSTRAP = 1000
META = {
    "event_id", "sport", "league", "country", "date", "season",
    "home_team_id", "away_team_id", "home_team", "away_team",
    "home_score", "away_score", "target_home_win", "target_result", "split",
}


def _data_dir():
    for root, _dirs, files in os.walk("/kaggle/input"):
        if "soccer.csv" in files:
            print("data dir", root, sorted(files))
            return root
    return "/kaggle/input/sportsprd-multisport-v2"


DATA = os.environ.get("SPORTSPRD_DATA") or _data_dir()


def _clip(p):
    return np.clip(np.asarray(p, dtype=float), 1e-6, 1 - 1e-6)


def _logit(p):
    p = _clip(p)
    return np.log(p / (1 - p))


def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.asarray(z, dtype=float)))


def _beta_features(p):
    p = _clip(p)
    return np.column_stack([np.log(p), -np.log1p(-p)])


def _beta_loss(theta, features, target):
    p = _sigmoid(features @ theta[:2] + theta[2])
    return float(-np.mean(target * np.log(p) + (1 - target) * np.log(1 - p)) + 1e-6 * np.sum(theta[:2] ** 2))


class Calibrator:
    def __init__(self, method, estimator=None, theta=None, constant=None):
        self.method = method
        self.estimator = estimator
        self.theta = theta
        self.constant = constant

    def predict(self, p):
        raw = _clip(p)
        if self.method == "constant":
            return np.full(len(raw), float(self.constant))
        if self.method == "isotonic":
            return np.clip(self.estimator.predict(raw), 1e-4, 1 - 1e-4)
        if self.method == "platt":
            return _sigmoid(self.estimator.decision_function(_logit(raw).reshape(-1, 1)))
        if self.method == "beta":
            return _sigmoid(_beta_features(raw) @ self.theta[:2] + self.theta[2])
        raise ValueError(self.method)


def fit_calibrator(p, y, method):
    raw, target = _clip(p), np.asarray(y, dtype=int)
    if len(np.unique(target)) < 2:
        return Calibrator("constant", constant=float(target.mean()))
    if method == "isotonic":
        est = IsotonicRegression(out_of_bounds="clip").fit(raw, target)
        return Calibrator("isotonic", estimator=est)
    if method == "platt":
        est = LogisticRegression(C=1e6, solver="lbfgs", max_iter=1000)
        est.fit(_logit(raw).reshape(-1, 1), target)
        return Calibrator("platt", estimator=est)
    result = minimize(
        _beta_loss, np.array([1.0, 1.0, 0.0]),
        args=(_beta_features(raw), target), method="L-BFGS-B",
        bounds=[(0.0, None), (0.0, None), (None, None)],
    )
    if not result.success or not np.all(np.isfinite(result.x)):
        return fit_calibrator(p, y, "platt")
    return Calibrator("beta", theta=np.asarray(result.x, dtype=float))


def _ece(y, p, bins=10):
    edges = np.linspace(0.0, 1.0, bins + 1)
    total = 0.0
    for i in range(bins):
        mask = (p >= edges[i]) & (p < edges[i + 1] if i < bins - 1 else p <= edges[i + 1])
        if mask.any():
            total += mask.mean() * abs(float(y[mask].mean()) - float(p[mask].mean()))
    return float(total)


def _score(y, p):
    p = _clip(p)
    logits = _logit(p)
    slope = intercept = None
    if len(set(y)) > 1:
        fit = LogisticRegression(C=1e6, solver="lbfgs")
        fit.fit(logits.reshape(-1, 1), y)
        slope, intercept = float(fit.coef_[0][0]), float(fit.intercept_[0])
    return {
        "n": int(len(y)),
        "log_loss": round(float(log_loss(y, p)), 4),
        "brier": round(float(brier_score_loss(y, p)), 4),
        "auc": round(float(roc_auc_score(y, p)), 4) if len(set(y)) > 1 else None,
        "accuracy": round(float(accuracy_score(y, (p >= 0.5).astype(int))), 4),
        "calibration_slope": round(slope, 3) if slope is not None else None,
        "calibration_intercept": round(intercept, 3) if intercept is not None else None,
        "ece": round(_ece(y, p), 4),
    }


def _bootstrap_delta(y, candidate, baseline, seed=42):
    rng = np.random.default_rng(seed)
    deltas = []
    n = len(y)
    for _ in range(BOOTSTRAP):
        idx = rng.integers(0, n, n)
        if y[idx].min() == y[idx].max():
            continue
        deltas.append(log_loss(y[idx], candidate[idx]) - log_loss(y[idx], baseline[idx]))
    return [round(float(np.percentile(deltas, 2.5)), 4), round(float(np.percentile(deltas, 97.5)), 4)]


def _features(frame):
    selected = []
    for column in frame.columns:
        if column in META or not pd.api.types.is_numeric_dtype(frame[column]):
            continue
        if frame[column].notna().mean() < 0.2 or frame[column].nunique(dropna=True) < 2:
            continue
        selected.append(column)
    return selected


def _expanding_oof(model_factory, x, y, folds=5):
    n = len(y)
    bounds = np.linspace(0, n, folds + 1, dtype=int)
    oof = np.full(n, np.nan)
    for index in range(1, folds):
        start, end = int(bounds[index]), int(bounds[index + 1])
        if start < 100 or end <= start:
            continue
        model = model_factory()
        model.fit(x.iloc[:start], y[:start])
        oof[start:end] = model.predict_proba(x.iloc[start:end])[:, 1]
    mask = np.isfinite(oof)
    return oof[mask], y[mask], mask


def _best_threshold(y, p):
    best_t, best_acc = 0.5, -1.0
    for threshold in np.linspace(0.3, 0.7, 81):
        acc = float(np.mean((p >= threshold).astype(int) == y))
        if acc > best_acc:
            best_t, best_acc = float(threshold), acc
    return best_t, best_acc


def evaluate(sport):
    frame = pd.read_csv(f"{DATA}/{sport}.csv")
    train = frame[frame["split"] == "train"]
    val = frame[frame["split"] == "val"]
    test = frame[frame["split"] == "test"]
    features = _features(frame)
    y_train = train["target_home_win"].to_numpy()
    y_val = val["target_home_win"].to_numpy()
    y_test = test["target_home_win"].to_numpy()

    candidates = {
        "logistic": Pipeline([
            ("impute", SimpleImputer(strategy="median")),
            ("scale", StandardScaler()),
            ("clf", LogisticRegression(C=0.5, max_iter=2000)),
        ]),
        "gbm": HistGradientBoostingClassifier(
            max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
            min_samples_leaf=40, random_state=42,
        ),
        "blend": VotingClassifier(
            estimators=[
                ("logistic", Pipeline([
                    ("impute", SimpleImputer(strategy="median")),
                    ("scale", StandardScaler()),
                    ("clf", LogisticRegression(C=0.5, max_iter=2000)),
                ])),
                ("gbm", HistGradientBoostingClassifier(
                    max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                    min_samples_leaf=40, random_state=42,
                )),
            ],
            voting="soft",
        ),
    }
    selected, model, best_loss = None, None, float("inf")
    val_scores = {}
    for name, candidate in candidates.items():
        candidate.fit(train[features], y_train)
        loss = float(log_loss(y_val, candidate.predict_proba(val[features])[:, 1]))
        val_scores[name] = round(loss, 4)
        if loss < best_loss:
            selected, model, best_loss = name, candidate, loss

    val_raw = model.predict_proba(val[features])[:, 1]
    x_dev = pd.concat([train[features], val[features]], ignore_index=True)
    y_dev = np.concatenate([y_train, y_val])
    oof_raw, oof_y, _mask = _expanding_oof(lambda: clone(model), x_dev, y_dev)
    cut = max(30, int(len(oof_raw) * 0.6))
    if len(oof_raw) - cut >= 20:
        fit_idx = np.arange(cut)
        check_idx = np.arange(cut, len(oof_raw))
    else:
        fit_idx = check_idx = np.arange(len(oof_raw))
    best_method, best_cal_loss = "platt", float("inf")
    for method in ("isotonic", "platt", "beta"):
        candidate = fit_calibrator(oof_raw[fit_idx], oof_y[fit_idx], method)
        loss = float(log_loss(oof_y[check_idx], candidate.predict(oof_raw[check_idx])))
        if loss < best_cal_loss:
            best_method, best_cal_loss = method, loss
    calibrator = fit_calibrator(oof_raw, oof_y, best_method)

    dev_model = clone(model).fit(x_dev, y_dev)
    test_raw = dev_model.predict_proba(test[features])[:, 1]
    test_cal = calibrator.predict(test_raw)
    threshold, val_acc = _best_threshold(y_val, calibrator.predict(val_raw))
    test_acc_tuned = float(np.mean((test_cal >= threshold).astype(int) == y_test))

    elo = LogisticRegression(C=1.0, solver="lbfgs")
    elo.fit(train[["elo_diff"]], y_train)
    elo_test = elo.predict_proba(test[["elo_diff"]])[:, 1]

    return {
        "sport": sport,
        "rows": {"train": len(train), "val": len(val), "test": len(test)},
        "features": features,
        "selected_model": selected,
        "validation_log_loss": val_scores,
        "calibration": {"method": best_method, "validation_log_loss": round(best_cal_loss, 4)},
        "test_raw": _score(y_test, test_raw),
        "test_calibrated": _score(y_test, test_cal),
        "elo": _score(y_test, elo_test),
        "threshold": {"value": round(threshold, 3), "validation_accuracy": round(val_acc, 4), "test_accuracy": round(test_acc_tuned, 4)},
        "calibrated_minus_elo_ci95": _bootstrap_delta(y_test, test_cal, elo_test),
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
        "# sportsprd multisport v2 — calibrated experiment",
        "",
        "Walk-forward split; test seasons only. Calibration fitted on expanding out-of-fold train+validation predictions.",
        "",
        "| Sport | Model | Cal | Features | Test LL | Elo LL | Δ CI95 | Brier | Acc@0.5 | Acc@T | T | Slope |",
        "|---|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        ci = r["calibrated_minus_elo_ci95"]
        lines.append(
            f"| {r['sport']} | {r['selected_model']} | {r['calibration']['method']} | "
            f"{len(r['features'])} | {r['test_calibrated']['log_loss']} | {r['elo']['log_loss']} | "
            f"[{ci[0]}, {ci[1]}] | {r['test_calibrated']['brier']} | "
            f"{r['test_calibrated']['accuracy']} | {r['threshold']['test_accuracy']} | "
            f"{r['threshold']['value']} | {r['test_calibrated']['calibration_slope']} |"
        )
    lines += [
        "",
        "Acc@0.5 uses the natural threshold; Acc@T uses the threshold tuned on validation.",
    ]
    with open(f"{OUT}/multisport_gbm_results.md", "w") as handle:
        handle.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
