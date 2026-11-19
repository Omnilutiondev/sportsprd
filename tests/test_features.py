import pytest

from app.services.features import (
    TENNIS_FEATURES,
    build_hockey_features,
    build_tennis_features,
)


def _tennis_event(eid, day, home, away, hs=None, as_=None, final=False):
    return {
        "id": eid,
        "sport": "tennis",
        "league": "ATP",
        "start_time_utc": f"{day}T12:00:00Z",
        "home_team_id": home,
        "away_team_id": away,
        "home_score": hs,
        "away_score": as_,
        "is_final": final,
    }


def test_tennis_features_exclude_rest():
    assert "rest_diff" not in TENNIS_FEATURES


def test_tennis_elo_is_causal_and_cold_start_flags():
    events = [
        _tennis_event("t1", "2026-01-01", "A", "B", 1, 0, final=True),
        _tennis_event("t2", "2026-01-02", "A", "B"),
    ]
    records = build_tennis_features(events)
    assert records[0]["features"]["home_cold"] == 1.0
    assert records[0]["features"]["elo_home"] == 1500.0
    assert records[1]["features"]["elo_home"] > 1500.0  # sees t1, not its own result
    assert records[1]["features"]["elo_diff"] > 0


def test_tennis_state_updates_after_result():
    events = [
        _tennis_event("t1", "2026-01-01", "A", "B", 1, 0, final=True),
        _tennis_event("t2", "2026-01-02", "C", "D", 1, 0, final=True),
        _tennis_event("t3", "2026-01-03", "A", "B"),
    ]
    records = build_tennis_features(events)
    assert records[2]["features"]["elo_home"] > records[0]["features"]["elo_home"]
    assert records[2]["features"]["form10_diff"] > 0


def test_tennis_hand_features_use_known_values_only():
    known = _tennis_event("t1", "2026-01-01", "A", "B")
    known["home_hand"], known["away_hand"] = "L", "R"
    unknown = _tennis_event("t2", "2026-01-02", "C", "D")
    records = build_tennis_features([known, unknown])
    assert records[0]["features"]["home_left"] == 1.0
    assert records[0]["features"]["away_left"] == 0.0
    assert records[0]["features"]["left_matchup"] == 0.0
    assert records[0]["features"]["hand_known"] == 1.0
    assert records[1]["features"]["hand_known"] == 0.0
    assert records[1]["features"]["home_left"] == 0.0


def _event(eid, day, home, away, hs=None, as_=None, final=False):
    return {
        "id": eid,
        "sport": "hockey",
        "season": "20262027",
        "start_time_utc": f"{day}T00:00:00Z",
        "home_team_id": home,
        "away_team_id": away,
        "home_score": hs,
        "away_score": as_,
        "is_final": final,
    }


def test_first_game_uses_priors_and_no_future_information():
    events = [
        _event("e1", "2026-10-01", "A", "B"),
        _event("e2", "2026-10-02", "A", "B", 4, 2, final=True),
        _event("e3", "2026-10-03", "A", "B"),
    ]
    records = build_hockey_features(events)
    assert records[0]["features"]["elo_diff"] == 0.0
    assert records[0]["features"]["rest_diff"] == 0.0

    # e2 is evaluated before its own result updates state
    assert records[1]["features"]["elo_home"] == 1500.0
    assert records[1]["features"]["win_rate_diff"] == 0.0

    # e3 sees e2's outcome: home elo up, away elo down, form differs
    assert records[2]["features"]["elo_home"] > 1500.0
    assert records[2]["features"]["elo_away"] < 1500.0
    assert records[2]["features"]["win_rate_diff"] > 0


def test_upcoming_games_carry_no_labels():
    events = [_event("e1", "2026-10-01", "A", "B", 3, 1, final=True), _event("e2", "2026-10-05", "A", "B")]
    records = build_hockey_features(events)
    assert records[1]["is_final"] is False
    assert records[1]["home_win"] is None
    assert records[1]["total_goals"] is None


def test_duplicate_event_id_is_ignored():
    events = [_event("e1", "2026-10-01", "A", "B", 4, 1, final=True), _event("e1", "2026-10-01", "A", "B", 4, 1, final=True)]
    records = build_hockey_features(events)
    assert len(records) == 1


def test_final_without_scores_does_not_update_state():
    events = [_event("e1", "2026-10-01", "A", "B", final=True), _event("e2", "2026-10-03", "A", "B")]
    records = build_hockey_features(events)
    assert records[1]["features"]["elo_home"] == 1500.0
    assert records[1]["features"]["win_rate_diff"] == 0.0


def test_season_rollover_regresses_elo_toward_mean():
    first = _event("e1", "2026-10-01", "A", "B", 5, 1, final=True)
    first["season"] = "20252026"
    second = _event("e2", "2026-10-03", "A", "B")
    second["season"] = "20262027"
    records = build_hockey_features([first, second])
    elo_after_win = 1500 + 6 * (1 - 1 / (1 + 10 ** (-60 / 400)))
    expected = 1500 + 0.75 * (elo_after_win - 1500)
    assert records[1]["features"]["elo_home"] == pytest.approx(expected, rel=1e-6)


def test_back_to_back_sets_rest_and_flags():
    events = [
        _event("e1", "2026-10-01", "A", "B", 3, 2, final=True),
        _event("e2", "2026-10-02", "A", "B"),
    ]
    records = build_hockey_features(events)
    assert records[1]["features"]["rest_diff"] == 0.0
    assert records[1]["features"]["home_b2b"] == 1.0
    assert records[1]["features"]["away_b2b"] == 1.0


def test_hockey_league_rank_encodes_competition_strength():
    nhl = _event("e1", "2026-10-01", "A", "B")
    nhl["league"] = "NHL"
    shl = _event("e2", "2026-10-01", "C", "D")
    shl["league"] = "SHL"
    other = _event("e3", "2026-10-01", "E", "F")
    other["league"] = "ECHL"
    records = build_hockey_features([nhl, shl, other])
    assert records[0]["features"]["is_nhl"] == 1.0
    assert records[0]["features"]["league_rank"] == 1.0
    assert records[1]["features"]["is_nhl"] == 0.0
    assert records[1]["features"]["league_rank"] == 2.0
    assert records[2]["features"]["league_rank"] == 0.0


def test_features_are_finite():
    events = [_event("e1", "2026-10-01", "A", "B"), _event("e2", "2026-10-02", "C", "D", 2, 3, final=True)]
    for record in build_hockey_features(events):
        for value in record["features"].values():
            assert isinstance(value, float)
            assert value == value  # not NaN
