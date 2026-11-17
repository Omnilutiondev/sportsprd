from __future__ import annotations

import math

GLICKO_FEATURES = [
    "glicko_diff",
    "glicko_home",
    "glicko_away",
    "glicko_rd_diff",
    "glicko_expected",
]

SCALE = 173.7178


class Glicko2:
    def __init__(
        self,
        tau: float = 0.5,
        default_rating: float = 1500.0,
        default_rd: float = 350.0,
        default_sigma: float = 0.06,
    ):
        self.tau = tau
        self.default_rating = default_rating
        self.default_rd = default_rd
        self.default_sigma = default_sigma
        self.players: dict[str, list[float]] = {}

    def rating(self, key: str) -> tuple[float, float]:
        value = self.players.setdefault(
            key, [self.default_rating, self.default_rd, self.default_sigma]
        )
        return value[0], value[1]

    @staticmethod
    def _g(phi: float) -> float:
        return 1.0 / math.sqrt(1.0 + 3.0 * phi * phi / (math.pi * math.pi))

    @staticmethod
    def _expected(mu: float, opponent_mu: float, opponent_phi: float) -> float:
        return 1.0 / (1.0 + math.exp(-Glicko2._g(opponent_phi) * (mu - opponent_mu)))

    def _volatility(self, phi: float, v: float, delta: float, sigma: float) -> float:
        a = math.log(sigma * sigma)

        def f(x: float) -> float:
            exponential = math.exp(x)
            numerator = exponential * (delta * delta - phi * phi - v - exponential)
            denominator = 2.0 * (phi * phi + v + exponential) ** 2
            return numerator / denominator - (x - a) / (self.tau * self.tau)

        epsilon = 1e-6
        lower = a
        if delta * delta > phi * phi + v:
            upper = math.log(delta * delta - phi * phi - v)
        else:
            upper = a - self.tau
        f_lower, f_upper = f(lower), f(upper)
        while abs(upper - lower) > epsilon:
            middle = lower + (lower - upper) * f_lower / (f_upper - f_lower)
            f_middle = f(middle)
            if f_middle * f_upper <= 0:
                lower, f_lower = upper, f_upper
            else:
                f_lower *= 0.5
            upper, f_upper = middle, f_middle
        return math.exp(lower / 2.0)

    def update(self, winner: str, loser: str) -> None:
        winner_rating, winner_rd = self.rating(winner)
        loser_rating, loser_rd = self.rating(loser)
        winner_mu = (winner_rating - 1500.0) / SCALE
        winner_phi = winner_rd / SCALE
        loser_mu = (loser_rating - 1500.0) / SCALE
        loser_phi = loser_rd / SCALE

        expected = self._expected(winner_mu, loser_mu, loser_phi)
        g = self._g(loser_phi)
        variance = 1.0 / (g * g * expected * (1.0 - expected))
        delta = variance * g * (1.0 - expected)

        winner_sigma = self.players[winner][2]
        new_sigma = self._volatility(winner_phi, variance, delta, winner_sigma)
        phi_star = math.sqrt(winner_phi * winner_phi + new_sigma * new_sigma)
        new_phi = 1.0 / math.sqrt(1.0 / (phi_star * phi_star) + 1.0 / variance)
        new_mu = winner_mu + new_phi * new_phi * g * (1.0 - expected)
        self.players[winner] = [
            1500.0 + SCALE * new_mu,
            SCALE * new_phi,
            new_sigma,
        ]

        expected_loser = self._expected(loser_mu, winner_mu, winner_phi)
        g_loser = self._g(winner_phi)
        variance_loser = 1.0 / (g_loser * g_loser * expected_loser * (1.0 - expected_loser))
        delta_loser = variance_loser * g_loser * (0.0 - expected_loser)
        loser_sigma = self.players[loser][2]
        new_sigma_loser = self._volatility(
            loser_phi, variance_loser, delta_loser, loser_sigma
        )
        phi_star_loser = math.sqrt(loser_phi * loser_phi + new_sigma_loser * new_sigma_loser)
        new_phi_loser = 1.0 / math.sqrt(1.0 / (phi_star_loser * phi_star_loser) + 1.0 / variance_loser)
        new_mu_loser = loser_mu + new_phi_loser * new_phi_loser * g_loser * (0.0 - expected_loser)
        self.players[loser] = [
            1500.0 + SCALE * new_mu_loser,
            SCALE * new_phi_loser,
            new_sigma_loser,
        ]


def build_glicko_features(events: list[dict]) -> dict[str, dict]:
    """Causal Glicko-2 features keyed by event id."""
    model = Glicko2()
    features: dict[str, dict] = {}
    seen: set[str] = set()
    for event in sorted(events, key=lambda row: row["start_time_utc"]):
        event_id = event["id"]
        if event_id in seen:
            continue
        seen.add(event_id)
        home_id = event["home_team_id"]
        away_id = event["away_team_id"]
        home_rating, home_rd = model.rating(home_id)
        away_rating, away_rd = model.rating(away_id)
        features[event_id] = {
            "glicko_diff": home_rating - away_rating,
            "glicko_home": home_rating,
            "glicko_away": away_rating,
            "glicko_rd_diff": home_rd - away_rd,
            "glicko_expected": 1.0
            / (1.0 + 10 ** (-((home_rating - away_rating) / 400.0))),
        }
        if not event.get("is_final"):
            continue
        home_score = event.get("home_score")
        away_score = event.get("away_score")
        if home_score is None or away_score is None:
            continue
        if int(home_score) == int(away_score):
            continue
        winner, loser = (
            (home_id, away_id)
            if int(home_score) > int(away_score)
            else (away_id, home_id)
        )
        model.update(winner, loser)
    return features


def build_glicko_features_for_sport(events: list[dict], sport: str) -> dict[str, dict]:
    selected = [event for event in events if event.get("sport") == sport]
    return build_glicko_features(selected)
