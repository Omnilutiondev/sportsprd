from __future__ import annotations

import numpy as np
from sklearn.metrics import log_loss


class BlendedModel:
    def __init__(self, models: list, weights: list[float]):
        if len(models) != len(weights) or not models:
            raise ValueError("models and weights must be non-empty and aligned")
        total = float(sum(weights))
        if total <= 0:
            raise ValueError("weights must sum to a positive value")
        self.models = models
        self.weights = [float(weight) / total for weight in weights]

    def predict_proba(self, features) -> np.ndarray:
        probabilities = np.zeros(len(features), dtype=float)
        for model, weight in zip(self.models, self.weights):
            probabilities += weight * model.predict_proba(features)[:, 1]
        return np.column_stack([1 - probabilities, probabilities])


def blend_weights(models: list, features, outcomes, step: float = 0.05) -> tuple[list[float], float]:
    if len(models) != 2:
        raise ValueError("blend_weights currently supports two models")
    probabilities = [model.predict_proba(features)[:, 1] for model in models]
    best_weights = [0.5, 0.5]
    best_loss = float("inf")
    cuts = int(round(1 / step))
    for index in range(cuts + 1):
        weight = index * step
        blended = weight * probabilities[0] + (1 - weight) * probabilities[1]
        loss = float(log_loss(outcomes, blended, labels=[0, 1]))
        if loss < best_loss:
            best_loss = loss
            best_weights = [weight, 1 - weight]
    return best_weights, best_loss
