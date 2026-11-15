from __future__ import annotations

import math

import numpy as np
from sklearn.metrics import log_loss

from .features import HOCKEY_FEATURES

TOTAL_LINE = 6


def _poisson_cdf(k: float, lam: float) -> float:
    if lam <= 0:
        return 1.0
    return math.exp(-lam) * sum(lam**i / math.factorial(i) for i in range(int(k) + 1))


class PoissonTotalsModel:
    """Total goals as the sum of two independent Poisson rates, shrunk to the league mean."""

    def __init__(self) -> None:
        self.alpha = 1.0
        self.league_mean = 5.7
        self.index = {name: i for i, name in enumerate(HOCKEY_FEATURES)}

    def _base(self, x: np.ndarray) -> np.ndarray:
        i = self.index
        return 0.5 * (x[:, i["home_gf_avg"]] + x[:, i["away_ga_avg"]]) + 0.5 * (
            x[:, i["away_gf_avg"]] + x[:, i["home_ga_avg"]]
        )

    def _probs(self, x: np.ndarray) -> np.ndarray:
        lam = self.alpha * self._base(x) + (1 - self.alpha) * self.league_mean
        return np.array([1 - _poisson_cdf(TOTAL_LINE - 1, float(v)) for v in lam])

    def fit(self, x: np.ndarray, y: np.ndarray) -> "PoissonTotalsModel":
        base = self._base(x)
        self.league_mean = float(np.mean(base))
        best = (float("inf"), 1.0)
        for alpha in np.linspace(0.0, 1.0, 21):
            self.alpha = float(alpha)
            loss = float(log_loss(y, self._probs(x), labels=[0, 1]))
            if loss < best[0]:
                best = (loss, float(alpha))
        self.alpha = best[1]
        return self

    def predict_proba(self, x: np.ndarray) -> np.ndarray:
        p = np.clip(self._probs(x), 0.02, 0.98)
        return np.column_stack([1 - p, p])
