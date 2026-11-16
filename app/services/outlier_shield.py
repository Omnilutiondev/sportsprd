from __future__ import annotations

import math

from . import sport_profile
from .features import TEAM_SETTINGS

DEFAULT_QUANTILES = {"q90": 0.15, "q95": 0.20, "q99": 0.25}
DEFAULT_DISAGREEMENT = {"watch": 0.10, "volatile": 0.15, "abstain": 0.20}


def _poisson(k: int, lam: float) -> float:
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-lam) * lam**k / math.factorial(k)


def skellam_home_win(lam_home: float, lam_away: float, max_goals: int = 18) -> float:
    """P(home wins) from two independent Poisson scoring rates.

    Hockey is decided after overtime, so half of the regulation draw mass is
    assigned to each side as a neutral overtime approximation.
    """
    home = [_poisson(k, lam_home) for k in range(max_goals + 1)]
    away = [_poisson(k, lam_away) for k in range(max_goals + 1)]
    total = sum(home) * sum(away)
    if total <= 0:
        return 0.5
    win = 0.0
    draw = 0.0
    for h, ph in enumerate(home):
        for a, pa in enumerate(away):
            if h > a:
                win += ph * pa
            elif h == a:
                draw += ph * pa
    return max(0.0, min(1.0, (win + 0.5 * draw) / total))


def _elo_probability(features: dict, sport: str) -> float | None:
    elo_diff = features.get("elo_diff")
    if elo_diff is None:
        return None
    setting = TEAM_SETTINGS.get(sport) or {}
    home_advantage = float(setting.get("home_advantage", 0.0))
    return 1.0 / (1.0 + 10 ** (-((float(elo_diff) + home_advantage) / 400.0)))


def _hockey_rates(features: dict) -> tuple[float, float]:
    home_rate = 0.5 * (features["home_gf_avg"] + features["away_ga_avg"])
    away_rate = 0.5 * (features["away_gf_avg"] + features["home_ga_avg"])
    shrink = 0.7
    league = 2.85
    return (
        shrink * home_rate + (1 - shrink) * league,
        shrink * away_rate + (1 - shrink) * league,
    )


def baseline_probability(sport: str, features: dict) -> tuple[str, float] | None:
    family = sport_profile.baseline_family(sport)
    if family == "skellam":
        try:
            lam_home, lam_away = _hockey_rates(features)
        except KeyError:
            return None
        return family, skellam_home_win(lam_home, lam_away)
    if family == "elo":
        probability = _elo_probability(features, sport)
        return (family, probability) if probability is not None else None
    return None


def _residual_quantiles(conn, sport: str, market: str) -> dict:
    rows = conn.execute(
        "SELECT ABS(probability - outcome) AS residual FROM backtest_predictions "
        "WHERE sport = ? AND market = ? ORDER BY residual",
        (sport, market),
    ).fetchall()
    if len(rows) < 30:
        return dict(DEFAULT_QUANTILES)
    out = {}
    for key, percent in (("q90", 0.90), ("q95", 0.95), ("q99", 0.99)):
        index = min(len(rows) - 1, int(round(percent * (len(rows) - 1))))
        out[key] = float(rows[index]["residual"])
    return out


def _disagreement_thresholds(conn, sport: str) -> dict:
    rows = conn.execute(
        "SELECT disagreement FROM prediction_diagnostics WHERE sport = ? AND disagreement IS NOT NULL ORDER BY disagreement",
        (sport,),
    ).fetchall()
    if len(rows) < 50:
        return dict(DEFAULT_DISAGREEMENT)
    values = [float(row["disagreement"]) for row in rows]
    return {
        "watch": values[int(round(0.90 * (len(values) - 1)))],
        "volatile": values[int(round(0.95 * (len(values) - 1)))],
        "abstain": values[int(round(0.99 * (len(values) - 1)))],
    }


def _flag(disagreement: float | None, lower: float | None, upper: float | None, thresholds: dict) -> str:
    if disagreement is None:
        return "normal"
    if disagreement >= thresholds["abstain"]:
        return "abstain"
    if disagreement >= thresholds["volatile"]:
        return "volatile"
    if disagreement >= thresholds["watch"]:
        return "watch"
    return "normal"


def evaluate(conn, sport: str, market: str, probability: float, features: dict) -> dict:
    quantiles = _residual_quantiles(conn, sport, market)
    thresholds = _disagreement_thresholds(conn, sport)
    baseline = baseline_probability(sport, features)
    if baseline is None:
        return {
            "baseline_family": None,
            "baseline_probability": None,
            "disagreement": None,
            "conformal_lower": None,
            "conformal_upper": None,
            "flag": "normal",
            "components": {"quantiles": quantiles, "disagreement_thresholds": thresholds},
        }
    family, base = baseline
    disagreement = abs(float(probability) - base)
    lower = max(0.0, float(probability) - quantiles["q90"])
    upper = min(1.0, float(probability) + quantiles["q90"])
    return {
        "baseline_family": family,
        "baseline_probability": round(base, 4),
        "disagreement": round(disagreement, 4),
        "conformal_lower": round(lower, 4),
        "conformal_upper": round(upper, 4),
        "flag": _flag(disagreement, lower, upper, thresholds),
        "components": {"quantiles": quantiles, "disagreement_thresholds": thresholds},
    }
