from __future__ import annotations

import math
from datetime import date

import numpy as np


def time_decay_weights(
    dates,
    half_life_days: float,
    reference_date: str | None = None,
) -> np.ndarray:
    if half_life_days <= 0:
        raise ValueError("half_life_days must be positive")
    parsed = [date.fromisoformat(str(value)[:10]) for value in dates]
    if not parsed:
        return np.array([], dtype=float)
    reference = date.fromisoformat(reference_date[:10]) if reference_date else max(parsed)
    ages = np.array([max(0, (reference - value).days) for value in parsed], dtype=float)
    return np.exp(-math.log(2) * ages / half_life_days)


def fit_with_weights(model, features, outcomes, weights):
    try:
        model.fit(features, outcomes, sample_weight=weights)
    except (TypeError, ValueError):
        model.fit(features, outcomes, clf__sample_weight=weights)
    return model
