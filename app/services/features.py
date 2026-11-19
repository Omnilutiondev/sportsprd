from __future__ import annotations

import json
import re

from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime
from statistics import pstdev

HOCKEY_FEATURES = [
    "elo_diff",
    "elo_home",
    "elo_away",
    "form_gf_diff",
    "form_ga_diff",
    "form_total_avg",
    "home_gf_avg",
    "home_ga_avg",
    "away_gf_avg",
    "away_ga_avg",
    "win_rate_diff",
    "rest_diff",
    "home_b2b",
    "away_b2b",
    "gp_season_diff",
    "neutral_site",
    "month",
    "total_line",
    "is_nhl",
    "league_rank",
]

HOCKEY_PRIOR_FEATURES = HOCKEY_FEATURES + [
    "prev_xgoals_pct_diff",
    "prev_corsi_pct_diff",
    "prev_gsae_diff",
    "prev_save_pct_diff",
]

HOCKEY_ADVANCED_FEATURES = HOCKEY_PRIOR_FEATURES + [
    "games_last_7_diff",
    "games_last_14_diff",
    "win_streak_diff",
    "margin_volatility_diff",
]

TOTAL_LINE = 5.5

TENNIS_FEATURES = [
    "elo_diff",
    "elo_home",
    "elo_away",
    "form10_diff",
    "matches_diff",
    "tour_atp",
    "elo_avg",
    "form10_avg",
    "home_cold",
    "away_cold",
    "home_left",
    "away_left",
    "left_matchup",
    "hand_known",
]

TENNIS_ADVANCED_FEATURES = TENNIS_FEATURES + [
    "serve_points_won_diff",
    "first_serve_pct_diff",
    "bp_saved_pct_diff",
    "ace_rate_diff",
    "df_rate_diff",
    "surface_form_diff",
]


@dataclass
class TennisState:
    elo: float = 1500.0
    wins: deque = field(default_factory=lambda: deque(maxlen=10))
    totals: deque = field(default_factory=lambda: deque(maxlen=10))
    serve_won: deque = field(default_factory=lambda: deque(maxlen=10))
    first_serve: deque = field(default_factory=lambda: deque(maxlen=10))
    bp_saved: deque = field(default_factory=lambda: deque(maxlen=10))
    ace_rate: deque = field(default_factory=lambda: deque(maxlen=10))
    df_rate: deque = field(default_factory=lambda: deque(maxlen=10))
    surface_results: dict = field(default_factory=dict)
    matches: int = 0
    last_date: date | None = None


def _tennis_games(score: str | None) -> int | None:
    if not score:
        return None
    text = str(score).upper()
    if any(token in text for token in ("RET", "W/O", "DEF", "ABD")):
        return None
    total = 0
    sets = 0
    for token in text.split():
        match = re.match(r"(\d+)-(\d+)", token)
        if not match:
            continue
        total += int(match.group(1)) + int(match.group(2))
        sets += 1
    return total if sets >= 2 else None


def _average(values, default: float) -> float:
    return sum(values) / len(values) if values else default


def _surface_rate(state: TennisState, surface: str) -> float:
    results = state.surface_results.get(surface) or []
    return sum(results) / len(results) if results else 0.5


def build_tennis_features(
    events: list[dict],
    match_stats: dict | None = None,
    include_advanced: bool = False,
) -> list[dict]:
    """Chronological causal pass for tennis. Home/away are neutral by construction."""
    states: dict[str, TennisState] = {}
    seen: set[str] = set()
    out: list[dict] = []
    stats = match_stats or {}
    k_factor = 32.0

    for ev in events:
        if ev["id"] in seen:
            continue
        seen.add(ev["id"])
        home_id, away_id = ev["home_team_id"], ev["away_team_id"]
        home = states.setdefault(home_id, TennisState())
        away = states.setdefault(away_id, TennisState())
        day = _parse_day(ev["start_time_utc"])
        surface = (ev.get("surface") or "unknown").lower()

        def form(state: TennisState) -> float:
            return sum(state.wins) / len(state.wins) if state.wins else 0.5

        def games_avg(state: TennisState) -> float:
            return sum(state.totals) / len(state.totals) if state.totals else 22.0

        home_hand = (ev.get("home_hand") or "").upper()
        away_hand = (ev.get("away_hand") or "").upper()
        home_left = 1.0 if home_hand == "L" else 0.0
        away_left = 1.0 if away_hand == "L" else 0.0
        hand_known = 1.0 if home_hand in ("L", "R") and away_hand in ("L", "R") else 0.0

        features = {
            "elo_diff": home.elo - away.elo,
            "elo_home": home.elo,
            "elo_away": away.elo,
            "form10_diff": form(home) - form(away),
            "total_games_home": games_avg(home),
            "total_games_away": games_avg(away),
            "total_games_avg": (games_avg(home) + games_avg(away)) / 2,
            "total_games_diff": games_avg(home) - games_avg(away),
            "matches_diff": float(home.matches - away.matches),
            "tour_atp": 1.0 if (ev.get("league") or "").upper() == "ATP" else 0.0,
            "elo_avg": (home.elo + away.elo) / 2,
            "form10_avg": (form(home) + form(away)) / 2,
            "home_cold": 1.0 if home.matches < 5 else 0.0,
            "away_cold": 1.0 if away.matches < 5 else 0.0,
            "home_left": home_left,
            "away_left": away_left,
            "left_matchup": home_left * away_left,
            "hand_known": hand_known,
        }
        if include_advanced:
            features.update(
                {
                    "serve_points_won_diff": _average(home.serve_won, 0.62)
                    - _average(away.serve_won, 0.62),
                    "first_serve_pct_diff": _average(home.first_serve, 0.60)
                    - _average(away.first_serve, 0.60),
                    "bp_saved_pct_diff": _average(home.bp_saved, 0.60)
                    - _average(away.bp_saved, 0.60),
                    "ace_rate_diff": _average(home.ace_rate, 0.05)
                    - _average(away.ace_rate, 0.05),
                    "df_rate_diff": _average(home.df_rate, 0.05)
                    - _average(away.df_rate, 0.05),
                    "surface_form_diff": _surface_rate(home, surface)
                    - _surface_rate(away, surface),
                }
            )

        record = {
            "event_id": ev["id"],
            "sport": "tennis",
            "start_time_utc": ev["start_time_utc"],
            "home_team_id": home_id,
            "away_team_id": away_id,
            "features": features,
            "is_final": bool(ev.get("is_final")),
            "home_win": None,
        }

        if ev.get("is_final") and ev.get("home_score") is not None:
            home_won = 1 if int(ev["home_score"]) > int(ev["away_score"]) else 0
            record["home_win"] = home_won
            expected = 1.0 / (1.0 + 10 ** (-((home.elo - away.elo) / 400.0)))
            home.elo += k_factor * (home_won - expected)
            away.elo -= k_factor * (home_won - expected)
            home.wins.append(home_won)
            away.wins.append(1 - home_won)
            total = int(ev["home_score"]) + int(ev["away_score"])
            home.totals.append(float(total))
            away.totals.append(float(total))
            home.matches += 1
            away.matches += 1
            home.last_date = away.last_date = day
            if include_advanced:
                for player_id, state, won in (
                    (home_id, home, home_won),
                    (away_id, away, 1 - home_won),
                ):
                    row = stats.get((ev["id"], player_id))
                    if row:
                        serve_points = float(row.get("serve_points") or 0)
                        if serve_points:
                            state.serve_won.append(
                                (float(row.get("first_won") or 0) + float(row.get("second_won") or 0))
                                / serve_points
                            )
                            state.first_serve.append(float(row.get("first_in") or 0) / serve_points)
                            state.ace_rate.append(float(row.get("aces") or 0) / serve_points)
                            state.df_rate.append(float(row.get("double_faults") or 0) / serve_points)
                        bp_faced = float(row.get("bp_faced") or 0)
                        if bp_faced:
                            state.bp_saved.append(float(row.get("bp_saved") or 0) / bp_faced)
                    state.surface_results.setdefault(surface, deque(maxlen=10)).append(won)

        out.append(record)
    return out


@dataclass
class TeamState:
    elo: float = 1500.0
    games: deque = field(default_factory=lambda: deque(maxlen=10))
    dates: deque = field(default_factory=lambda: deque(maxlen=20))
    streak: int = 0
    last_date: date | None = None
    season: str | None = None
    season_games: int = 0


def _parse_day(value: str) -> date:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).date()


def _expected(home_elo: float, away_elo: float, home_advantage: float) -> float:
    return 1.0 / (1.0 + 10 ** (-((home_elo + home_advantage) - away_elo) / 400.0))


def _hockey_league_rank(league: str | None) -> float:
    name = (league or "").upper()
    if name == "NHL":
        return 1.0
    if name in ("SHL", "LIIGA", "DEL"):
        return 2.0
    if name == "AIHL":
        return 3.0
    return 0.0


def build_hockey_features(
    events: list[dict],
    include_advanced: bool = False,
    team_codes: dict | None = None,
    season_stats: dict | None = None,
) -> list[dict]:
    """Chronological causal feature pass. Events must be sorted by start time."""
    states: dict[str, TeamState] = {}
    out: list[dict] = []
    seen: set[str] = set()
    k_factor = 6.0
    home_advantage = 60.0
    codes = team_codes or {}
    season_values = season_stats or {}

    for ev in events:
        if ev["id"] in seen:
            continue
        seen.add(ev["id"])
        home_id = ev["home_team_id"]
        away_id = ev["away_team_id"]
        home = states.setdefault(home_id, TeamState())
        away = states.setdefault(away_id, TeamState())
        day = _parse_day(ev["start_time_utc"])
        season = ev.get("season") or ""

        for state in (home, away):
            if state.season != season:
                state.elo = 1500.0 + 0.75 * (state.elo - 1500.0)
                state.season = season
                state.season_games = 0

        def form(state: TeamState, idx: int) -> float:
            if not state.games:
                return 2.7 if idx == 0 else 2.9
            return sum(g[idx] for g in state.games) / len(state.games)

        def win_rate(state: TeamState) -> float:
            if not state.games:
                return 0.5
            return sum(1 for g in state.games if g[2] > g[3]) / len(state.games)

        def total_avg(state: TeamState) -> float:
            if not state.games:
                return 5.7
            return sum(g[2] + g[3] for g in state.games) / len(state.games)

        rest_home = (day - home.last_date).days if home.last_date else 7
        rest_away = (day - away.last_date).days if away.last_date else 7

        def games_last(state: TeamState, days: int) -> int:
            return sum(1 for played in state.dates if 0 < (day - played).days <= days)

        def margin_volatility(state: TeamState) -> float:
            margins = [game[2] - game[3] for game in state.games]
            return pstdev(margins) if len(margins) >= 2 else 0.0

        features = {
            "elo_diff": home.elo - away.elo,
            "elo_home": home.elo,
            "elo_away": away.elo,
            "form_gf_diff": form(home, 2) - form(away, 2),
            "form_ga_diff": form(home, 3) - form(away, 3),
            "form_total_avg": (total_avg(home) + total_avg(away)) / 2,
            "home_gf_avg": form(home, 2),
            "home_ga_avg": form(home, 3),
            "away_gf_avg": form(away, 2),
            "away_ga_avg": form(away, 3),
            "win_rate_diff": win_rate(home) - win_rate(away),
            "rest_diff": float(min(rest_home, 30) - min(rest_away, 30)),
            "home_b2b": 1.0 if rest_home == 1 else 0.0,
            "away_b2b": 1.0 if rest_away == 1 else 0.0,
            "gp_season_diff": float(home.season_games - away.season_games),
            "neutral_site": 0.0,
            "month": float(day.month),
            "total_line": TOTAL_LINE,
            "is_nhl": 1.0 if (ev.get("league") or "").upper() == "NHL" else 0.0,
            "league_rank": _hockey_league_rank(ev.get("league")),
        }
        if include_advanced:
            season_start = None
            season_text = str(season or "")
            if len(season_text) >= 4 and season_text[:4].isdigit():
                season_start = int(season_text[:4])
            prior = season_values.get(
                (season_start - 1 if season_start else None, codes.get(home_id)), {}
            )
            prior_away = season_values.get(
                (season_start - 1 if season_start else None, codes.get(away_id)), {}
            )
            features.update(
                {
                    "games_last_7_diff": float(games_last(home, 7) - games_last(away, 7)),
                    "games_last_14_diff": float(games_last(home, 14) - games_last(away, 14)),
                    "win_streak_diff": float(home.streak - away.streak),
                    "margin_volatility_diff": margin_volatility(home)
                    - margin_volatility(away),
                    "prev_xgoals_pct_diff": float(prior.get("xgoals_pct") or 0.5)
                    - float(prior_away.get("xgoals_pct") or 0.5),
                    "prev_corsi_pct_diff": float(prior.get("corsi_pct") or 0.5)
                    - float(prior_away.get("corsi_pct") or 0.5),
                    "prev_gsae_diff": float(prior.get("gsae") or 0.0)
                    - float(prior_away.get("gsae") or 0.0),
                    "prev_save_pct_diff": float(prior.get("save_pct") or 0.9)
                    - float(prior_away.get("save_pct") or 0.9),
                }
            )

        record = {
            "event_id": ev["id"],
            "sport": "hockey",
            "start_time_utc": ev["start_time_utc"],
            "season": season,
            "home_team_id": home_id,
            "away_team_id": away_id,
            "features": features,
            "is_final": bool(ev.get("is_final")),
            "home_win": None,
            "total_goals": None,
        }

        if ev.get("is_final") and ev.get("home_score") is not None:
            home_goals = int(ev["home_score"])
            away_goals = int(ev["away_score"])
            home_won = 1 if home_goals > away_goals else 0
            record["home_win"] = home_won
            record["total_goals"] = home_goals + away_goals

            expected = _expected(home.elo, away.elo, home_advantage)
            home.elo += k_factor * (home_won - expected)
            away.elo -= k_factor * (home_won - expected)
            home.games.append((day, home_won, home_goals, away_goals))
            away.games.append((day, 1 - home_won, away_goals, home_goals))
            home.last_date = away.last_date = day
            home.dates.append(day)
            away.dates.append(day)
            home.streak = home.streak + 1 if home_won else 0
            away.streak = away.streak + 1 if not home_won else 0
            home.season_games += 1
            away.season_games += 1

        out.append(record)
    return out


TEAM_FEATURES = [
    "elo_diff",
    "elo_home",
    "elo_away",
    "form5_diff",
    "form10_diff",
    "win_rate_diff",
    "rest_diff",
    "matches_diff",
    "margin_diff",
    "neutral_site",
    "month",
    "home_cold",
    "away_cold",
]

TEAM_ADVANCED_FEATURES = TEAM_FEATURES + [
    "games_last_7_diff",
    "games_last_14_diff",
    "win_streak_diff",
    "margin_volatility_diff",
]

TEAM_SETTINGS = {
    "volleyball": {"k": 24.0, "home_advantage": 40.0, "neutral": False, "total_default": 4.0},
    "esports": {"k": 24.0, "home_advantage": 0.0, "neutral": True, "total_default": 2.4},
}

TOTAL_FEATURES = TEAM_FEATURES + ["total_avg_home", "total_avg_away", "total_avg", "total_avg_diff"]
TENNIS_TOTAL_FEATURES = TENNIS_FEATURES + [
    "total_games_home",
    "total_games_away",
    "total_games_avg",
    "total_games_diff",
]


@dataclass
class GenericTeamState:
    elo: float = 1500.0
    wins: deque = field(default_factory=lambda: deque(maxlen=10))
    totals: deque = field(default_factory=lambda: deque(maxlen=10))
    margins: deque = field(default_factory=lambda: deque(maxlen=10))
    dates: deque = field(default_factory=lambda: deque(maxlen=20))
    streak: int = 0
    last_date: date | None = None
    matches: int = 0


def build_team_features(
    events: list[dict], sport: str, include_advanced: bool = False
) -> list[dict]:
    """Causal Elo and form pass for sports with a simple home/away result."""
    settings = TEAM_SETTINGS[sport]
    k_factor = settings["k"]
    home_advantage = settings["home_advantage"]
    default_neutral = settings["neutral"]
    states: dict[str, GenericTeamState] = {}
    seen: set[str] = set()
    out: list[dict] = []

    for ev in events:
        if ev["id"] in seen:
            continue
        seen.add(ev["id"])
        home_id, away_id = ev["home_team_id"], ev["away_team_id"]
        home = states.setdefault(home_id, GenericTeamState())
        away = states.setdefault(away_id, GenericTeamState())
        day = _parse_day(ev["start_time_utc"])

        def form(state: GenericTeamState, window: int | None = None) -> float:
            games = list(state.wins)
            if window:
                games = games[-window:]
            return sum(games) / len(games) if games else 0.5

        rest_home = (day - home.last_date).days if home.last_date else 7
        rest_away = (day - away.last_date).days if away.last_date else 7
        default_total = settings["total_default"]

        def total_avg(state: GenericTeamState) -> float:
            return sum(state.totals) / len(state.totals) if state.totals else default_total

        def margin_avg(state: GenericTeamState) -> float:
            return sum(state.margins) / len(state.margins) if state.margins else 0.0

        def games_last(state: GenericTeamState, days: int) -> int:
            return sum(1 for played in state.dates if 0 < (day - played).days <= days)

        def margin_volatility(state: GenericTeamState) -> float:
            return pstdev(state.margins) if len(state.margins) >= 2 else 0.0

        neutral = default_neutral
        if ev.get("score_detail"):
            try:
                neutral = bool(json.loads(ev["score_detail"]).get("neutral_site", default_neutral))
            except (TypeError, ValueError):
                pass

        features = {
            "elo_diff": home.elo - away.elo,
            "elo_home": home.elo,
            "elo_away": away.elo,
            "form5_diff": form(home, 5) - form(away, 5),
            "form10_diff": form(home) - form(away),
            "win_rate_diff": form(home) - form(away),
            "rest_diff": float(min(rest_home, 21) - min(rest_away, 21)),
            "matches_diff": float(home.matches - away.matches),
            "margin_diff": margin_avg(home) - margin_avg(away),
            "neutral_site": 1.0 if neutral else 0.0,
            "month": float(day.month),
            "home_cold": 1.0 if home.matches < 5 else 0.0,
            "away_cold": 1.0 if away.matches < 5 else 0.0,
            "total_avg_home": total_avg(home),
            "total_avg_away": total_avg(away),
            "total_avg": (total_avg(home) + total_avg(away)) / 2,
            "total_avg_diff": total_avg(home) - total_avg(away),
        }
        if include_advanced:
            features.update(
                {
                    "games_last_7_diff": float(games_last(home, 7) - games_last(away, 7)),
                    "games_last_14_diff": float(games_last(home, 14) - games_last(away, 14)),
                    "win_streak_diff": float(home.streak - away.streak),
                    "margin_volatility_diff": margin_volatility(home)
                    - margin_volatility(away),
                }
            )

        record = {
            "event_id": ev["id"],
            "sport": sport,
            "start_time_utc": ev["start_time_utc"],
            "home_team_id": home_id,
            "away_team_id": away_id,
            "features": features,
            "is_final": bool(ev.get("is_final")),
            "home_win": None,
        }

        if ev.get("is_final") and ev.get("home_score") is not None and ev.get("away_score") is not None:
            home_won = 1 if int(ev["home_score"]) > int(ev["away_score"]) else 0
            record["home_win"] = home_won
            expected = _expected(home.elo, away.elo, 0.0 if neutral else home_advantage)
            home.elo += k_factor * (home_won - expected)
            away.elo -= k_factor * (home_won - expected)
            home.wins.append(home_won)
            away.wins.append(1 - home_won)
            total = int(ev["home_score"]) + int(ev["away_score"])
            margin = int(ev["home_score"]) - int(ev["away_score"])
            home.totals.append(float(total))
            away.totals.append(float(total))
            home.margins.append(float(margin))
            away.margins.append(float(-margin))
            home.matches += 1
            away.matches += 1
            home.last_date = away.last_date = day
            home.dates.append(day)
            away.dates.append(day)
            home.streak = home.streak + 1 if home_won else 0
            away.streak = away.streak + 1 if not home_won else 0

        out.append(record)
    return out
