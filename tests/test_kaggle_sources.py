from __future__ import annotations

from datetime import date

from scripts import kaggle_source_export as export


def _match(day, home, away, home_score, away_score, sport="soccer", event_id=None):
    return {
        "event_id": event_id or f"{sport}-{day}-{home}-{away}",
        "sport": sport,
        "league": "Test League",
        "country": "Testland",
        "date": date.fromisoformat(day),
        "season": day[:4],
        "home_team": home,
        "away_team": away,
        "home_team_id": f"t-{home}",
        "away_team_id": f"t-{away}",
        "home_score": home_score,
        "away_score": away_score,
        "neutral_site": 0,
    }


def test_first_match_has_no_history_features():
    rows = export.build_rows([_match("2024-08-01", "a", "b", 2, 0)])
    row = rows[0]
    assert row["elo_diff"] == 0
    assert row["form5_diff"] is None
    assert row["win_rate_diff"] is None
    assert row["rest_diff"] == 0
    assert row["matches_diff"] == 0
    assert row["target_home_win"] == 1
    assert row["target_result"] == "H"


def test_later_matches_do_not_change_earlier_features():
    matches = [
        _match("2024-08-01", "a", "b", 2, 0),
        _match("2024-08-08", "b", "a", 1, 1),
        _match("2024-08-15", "a", "b", 0, 3),
    ]
    before = export.build_rows(matches)
    after = export.build_rows(matches + [_match("2024-08-22", "a", "b", 5, 0)])
    assert after[: len(before)] == before


def test_form_and_elo_use_only_prior_results():
    matches = [
        _match("2024-08-01", "a", "b", 3, 0),
        _match("2024-08-08", "a", "b", 0, 1),
        _match("2024-08-15", "a", "b", 2, 2),
    ]
    rows = export.build_rows(matches)
    third = rows[2]
    assert third["form5_diff"] == 0.0
    assert third["form10_diff"] == 0.0
    assert third["elo_home"] > 1500
    assert third["elo_away"] < 1500
    assert third["elo_diff"] > 0
    assert third["matches_diff"] == 0
    assert third["target_result"] == "D"
    assert third["target_home_win"] == 0


def test_splits_are_chronological():
    matches = [
        _match("2021-05-01", "a", "b", 1, 0),
        _match("2022-05-01", "a", "b", 1, 0),
        _match("2023-05-01", "a", "b", 1, 0),
    ]
    rows = export.build_rows(matches)
    assert [row["split"] for row in rows] == ["train", "val", "test"]


def test_baseball_tie_is_dropped():
    rows = export.build_rows([_match("2024-05-01", "a", "b", 2, 2, sport="baseball")])
    assert rows == []


def test_validate_flags_duplicates():
    matches = [_match("2024-08-01", "a", "b", 1, 0), _match("2024-08-01", "a", "b", 1, 0)]
    rows = export.build_rows(matches)
    problems = export.validate(rows)
    assert any("duplicate event_id" in problem for problem in problems)


def test_validate_accepts_historical_dates():
    rows = export.build_rows([_match("1966-10-15", "a", "b", 20, 18, sport="handball")])
    assert export.validate(rows) == []


def test_coverage_tiers():
    assert export.coverage_tier(25000, 12) == "A"
    assert export.coverage_tier(6000, 6) == "B"
    assert export.coverage_tier(600, 3) == "C"


def test_draw_moves_elo_toward_the_middle():
    matches = [
        _match("2024-08-01", "a", "b", 2, 2),
        _match("2024-08-08", "a", "b", 2, 2),
    ]
    rows = export.build_rows(matches)
    assert rows[0]["target_result"] == "D"
    assert rows[0]["target_home_win"] == 0
    assert abs(rows[1]["elo_diff"]) < 5


def test_hbl_row_parses_fixture():
    fixture = {
        "fixtureId": "fx1",
        "startTimeUTC": None,
        "startTimeLocal": "2025-06-08T13:00:00",
        "status": {"value": "CONFIRMED"},
        "competitors": [
            {"isHome": True, "name": "A", "score": "25", "entityId": "e1"},
            {"isHome": False, "name": "B", "score": "35", "entityId": "e2"},
        ],
    }
    row = export._hbl_row(fixture, "HBL", "Germany", 2024)
    assert row["season"] == "2024-2025"
    assert (row["home_score"], row["away_score"]) == (25, 35)
    assert row["home_team_id"] == "hbl-e1"
    assert row["sport"] == "handball"


def test_hbl_row_skips_unplayed_fixture():
    fixture = {
        "fixtureId": "fx2",
        "startTimeUTC": "2026-12-01T18:00:00",
        "status": {"value": "SCHEDULED"},
        "competitors": [
            {"isHome": True, "name": "A", "score": None, "entityId": "e1"},
            {"isHome": False, "name": "B", "score": None, "entityId": "e2"},
        ],
    }
    assert export._hbl_row(fixture, "HBL", "Germany", 2026) is None


def test_ehf_row_parses_finished_match():
    match = {
        "isFinished": True,
        "matchID": "m1",
        "comp": {"name": "EHF Champions League Men", "seasonName": "2025/26"},
        "homeTeam": {"team": {"id": "h1", "name": "Barca"}, "score": {"goals": 37}},
        "guestTeam": {"team": {"id": "g1", "name": "Kiel"}, "score": {"goals": 34}},
        "venue": {"date": {"utc": "2026-06-14T16:00:00Z"}},
    }
    row = export._ehf_row(match, "2025-26")
    assert row["season"] == "2025-26"
    assert (row["home_score"], row["away_score"]) == (37, 34)
    assert row["home_team_id"] == "ehf-h1"
    assert row["league"] == "EHF Champions League Men"


def test_ehf_row_skips_unfinished_match():
    assert export._ehf_row({"isFinished": False}, "2025-26") is None


def test_advanced_team_features_use_prior_matches():
    matches = [
        _match("2024-08-01", "a", "b", 4, 1),
        _match("2024-08-08", "a", "b", 2, 2),
        _match("2024-08-15", "a", "b", 1, 0),
    ]
    rows = export.build_rows(matches)
    assert rows[0]["home_cold"] == 1
    assert rows[0]["away_cold"] == 1
    assert rows[0]["margin_diff"] is None
    assert rows[2]["home_cold"] == 1
    assert rows[2]["margin_diff"] > 0
    assert rows[2]["games_last_7_diff"] == 0
    assert rows[2]["games_last_14_diff"] == 0
    assert rows[2]["win_streak_diff"] == 0


def test_win_streak_uses_actual_results():
    matches = [
        _match("2024-08-01", "a", "b", 2, 0),
        _match("2024-08-08", "a", "b", 1, 0),
        _match("2024-08-15", "a", "b", 0, 1),
    ]
    rows = export.build_rows(matches)
    assert rows[2]["win_streak_diff"] == 2


def test_soccer_shot_form_is_causal():
    first = _match("2024-08-01", "a", "b", 2, 0)
    first.update({"home_sot": 6, "away_sot": 2, "home_corners": 7, "away_corners": 3})
    second = _match("2024-08-08", "a", "b", 1, 1)
    second.update({"home_sot": 4, "away_sot": 5, "home_corners": 2, "away_corners": 6})
    rows = export.build_rows([first, second])
    assert rows[1]["form_sot_diff"] == 4.0
    assert rows[1]["form_corners_diff"] == 4.0


def test_baseball_starter_rest_and_record():
    first = _match("2024-04-01", "a", "b", 5, 2, sport="baseball")
    first.update({"home_starter": "p1", "away_starter": "p2"})
    second = _match("2024-04-06", "a", "b", 3, 4, sport="baseball")
    second.update({"home_starter": "p1", "away_starter": "p3"})
    rows = export.build_rows([first, second])
    assert rows[1]["home_starter_rest"] == 5
    assert rows[1]["home_starter_win_rate"] == 1.0
    assert rows[1]["away_starter_win_rate"] is None


def test_nfl_rest_and_weather_fields():
    game = _match("2024-09-08", "a", "b", 24, 17, sport="americanfootball")
    game.update(
        {
            "home_rest": 10,
            "away_rest": 4,
            "div_game": 1,
            "roof_dome": 1,
            "surface_grass": 0,
            "temp_f": 72,
            "wind_mph": 8,
        }
    )
    row = export.build_rows([game])[0]
    assert row["rest_diff"] == 6
    assert row["div_game"] == 1
    assert row["roof_dome"] == 1
    assert row["temp_f"] == 72
