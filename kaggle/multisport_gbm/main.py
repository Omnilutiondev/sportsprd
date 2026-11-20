"""Calibrated per-sport experiment for the private sportsprd multisport v3 dataset.

Mirrors the build's process: causal features, logistic-vs-GBM selection on
validation, calibration fitted on out-of-fold predictions, an untouched test
season, a lean-influence layer, and a recurring pre-game anomaly block.
"""

import json
import os

import numpy as np
import pandas as pd
from scipy.optimize import minimize, minimize_scalar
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


def _slope_coefficient(p, y):
    if len(set(y)) < 2:
        return None
    fit = LogisticRegression(C=1e6, solver="lbfgs")
    fit.fit(_logit(p).reshape(-1, 1), y)
    return float(fit.coef_[0][0])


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


LEAN_FACTORS = [
    ("elo_diff", 1), ("form5_diff", 1), ("form10_diff", 1), ("win_rate_diff", 1),
    ("margin_diff", 1), ("rest_diff", 1),
    ("games_last_7_diff", -1), ("games_last_14_diff", -1),
]


def _lean(frame, reference):
    """Transparent factor vote: higher score means the home side looks better."""
    columns = {}
    for name, sign in LEAN_FACTORS:
        if name not in frame.columns:
            continue
        mean = reference[name].mean()
        spread = reference[name].std()
        if not np.isfinite(spread) or spread == 0:
            continue
        columns[name] = ((frame[name] - mean) / spread) * sign
    if not columns:
        return np.full(len(frame), 0.5), np.zeros(len(frame)), np.zeros(len(frame))
    matrix = pd.DataFrame(columns)
    coverage = matrix.notna().mean(axis=1).to_numpy()
    score = matrix.mean(axis=1, skipna=True).fillna(0.0).to_numpy()
    return _sigmoid(0.5 * score), coverage, score


def _lean_experiment(train, val, test, y_val, y_test, val_cal, test_cal):
    val_lean, val_cov, val_score = _lean(val, train)
    test_lean, test_cov, test_score = _lean(test, train)

    weights = np.linspace(0.0, 0.6, 13)
    losses = [float(log_loss(y_val, (1 - w) * val_cal + w * val_lean)) for w in weights]
    weight = float(weights[int(np.argmin(losses))])
    test_blend = (1 - weight) * test_cal + weight * test_lean

    def scaled(p, score, coverage, lam):
        agree = np.sign(p - 0.5) == np.sign(score)
        strength = np.abs(np.tanh(score / 2.0))
        factor = 1 + lam * coverage * strength * np.where(agree, 1.0, -0.5)
        return _sigmoid(_logit(p) * factor)

    lambdas = np.linspace(0.0, 0.5, 11)
    scale_losses = [
        float(log_loss(y_val, scaled(val_cal, val_score, val_cov, lam)))
        for lam in lambdas
    ]
    lam = float(lambdas[int(np.argmin(scale_losses))])
    test_scaled = scaled(test_cal, test_score, test_cov, lam)

    options = {
        "blend": (float(losses[int(np.argmin(losses))]), test_blend),
        "agreement_scale": (float(scale_losses[int(np.argmin(scale_losses))]), test_scaled),
    }
    selected = min(options, key=lambda name: options[name][0])
    return {
        "factors": [name for name, _ in LEAN_FACTORS if name in val.columns],
        "coverage": round(float(np.mean(test_cov)), 4),
        "agreement": round(float(np.mean(np.sign(test_cal - 0.5) == np.sign(test_score))), 4),
        "blend": {
            "weight": round(weight, 2),
            "validation_log_loss": round(float(options["blend"][0]), 4),
            "test": _score(y_test, test_blend),
            "delta_ci95": _bootstrap_delta(y_test, test_blend, test_cal),
        },
        "agreement_scale": {
            "lambda": round(lam, 2),
            "validation_log_loss": round(float(options["agreement_scale"][0]), 4),
            "test": _score(y_test, test_scaled),
            "delta_ci95": _bootstrap_delta(y_test, test_scaled, test_cal),
        },
        "selected": selected,
        "selected_test": _score(y_test, options[selected][1]),
        "selected_delta_ci95": _bootstrap_delta(y_test, options[selected][1], test_cal),
    }


def _cold_experiment(val, test, y_val, y_test, val_cal, test_cal):
    cold_val = ((val["home_cold"] == 1) | (val["away_cold"] == 1)).to_numpy()
    cold_test = ((test["home_cold"] == 1) | (test["away_cold"] == 1)).to_numpy()
    if cold_val.sum() < 50 or cold_test.sum() < 50:
        return None
    factors = np.linspace(0.0, 1.0, 11)
    losses = [
        float(log_loss(y_val[cold_val], 0.5 + (val_cal[cold_val] - 0.5) * f))
        for f in factors
    ]
    factor = float(factors[int(np.argmin(losses))])
    adjusted = test_cal.copy()
    adjusted[cold_test] = 0.5 + (adjusted[cold_test] - 0.5) * factor
    return {
        "cold_val": int(cold_val.sum()),
        "cold_test": int(cold_test.sum()),
        "shrink": round(factor, 2),
        "cold_before": _score(y_test[cold_test], test_cal[cold_test]),
        "cold_after": _score(y_test[cold_test], adjusted[cold_test]),
        "test": _score(y_test, adjusted),
        "delta_ci95": _bootstrap_delta(y_test, adjusted, test_cal),
    }


def _anomaly_features(frame, reference):
    """Recurring pre-game anomalies as 0/1 flags."""
    flags = pd.DataFrame(index=frame.index)
    if "rest_diff" in frame.columns:
        flags["anom_rest_short"] = (frame["rest_diff"] <= -2).astype(float)
        flags["anom_rest_long"] = (frame["rest_diff"] >= 5).astype(float)
    if "games_last_7_diff" in frame.columns:
        flags["anom_congested"] = (frame["games_last_7_diff"] <= -2).astype(float)
    if "home_cold" in frame.columns and "away_cold" in frame.columns:
        flags["anom_cold_start"] = (
            frame["home_cold"].fillna(0) + frame["away_cold"].fillna(0) > 0
        ).astype(float)
    if "neutral_site" in frame.columns:
        flags["anom_neutral"] = frame["neutral_site"].fillna(0).astype(float)
    if "win_streak_diff" in frame.columns:
        flags["anom_streak_extreme"] = (frame["win_streak_diff"].abs() >= 4).astype(float)
    if "temp_f" in frame.columns and "wind_mph" in frame.columns:
        flags["anom_weather"] = (
            (frame["temp_f"] < 32) | (frame["temp_f"] > 90) | (frame["wind_mph"] > 15)
        ).fillna(False).astype(float)
    if "margin_volatility_diff" in reference.columns:
        cut = reference["margin_volatility_diff"].abs().quantile(0.8)
        flags["anom_volatile"] = (frame["margin_volatility_diff"].abs() >= cut).astype(float)
    return flags


def _anomaly_experiment(train, val, test, features, y_train, y_val, y_test, base_test_cal):
    tr = pd.concat([train.reset_index(drop=True), _anomaly_features(train, train).reset_index(drop=True)], axis=1)
    va = pd.concat([val.reset_index(drop=True), _anomaly_features(val, train).reset_index(drop=True)], axis=1)
    te = pd.concat([test.reset_index(drop=True), _anomaly_features(test, train).reset_index(drop=True)], axis=1)
    columns = features + [c for c in tr.columns if c.startswith("anom_")]

    selected, model, best_loss = None, None, float("inf")
    for name, candidate in _model_candidates().items():
        candidate.fit(tr[columns], y_train)
        loss = float(log_loss(y_val, candidate.predict_proba(va[columns])[:, 1]))
        if loss < best_loss:
            selected, model, best_loss = name, candidate, loss

    dev = pd.concat([tr, va], ignore_index=True)
    y_dev = np.concatenate([y_train, y_val])
    oof_raw, oof_y, _mask = _expanding_oof(lambda: clone(model), dev[columns], y_dev)
    cut = max(30, int(len(oof_raw) * 0.6))
    best_method, best_cal_loss = "platt", float("inf")
    for method in ("isotonic", "platt", "beta"):
        candidate = fit_calibrator(oof_raw[:cut], oof_y[:cut], method)
        loss = float(log_loss(oof_y[cut:], candidate.predict(oof_raw[cut:])))
        if loss < best_cal_loss:
            best_method, best_cal_loss = method, loss
    calibrator = fit_calibrator(oof_raw, oof_y, best_method)

    dev_model = clone(model).fit(dev[columns], y_dev)
    val_cal = calibrator.predict(model.predict_proba(va[columns])[:, 1])
    test_cal = calibrator.predict(dev_model.predict_proba(te[columns])[:, 1])
    return {
        "flags": [c for c in tr.columns if c.startswith("anom_")],
        "selected_model": selected,
        "calibration": best_method,
        "validation_log_loss": round(best_loss, 4),
        "test": _score(y_test, test_cal),
        "delta_ci95": _bootstrap_delta(y_test, test_cal, base_test_cal),
        "_val_cal": val_cal,
        "_test_cal": test_cal,
    }


def _model_candidates():
    return {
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


def _segment_stats(frame, y, p, mask):
    n = int(mask.sum())
    if n == 0:
        return None
    return {
        "n": n,
        "accuracy": round(float(accuracy_score(y[mask], (p[mask] >= 0.5).astype(int))), 4),
        "log_loss": round(float(log_loss(y[mask], _clip(p[mask]), labels=[0, 1])), 4),
        "brier": round(float(brier_score_loss(y[mask], _clip(p[mask]))), 4),
    }


def _segment_calibration(dev, mask, oof_raw, oof_y, test, test_cal, test_raw, y_test, method, min_rows=300):
    leagues = dev.loc[mask, "league"].fillna("").to_numpy()
    test_leagues = test["league"].fillna("").to_numpy()
    segmented = np.array(test_cal, dtype=float, copy=True)
    used = []
    for league in pd.unique(test_leagues):
        train_mask = leagues == league
        test_mask = test_leagues == league
        if train_mask.sum() < min_rows or test_mask.sum() < 50:
            continue
        calibrator = fit_calibrator(oof_raw[train_mask], oof_y[train_mask], method)
        segmented[test_mask] = calibrator.predict(test_raw[test_mask])
        used.append(league)
    global_ll = float(log_loss(y_test, _clip(test_cal)))
    segmented_ll = float(log_loss(y_test, _clip(segmented)))
    return {
        "leagues": used,
        "global_log_loss": round(global_ll, 4),
        "segmented_log_loss": round(segmented_ll, 4),
        "delta": round(segmented_ll - global_ll, 4),
        "adopt": bool(segmented_ll < global_ll - 0.002),
    }


def _review(test, y, p):
    frame = test.reset_index(drop=True)
    probabilities = _clip(p)
    losses = -(y * np.log(probabilities) + (1 - y) * np.log(1 - probabilities))
    buckets = []
    edges = [0.0, 0.4, 0.5, 0.6, 0.7, 1.0]
    for low, high in zip(edges, edges[1:]):
        mask = (probabilities >= low) & (
            probabilities < high if high < 1.0 else probabilities <= high
        )
        if mask.any():
            buckets.append({
                "bucket": f"{int(low * 100)}-{int(high * 100)}",
                "n": int(mask.sum()),
                "predicted": round(float(probabilities[mask].mean()), 4),
                "actual": round(float(y[mask].mean()), 4),
                "gap": round(float(y[mask].mean() - probabilities[mask].mean()), 4),
            })

    segments = {}
    for name, mask in (
        ("predicted_home", probabilities >= 0.5),
        ("high_confidence", (probabilities >= 0.7) | (probabilities <= 0.3)),
        ("rest_uneven", frame["rest_diff"].abs().fillna(0).to_numpy() >= 3),
        ("cold_start", ((frame.get("home_cold", 0) == 1) | (frame.get("away_cold", 0) == 1)).to_numpy()),
    ):
        stats = _segment_stats(frame, y, probabilities, mask)
        if stats:
            segments[name] = stats
    if frame["league"].nunique() > 1:
        for league, group in frame.groupby("league"):
            if len(group) < 100:
                continue
            idx = group.index.to_numpy()
            stats = _segment_stats(frame, y, probabilities, np.isin(np.arange(len(frame)), idx))
            if stats:
                segments[f"league:{league}"] = stats
    if frame["season"].nunique() > 1:
        for season, group in frame.groupby("season"):
            idx = group.index.to_numpy()
            stats = _segment_stats(frame, y, probabilities, np.isin(np.arange(len(frame)), idx))
            if stats:
                segments[f"season:{season}"] = stats

    tags = []
    for index, row in frame.iterrows():
        tags.extend(_tags(row, probabilities[index], y[index]))
    tag_counts = {tag: tags.count(tag) for tag in sorted(set(tags))}

    worst = []
    for index in np.argsort(-losses)[:12]:
        row = frame.iloc[int(index)]
        worst.append({
            "event_id": row.get("event_id"),
            "date": row.get("date"),
            "league": row.get("league"),
            "home": row.get("home_team"),
            "away": row.get("away_team"),
            "score": f"{row.get('home_score')}-{row.get('away_score')}",
            "probability_home": round(float(probabilities[index]), 4),
            "outcome": int(y[index]),
            "log_loss": round(float(losses[index]), 4),
            "tags": _tags(row, probabilities[index], y[index]),
        })
    return {"calibration_buckets": buckets, "segments": segments, "tags": tag_counts, "worst_losses": worst}


def _tags(row, probability, outcome):
    tags = []
    correct = (probability >= 0.5) == bool(outcome)
    if not correct and max(probability, 1 - probability) >= 0.7:
        tags.append("high_confidence_miss")
    if 0.45 <= probability <= 0.55:
        tags.append("coin_flip")
    if row.get("home_cold") == 1 or row.get("away_cold") == 1:
        tags.append("cold_start")
    if abs(float(row.get("rest_diff") or 0)) >= 3:
        tags.append("rest_mismatch")
    if row.get("target_result") == "D":
        tags.append("draw")
    return tags


def evaluate(sport):
    frame = pd.read_csv(f"{DATA}/{sport}.csv")
    return _evaluate_frame(sport, frame)


def _evaluate_frame(sport, frame):
    train = frame[frame["split"] == "train"]
    val = frame[frame["split"] == "val"]
    test = frame[frame["split"] == "test"].reset_index(drop=True)
    features = _features(frame)
    y_train = train["target_home_win"].to_numpy()
    y_val = val["target_home_win"].to_numpy()
    y_test = test["target_home_win"].to_numpy()

    candidates = _model_candidates()
    selected, model, best_loss = None, None, float("inf")
    val_scores = {}
    for name, candidate in candidates.items():
        candidate.fit(train[features], y_train)
        loss = float(log_loss(y_val, candidate.predict_proba(val[features])[:, 1]))
        val_scores[name] = round(loss, 4)
        if loss < best_loss:
            selected, model, best_loss = name, candidate, loss

    val_raw = model.predict_proba(val[features])[:, 1]
    dev = pd.concat([train, val], ignore_index=True)
    x_dev = dev[features]
    y_dev = np.concatenate([y_train, y_val])
    oof_raw, oof_y, oof_mask = _expanding_oof(lambda: clone(model), x_dev, y_dev)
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
    val_cal = calibrator.predict(val_raw)
    os.makedirs(f"{OUT}/preds", exist_ok=True)
    pd.DataFrame({
        "event_id": pd.concat([val["event_id"], test["event_id"]]).to_numpy(),
        "split": ["val"] * len(val) + ["test"] * len(test),
        "target": np.concatenate([y_val, y_test]),
        "p": np.concatenate([val_cal, test_cal]),
    }).to_csv(f"{OUT}/preds/{sport}.csv", index=False)
    check_slope = (
        _slope_coefficient(calibrator.predict(oof_raw[check_idx]), oof_y[check_idx])
        if len(check_idx) >= 30
        else None
    )
    oof_slope = check_slope if check_slope is not None else _slope_coefficient(
        calibrator.predict(oof_raw), oof_y
    )
    test_slope = (
        _sigmoid(_logit(test_cal) * oof_slope)
        if oof_slope is not None and oof_slope > 0
        else test_cal
    )
    threshold, val_acc = _best_threshold(y_val, calibrator.predict(val_raw))
    test_acc_tuned = float(np.mean((test_cal >= threshold).astype(int) == y_test))

    elo = LogisticRegression(C=1.0, solver="lbfgs")
    elo.fit(train[["elo_diff"]], y_train)
    elo_test = elo.predict_proba(test[["elo_diff"]])[:, 1]

    segment_calibration = _segment_calibration(
        dev, oof_mask, oof_raw, oof_y, test, test_cal, test_raw, y_test, best_method
    )
    review = _review(test, y_test, test_cal)
    lean = _lean_experiment(
        train, val, test, y_val, y_test, calibrator.predict(val_raw), test_cal
    )
    anomalies = _anomaly_experiment(
        train, val, test, features, y_train, y_val, y_test, test_cal
    )
    anom_val = anomalies.pop("_val_cal")
    anom_test = anomalies.pop("_test_cal")
    anomalies["with_lean"] = _lean_experiment(
        train, val, test, y_val, y_test, anom_val, anom_test
    )
    cold = _cold_experiment(
        val, test, y_val, y_test, calibrator.predict(val_raw), test_cal
    )

    return {
        "sport": sport,
        "rows": {"train": len(train), "val": len(val), "test": len(test)},
        "features": features,
        "selected_model": selected,
        "validation_log_loss": val_scores,
        "calibration": {"method": best_method, "validation_log_loss": round(best_cal_loss, 4)},
        "segment_calibration": segment_calibration,
        "test_raw": _score(y_test, test_raw),
        "test_calibrated": _score(y_test, test_cal),
        "elo": _score(y_test, elo_test),
        "threshold": {"value": round(threshold, 3), "validation_accuracy": round(val_acc, 4), "test_accuracy": round(test_acc_tuned, 4)},
        "calibrated_minus_elo_ci95": _bootstrap_delta(y_test, test_cal, elo_test),
        "slope_constrained": {
            "oof_slope": round(oof_slope, 3) if oof_slope is not None else None,
            "test": _score(y_test, test_slope),
        },
        "lean": lean,
        "anomalies": anomalies,
        "cold": cold,
        "review": review,
    }


def _review_markdown(reviews):
    lines = [
        "# Post-event review — Kaggle holdout",
        "",
        "Test seasons only. Tags: high-confidence miss, coin flip, cold start, rest mismatch, draw.",
        "",
    ]
    for sport, review in reviews.items():
        lines += [f"## {sport}", "", "### Calibration buckets", "", "| Bucket | N | Predicted | Actual | Gap |", "|---|---:|---:|---:|---:|"]
        for row in review["calibration_buckets"]:
            lines.append(
                f"| {row['bucket']} | {row['n']} | {row['predicted']} | {row['actual']} | {row['gap']} |"
            )
        lines += ["", "### Segments", "", "| Segment | N | Accuracy | Log loss | Brier |", "|---|---:|---:|---:|---:|"]
        for name, row in review["segments"].items():
            lines.append(
                f"| {name} | {row['n']} | {row['accuracy']} | {row['log_loss']} | {row['brier']} |"
            )
        lines += ["", "### Error tags", "", "| Tag | Count |", "|---|---:|"]
        for tag, count in review["tags"].items():
            lines.append(f"| {tag} | {count} |")
        lines += ["", "### Worst losses", "", "| Date | League | Match | Score | P(home) | Result | Tags |", "|---|---|---|---|---:|---|---|"]
        for row in review["worst_losses"]:
            lines.append(
                f"| {row['date']} | {row['league']} | {row['home']} vs {row['away']} | "
                f"{row['score']} | {row['probability_home']} | {row['outcome']} | {', '.join(row['tags'])} |"
            )
        lines.append("")
    return lines


def _softmax(values):
    values = np.asarray(values, dtype=float)
    values = values - values.max(axis=1, keepdims=True)
    exp = np.exp(values)
    return exp / exp.sum(axis=1, keepdims=True)


def _temperature(probabilities, y):
    logits = np.log(_clip(probabilities))

    def loss(value):
        return float(log_loss(y, _softmax(logits / value), labels=[0, 1, 2]))

    result = minimize_scalar(loss, bounds=(0.5, 3.0), method="bounded")
    return float(result.x) if result.success else 1.0


def _multiclass_score(y, p):
    onehot = np.eye(3)[y]
    return {
        "n": int(len(y)),
        "log_loss": round(float(log_loss(y, _clip(p), labels=[0, 1, 2])), 4),
        "brier": round(float(np.mean(np.sum((p - onehot) ** 2, axis=1))), 4),
        "accuracy": round(float(accuracy_score(y, p.argmax(axis=1))), 4),
        "draw_predicted": round(float(p[:, 1].mean()), 4),
        "draw_actual": round(float((y == 1).mean()), 4),
        "draw_auc": round(float(roc_auc_score((y == 1).astype(int), p[:, 1])), 4)
        if len(set((y == 1).astype(int))) > 1 else None,
    }


def evaluate_soccer_three_way(binary_log_loss):
    frame = pd.read_csv(f"{DATA}/soccer.csv")
    train = frame[frame["split"] == "train"]
    val = frame[frame["split"] == "val"]
    test = frame[frame["split"] == "test"]
    features = _features(frame)
    mapping = {"H": 0, "D": 1, "A": 2}
    y_train = train["target_result"].map(mapping).to_numpy()
    y_val = val["target_result"].map(mapping).to_numpy()
    y_test = test["target_result"].map(mapping).to_numpy()

    candidates = {
        "logistic": Pipeline([
            ("impute", SimpleImputer(strategy="median")),
            ("scale", StandardScaler()),
            ("clf", LogisticRegression(C=0.5, max_iter=3000)),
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
                    ("clf", LogisticRegression(C=0.5, max_iter=3000)),
                ])),
                ("gbm", HistGradientBoostingClassifier(
                    max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                    min_samples_leaf=40, random_state=42,
                )),
            ],
            voting="soft",
        ),
    }
    selected, model, best_loss, scores = None, None, float("inf"), {}
    for name, candidate in candidates.items():
        candidate.fit(train[features], y_train)
        loss = float(log_loss(y_val, candidate.predict_proba(val[features]), labels=[0, 1, 2]))
        scores[name] = round(loss, 4)
        if loss < best_loss:
            selected, model, best_loss = name, candidate, loss

    val_probs = model.predict_proba(val[features])
    test_raw = model.predict_proba(test[features])
    temperature = _temperature(val_probs, y_val)
    test_cal = _softmax(np.log(_clip(test_raw)) / temperature)

    base = np.tile(np.bincount(y_train, minlength=3) / len(y_train), (len(y_test), 1))
    binary_from_three = log_loss((y_test == 0).astype(int), _clip(test_cal[:, 0]))

    return {
        "selected_model": selected,
        "validation_log_loss": scores,
        "temperature": round(temperature, 3),
        "test_raw": _multiclass_score(y_test, test_raw),
        "test_calibrated": _multiclass_score(y_test, test_cal),
        "base_rate": _multiclass_score(y_test, base),
        "binary_from_three_way_log_loss": round(float(binary_from_three), 4),
        "binary_existing_log_loss": binary_log_loss,
        "confusion": pd.crosstab(
            pd.Series(y_test, name="actual"), pd.Series(test_cal.argmax(axis=1), name="predicted")
        ).reindex(index=[0, 1, 2], columns=[0, 1, 2], fill_value=0).to_numpy().tolist(),
    }


def evaluate_long_holdout(sport):
    """Chronological 40/15/45 split; the last 45% is a longer test than the default."""
    frame = pd.read_csv(f"{DATA}/{sport}.csv").sort_values(["date", "event_id"]).reset_index(drop=True)
    n = len(frame)
    train_end = int(n * 0.40)
    val_end = int(n * 0.55)
    frame["split"] = np.array(
        ["train"] * train_end + ["val"] * (val_end - train_end) + ["test"] * (n - val_end)
    )
    result = _evaluate_frame(sport, frame)
    result.pop("review", None)
    return result


def evaluate_soccer_draw_two_stage(binary_log_loss):
    """Dedicated draw classifier, then home/away split among decisive games."""
    frame = pd.read_csv(f"{DATA}/soccer.csv")
    features = _features(frame)
    y_draw = frame["target_result"].eq("D").astype(int).to_numpy()
    y_home = frame["target_home_win"].to_numpy()
    tr = np.arange(len(frame))[frame["split"].to_numpy() == "train"]
    va = np.arange(len(frame))[frame["split"].to_numpy() == "val"]
    te = np.arange(len(frame))[frame["split"].to_numpy() == "test"]

    def best(candidates, x_train, y_train, x_val, y_val):
        selected, model, loss_best = None, None, float("inf")
        for name, candidate in candidates.items():
            candidate.fit(x_train, y_train)
            loss = float(log_loss(y_val, candidate.predict_proba(x_val)[:, 1]))
            if loss < loss_best:
                selected, model, loss_best = name, candidate, loss
        return selected, model, loss_best

    draw_name, draw_model, draw_loss = best(
        _model_candidates(), frame.iloc[tr][features], y_draw[tr],
        frame.iloc[va][features], y_draw[va],
    )
    home_name, home_model, home_loss = best(
        _model_candidates(), frame.iloc[tr][features], y_home[tr],
        frame.iloc[va][features], y_home[va],
    )
    draw_test = draw_model.predict_proba(frame.iloc[te][features])[:, 1]
    home_val = home_model.predict_proba(frame.iloc[va][features])[:, 1]
    home_test = home_model.predict_proba(frame.iloc[te][features])[:, 1]
    home_cal = fit_calibrator(home_val, y_home[va], "platt")
    home_test = home_cal.predict(home_test)

    def combine(draw, home):
        away = 1 - home
        return np.column_stack([(1 - draw) * home, draw, (1 - draw) * away])

    three_test = combine(draw_test, home_test)
    y_three = frame.iloc[te]["target_result"].map({"H": 0, "D": 1, "A": 2}).to_numpy()
    base = np.tile(np.bincount(y_three, minlength=3) / len(y_three), (len(y_three), 1))
    binary_from = log_loss((y_three == 0).astype(int), _clip(three_test[:, 0]))
    return {
        "draw_model": draw_name,
        "home_model": home_name,
        "draw_validation_log_loss": round(draw_loss, 4),
        "home_validation_log_loss": round(home_loss, 4),
        "draw_test": {
            "log_loss": round(float(log_loss(y_draw[te], _clip(draw_test))), 4),
            "auc": round(float(roc_auc_score(y_draw[te], draw_test)), 4),
            "mean": round(float(np.mean(draw_test)), 4),
            "actual": round(float(np.mean(y_draw[te])), 4),
        },
        "three_way": _multiclass_score(y_three, three_test),
        "base_rate": _multiclass_score(y_three, base),
        "binary_from_three_way_log_loss": round(float(binary_from), 4),
        "binary_existing_log_loss": binary_log_loss,
        "confusion": pd.crosstab(
            pd.Series(y_three, name="actual"), pd.Series(three_test.argmax(axis=1), name="predicted")
        ).reindex(index=[0, 1, 2], columns=[0, 1, 2], fill_value=0).to_numpy().tolist(),
    }


def main():
    os.makedirs(OUT, exist_ok=True)
    results = []
    reviews = {}
    sports = (
        "soccer", "baseball", "americanfootball", "basketball", "rugby", "handball",
        "hockey", "tennis", "volleyball",
        "esports_dota2", "esports_cs2", "esports_lol",
    )
    for sport in sports:
        if not os.path.exists(f"{DATA}/{sport}.csv"):
            print(f"skip {sport}: no file")
            continue
        result = evaluate(sport)
        reviews[sport] = result.pop("review")
        results.append(result)
        print(json.dumps(result, indent=2))

    with open(f"{OUT}/multisport_gbm_results.json", "w") as handle:
        json.dump(results, handle, indent=2)
    with open(f"{OUT}/post_event_review.json", "w") as handle:
        json.dump(reviews, handle, indent=2)
    with open(f"{OUT}/post_event_review.md", "w") as handle:
        handle.write("\n".join(_review_markdown(reviews)) + "\n")

    long_holdouts = {}
    for sport in ("esports_dota2", "esports_cs2", "esports_lol"):
        if os.path.exists(f"{DATA}/{sport}.csv"):
            long_holdouts[sport] = evaluate_long_holdout(sport)
    with open(f"{OUT}/long_holdout_esports.json", "w") as handle:
        json.dump(long_holdouts, handle, indent=2)
    long_lines = [
        "# Esports long holdout",
        "",
        "Chronological 40/15/45 split by date; the last 45% is the test.",
        "",
        "| Sport | Test rows | Model | Test LL | Elo LL | Δ CI95 | Slope | Constrained LL | Constrained slope |",
        "|---|---:|---|---:|---:|---|---:|---:|---:|",
    ]
    for sport, r in long_holdouts.items():
        ci = r["calibrated_minus_elo_ci95"]
        long_lines.append(
            f"| {sport} | {r['rows']['test']} | {r['selected_model']} | "
            f"{r['test_calibrated']['log_loss']} | {r['elo']['log_loss']} | "
            f"[{ci[0]}, {ci[1]}] | {r['test_calibrated']['calibration_slope']} | "
            f"{r['slope_constrained']['test']['log_loss']} | "
            f"{r['slope_constrained']['test']['calibration_slope']} |"
        )
    with open(f"{OUT}/long_holdout_esports.md", "w") as handle:
        handle.write("\n".join(long_lines) + "\n")

    soccer_binary = next(r["test_calibrated"]["log_loss"] for r in results if r["sport"] == "soccer")
    three_way = evaluate_soccer_three_way(soccer_binary)
    with open(f"{OUT}/soccer_three_way.json", "w") as handle:
        json.dump(three_way, handle, indent=2)
    three_lines = [
        "# Soccer three-way experiment",
        "",
        "H/D/A target; temperature scaling fitted on validation.",
        "",
        "| Variant | Log loss | Brier | Accuracy | Draw predicted | Draw actual | Draw AUC |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name in ("test_raw", "test_calibrated", "base_rate"):
        row = three_way[name]
        three_lines.append(
            f"| {name} | {row['log_loss']} | {row['brier']} | {row['accuracy']} | "
            f"{row['draw_predicted']} | {row['draw_actual']} | {row['draw_auc']} |"
        )
    three_lines += [
        "",
        f"Selected model: {three_way['selected_model']}; temperature {three_way['temperature']}.",
        f"Binary home-win log loss from the three-way model: "
        f"{three_way['binary_from_three_way_log_loss']} vs {three_way['binary_existing_log_loss']} "
        "for the dedicated binary model.",
        "",
        "Confusion matrix (rows actual H/D/A, columns predicted):",
        "",
        "```json",
        json.dumps(three_way["confusion"]),
        "```",
    ]
    with open(f"{OUT}/soccer_three_way.md", "w") as handle:
        handle.write("\n".join(three_lines) + "\n")

    two_stage = evaluate_soccer_draw_two_stage(soccer_binary)
    with open(f"{OUT}/soccer_draw_two_stage.json", "w") as handle:
        json.dump(two_stage, handle, indent=2)
    draw_lines = [
        "# Soccer two-stage draw model",
        "",
        "A dedicated draw classifier is combined with the calibrated home-win model:",
        "P(draw) = d, P(home) = (1-d)·p, P(away) = (1-d)·(1-p).",
        "",
        "| Variant | Log loss | Brier | Accuracy | Draw predicted | Draw actual | Draw AUC |",
        "|---|---:|---:|---:|---:|---:|---:|",
        f"| three_way | {two_stage['three_way']['log_loss']} | {two_stage['three_way']['brier']} | "
        f"{two_stage['three_way']['accuracy']} | {two_stage['draw_test']['mean']} | "
        f"{two_stage['draw_test']['actual']} | {two_stage['draw_test']['auc']} |",
        f"| base_rate | {two_stage['base_rate']['log_loss']} | {two_stage['base_rate']['brier']} | "
        f"{two_stage['base_rate']['accuracy']} | - | - | 0.5 |",
        "",
        f"Draw model: {two_stage['draw_model']}; home model: {two_stage['home_model']}.",
        f"Binary home-win log loss from the combination: "
        f"{two_stage['binary_from_three_way_log_loss']} vs "
        f"{two_stage['binary_existing_log_loss']} for the dedicated binary model.",
    ]
    with open(f"{OUT}/soccer_draw_two_stage.md", "w") as handle:
        handle.write("\n".join(draw_lines) + "\n")

    lines = [
        "# sportsprd multisport v4 — calibrated experiment",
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
        "",
        "## Segment calibration",
        "",
        "| Sport | Leagues calibrated | Global LL | Segmented LL | Delta | Adopt |",
        "|---|---|---:|---:|---:|---|",
    ]
    for r in results:
        seg = r["segment_calibration"]
        lines.append(
            f"| {r['sport']} | {', '.join(seg['leagues']) or 'none'} | "
            f"{seg['global_log_loss']} | {seg['segmented_log_loss']} | "
            f"{seg['delta']} | {'yes' if seg['adopt'] else 'no'} |"
        )
    lines += [
        "",
        "## Lean influence on the final probability",
        "",
        "A transparent factor vote (Elo, form, win rate, margin, rest, schedule load)",
        "is blended into the calibrated model probability, with the weight and the",
        "agreement-scale strength tuned on validation. A negative delta means the",
        "lean-adjusted probability is better than the model alone.",
        "",
        "| Sport | Coverage | Agreement | Method | Weight/Lambda | Lean LL | Δ vs model CI95 |",
        "|---|---:|---:|---|---:|---:|---|",
    ]
    for r in results:
        lean = r["lean"]
        chosen = lean[lean["selected"]]
        param = chosen.get("weight", chosen.get("lambda"))
        ci = lean["selected_delta_ci95"]
        lines.append(
            f"| {r['sport']} | {lean['coverage']} | {lean['agreement']} | {lean['selected']} | "
            f"{param} | {lean['selected_test']['log_loss']} | [{ci[0]}, {ci[1]}] |"
        )
    lines += [
        "",
        "## Pre-game anomaly block",
        "",
        "Recurring situational anomalies (short/long rest, congestion, cold start,",
        "neutral site, extreme streak, weather, volatility) are added to the model",
        "and tested against the same calibrated baseline.",
        "",
        "| Sport | Model | Flags | Test LL | Δ vs model CI95 |",
        "|---|---|---:|---:|---|",
    ]
    for r in results:
        anomaly = r["anomalies"]
        ci = anomaly["delta_ci95"]
        lines.append(
            f"| {r['sport']} | {anomaly['selected_model']} | {len(anomaly['flags'])} | "
            f"{anomaly['test']['log_loss']} | [{ci[0]}, {ci[1]}] |"
        )
    lines += [
        "",
        "## Combined lean + anomaly",
        "",
        "The lean layer is applied on top of the anomaly model's calibrated",
        "probabilities. A negative delta means the combination beats anomalies alone.",
        "",
        "| Sport | Combined LL | Δ vs anomaly CI95 |",
        "|---|---:|---|",
    ]
    for r in results:
        combined = r["anomalies"]["with_lean"]
        ci = combined["selected_delta_ci95"]
        lines.append(
            f"| {r['sport']} | {combined['selected_test']['log_loss']} | [{ci[0]}, {ci[1]}] |"
        )
    lines += [
        "",
        "## Slope-constrained calibration",
        "",
        "The calibrated probabilities are rescaled by the out-of-fold calibration",
        "slope. This is the recommended fix where the served slope falls outside",
        "0.8-1.2 (Dota 2, CS2, LoL).",
        "",
        "| Sport | OOF slope | Test LL | Constrained LL | Constrained slope |",
        "|---|---:|---:|---:|---:|",
    ]
    for r in results:
        constrained = r["slope_constrained"]
        lines.append(
            f"| {r['sport']} | {constrained['oof_slope']} | "
            f"{r['test_calibrated']['log_loss']} | {constrained['test']['log_loss']} | "
            f"{constrained['test']['calibration_slope']} |"
        )
    lines += [
        "",
        "## Cold-start shrinkage",
        "",
        "Cold events are those with a side that has fewer than five prior matches.",
        "The calibrated probability is shrunk toward 0.5 by a factor tuned on",
        "validation cold events.",
        "",
        "| Sport | Cold val | Cold test | Shrink | Cold LL before | Cold LL after | Overall Δ CI95 |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for r in results:
        cold = r.get("cold")
        if not cold:
            continue
        ci = cold["delta_ci95"]
        lines.append(
            f"| {r['sport']} | {cold['cold_val']} | {cold['cold_test']} | {cold['shrink']} | "
            f"{cold['cold_before']['log_loss']} | {cold['cold_after']['log_loss']} | "
            f"[{ci[0]}, {ci[1]}] |"
        )
    with open(f"{OUT}/multisport_gbm_results.md", "w") as handle:
        handle.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
