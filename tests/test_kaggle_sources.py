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


def test_coverage_tiers():
    assert export.coverage_tier(25000, 12) == "A"
    assert export.coverage_tier(6000, 6) == "B"
    assert export.coverage_tier(600, 3) == "C"
