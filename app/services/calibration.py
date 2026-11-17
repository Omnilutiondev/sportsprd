from __future__ import annotations

import numpy as np
from scipy.optimize import minimize
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression

METHODS = ("isotonic", "platt", "beta")


def _clip(probabilities) -> np.ndarray:
    return np.clip(np.asarray(probabilities, dtype=float), 1e-6, 1 - 1e-6)


def _logit(probabilities) -> np.ndarray:
    p = _clip(probabilities)
    return np.log(p / (1 - p))


def _sigmoid(values) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.asarray(values, dtype=float)))


def _beta_features(probabilities) -> np.ndarray:
    p = _clip(probabilities)
    return np.column_stack([np.log(p), -np.log1p(-p)])


def _beta_loss(theta: np.ndarray, features: np.ndarray, target: np.ndarray) -> float:
    z = features @ theta[:2] + theta[2]
    p = _sigmoid(z)
    loss = -np.mean(target * np.log(p) + (1 - target) * np.log(1 - p))
    return float(loss + 1e-6 * np.sum(theta[:2] ** 2))


class FittedCalibrator:
    def __init__(self, method: str, estimator=None, theta=None, constant=None):
        self.method = method
        self.estimator = estimator
        self.theta = theta
        self.constant = constant

    def predict(self, probabilities) -> np.ndarray:
        raw = _clip(probabilities)
        if self.method == "constant":
            return np.full(len(raw), float(self.constant))
        if self.method == "isotonic":
            return np.clip(self.estimator.predict(raw), 1e-4, 1 - 1e-4)
        if self.method == "platt":
            return _sigmoid(self.estimator.decision_function(_logit(raw).reshape(-1, 1)))
        if self.method == "beta":
            return _sigmoid(_beta_features(raw) @ self.theta[:2] + self.theta[2])
        raise ValueError(f"unknown calibration method: {self.method}")


def fit(probabilities, outcomes, method: str = "isotonic") -> FittedCalibrator:
    if method not in METHODS:
        raise ValueError(f"unsupported calibration method: {method}")
    raw = _clip(probabilities)
    target = np.asarray(outcomes, dtype=int)
    if len(target) == 0:
        raise ValueError("calibration needs at least one row")
    if len(np.unique(target)) < 2:
        return FittedCalibrator("constant", constant=float(target.mean()))

    if method == "isotonic":
        estimator = IsotonicRegression(out_of_bounds="clip")
        estimator.fit(raw, target)
        return FittedCalibrator("isotonic", estimator=estimator)

    if method == "platt":
        estimator = LogisticRegression(C=1e6, solver="lbfgs", max_iter=1000)
        estimator.fit(_logit(raw).reshape(-1, 1), target)
        return FittedCalibrator("platt", estimator=estimator)

    features = _beta_features(raw)
    result = minimize(
        _beta_loss,
        np.array([1.0, 1.0, 0.0]),
        args=(features, target),
        method="L-BFGS-B",
        bounds=[(0.0, None), (0.0, None), (None, None)],
    )
    if not result.success or not np.all(np.isfinite(result.x)):
        return fit(raw, target, "platt")
    return FittedCalibrator("beta", theta=np.asarray(result.x, dtype=float))


def score(outcomes, probabilities) -> dict:
    target = np.asarray(outcomes, dtype=int)
    p = _clip(probabilities)
    log_loss = float(-np.mean(target * np.log(p) + (1 - target) * np.log(1 - p)))
    brier = float(np.mean((p - target) ** 2))
    logits = _logit(p)
    if len(target) >= 2 and float(np.var(logits)) > 0:
        slope, intercept = np.polyfit(logits, target, 1)
        slope, intercept = float(slope), float(intercept)
    else:
        slope, intercept = None, None
    return {
        "n": int(len(target)),
        "log_loss": round(log_loss, 6),
        "brier": round(brier, 6),
        "accuracy": round(float(np.mean((p >= 0.5).astype(int) == target)), 6),
        "calibration_slope": round(slope, 6) if slope is not None else None,
        "calibration_intercept": round(intercept, 6) if intercept is not None else None,
        "ece": round(_ece(target, p), 6),
    }


def _ece(target: np.ndarray, probabilities: np.ndarray, bins: int = 10) -> float:
    edges = np.linspace(0.0, 1.0, bins + 1)
    total = 0.0
    for index in range(bins):
        low, high = edges[index], edges[index + 1]
        mask = (probabilities >= low) & (
            probabilities < high if index < bins - 1 else probabilities <= high
        )
        if not mask.any():
            continue
        total += mask.mean() * abs(float(target[mask].mean()) - float(probabilities[mask].mean()))
    return float(total)


def _losses(outcomes, probabilities) -> np.ndarray:
    target = np.asarray(outcomes, dtype=int)
    p = _clip(probabilities)
    return -(target * np.log(p) + (1 - target) * np.log(1 - p))


def bootstrap_delta(
    outcomes,
    candidate,
    baseline,
    samples: int = 2000,
    alpha: float = 0.05,
    seed: int = 42,
) -> dict:
    candidate_loss = _losses(outcomes, candidate)
    baseline_loss = _losses(outcomes, baseline)
    delta = candidate_loss - baseline_loss
    if len(delta) < 2:
        return {"delta": None, "lower": None, "upper": None, "samples": 0}
    rng = np.random.default_rng(seed)
    indexes = rng.integers(0, len(delta), size=(samples, len(delta)))
    means = delta[indexes].mean(axis=1)
    return {
        "delta": round(float(delta.mean()), 6),
        "lower": round(float(np.percentile(means, 100 * alpha / 2)), 6),
        "upper": round(float(np.percentile(means, 100 * (1 - alpha / 2))), 6),
        "samples": int(samples),
    }


def bootstrap_mean_ci(
    values,
    samples: int = 2000,
    alpha: float = 0.05,
    seed: int = 42,
) -> dict:
    data = np.asarray(values, dtype=float)
    data = data[np.isfinite(data)]
    if len(data) < 2:
        return {"mean": None, "lower": None, "upper": None, "samples": 0}
    rng = np.random.default_rng(seed)
    indexes = rng.integers(0, len(data), size=(samples, len(data)))
    means = data[indexes].mean(axis=1)
    return {
        "mean": round(float(data.mean()), 6),
        "lower": round(float(np.percentile(means, 100 * alpha / 2)), 6),
        "upper": round(float(np.percentile(means, 100 * (1 - alpha / 2))), 6),
        "samples": int(samples),
    }


def fit_oof_pair(
    model_factory,
    features,
    outcomes,
    dates,
    split_date: str,
    method: str = "isotonic",
    folds: int = 5,
) -> tuple[FittedCalibrator, FittedCalibrator]:
    """Fit a development calibrator and a served calibrator from one OOF pass.

    The development calibrator only sees out-of-fold predictions dated on or
    before ``split_date`` so holdout evaluation stays honest. The served
    calibrator uses every out-of-fold row and is paired with the final refit.
    """
    raw, target, mask = expanding_oof(model_factory, features, outcomes, folds=folds)
    date_values = np.asarray(dates, dtype=object)[mask]
    development = date_values <= split_date
    if int(development.sum()) < 50:
        raise ValueError("not enough out-of-fold development rows for calibration")
    return (
        fit(raw[development], target[development], method),
        fit(raw, target, method),
    )


def expanding_oof(model_factory, features, outcomes, folds: int = 5) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    x = np.asarray(features, dtype=float)
    y = np.asarray(outcomes, dtype=int)
    n = len(y)
    if n < folds * 20:
        raise ValueError(f"need at least {folds * 20} rows for {folds}-fold OOF, got {n}")
    bounds = np.linspace(0, n, folds + 1, dtype=int)
    oof = np.full(n, np.nan)
    for index in range(1, folds):
        start, end = int(bounds[index]), int(bounds[index + 1])
        train_index = np.arange(0, start)
        if len(train_index) < 50 or end <= start:
            continue
        model = model_factory()
        model.fit(x[train_index], y[train_index])
        oof[start:end] = model.predict_proba(x[start:end])[:, 1]
    mask = np.isfinite(oof)
    if mask.sum() < 50:
        raise ValueError("not enough out-of-fold predictions")
    return oof[mask], y[mask], mask
