from __future__ import annotations

from datetime import date, datetime, timezone
from types import SimpleNamespace

import numpy as np
import pytest

from app.adapters import moneypuck, ncaa_volleyball, pandascore, tennis
from app.services import poisson


def test_moneypuck_season_year_rolls_over_in_september():
    assert moneypuck.season_year(date(2026, 8, 31)) == 2025
    assert moneypuck.season_year(date(2026, 9, 1)) == 2026


def test_moneypuck_team_stats_reads_five_on_five_rows(monkeypatch):
    monkeypatch.setattr(
        moneypuck,
        "_rows",
        lambda name, season: [
            {
                "situation": "5on5",
                "team": "NJD",
                "name": "New Jersey Devils",
                "games_played": "10",
                "xGoalsPercentage": "0.55",
                "corsiPercentage": "0.53",
                "fenwickPercentage": "0.52",
                "xGoalsFor": "20",
                "xGoalsAgainst": "18",
                "goalsFor": "21",
                "goalsAgainst": "19",
            },
            {"situation": "all", "team": "NJD"},
        ],
    )
    teams = moneypuck.team_stats(2026)
    assert teams["NJD"]["xgoals_pct"] == 0.55
    assert teams["NJD"]["corsi_pct"] == 0.53
    assert teams["NJD"]["games_played"] == 10.0


def test_moneypuck_goalie_stats_keeps_busiest_goalie(monkeypatch):
    monkeypatch.setattr(
        moneypuck,
        "_rows",
        lambda name, season: [
            {"situation": "all", "team": "NJD", "name": "Starter", "games_played": "30", "xGoals": "70", "goals": "62", "ongoal": "800"},
            {"situation": "all", "team": "NJD", "name": "Backup", "games_played": "8", "xGoals": "20", "goals": "18", "ongoal": "200"},
        ],
    )
    goalies = moneypuck.goalie_stats(2026)
    assert goalies["NJD"]["name"] == "Starter"
    assert goalies["NJD"]["gsae"] == 8.0
    assert goalies["NJD"]["save_pct"] == 0.9225


def test_moneypuck_refresh_stores_both_facts(conn, monkeypatch):
    monkeypatch.setattr(moneypuck, "team_stats", lambda season: {"NJD": {"name": "Devils"}})
    monkeypatch.setattr(moneypuck, "goalie_stats", lambda season: {"NJD": {"name": "Goalie"}})
    result = moneypuck.refresh(conn)
    assert result["teams"] == 1
    rows = conn.execute("SELECT key FROM board_facts WHERE key LIKE 'moneypuck%'").fetchall()
    assert {row["key"] for row in rows} == {"moneypuck_team_stats", "moneypuck_goalie_stats"}


def test_ncaa_slug_and_percentage_value():
    assert ncaa_volleyball._slug("Louisville Cardinals") == "louisvillecardinals"
    assert ncaa_volleyball._value({"Pct.": "54.2%"}, "Pct.") == 54.2
    assert ncaa_volleyball._value({"Per Set": "2.1"}, "Per Set") == 2.1
    assert ncaa_volleyball._value({}, "Pct.") is None


def test_pandascore_resolves_exact_and_contained_names():
    lookup = {"teamspirit": "t1", "spirit": "t2", "nigma": "t3"}
    assert pandascore._resolve(lookup, "Team Spirit") == "t1"
    assert pandascore._resolve(lookup, "Spirit") == "t2"
    assert pandascore._resolve(lookup, "Unknown") is None


def test_pandascore_match_helpers():
    match = {
        "number_of_games": 3,
        "begin_at": "2026-11-16T12:00:00Z",
        "serie": {"full_name": "The International"},
    }
    assert pandascore._best_of(match) == "Bo3"
    assert pandascore._league(match) == "The International"
    assert pandascore._start(match) == datetime(2026, 11, 16, 12, tzinfo=timezone.utc)
    assert pandascore._start({"begin_at": "not-a-date"}) is None


def test_tennis_match_files_excludes_doubles_futures_and_old_years(tmp_path):
    (tmp_path / "atp").mkdir()
    (tmp_path / "wta").mkdir()
    for name in ("atp_matches_2024.csv", "atp_matches_2019.csv", "atp_matches_2024_doubles.csv"):
        (tmp_path / "atp" / name).write_text("")
    (tmp_path / "wta" / "wta_matches_2025.csv").write_text("")
    files = tennis._match_files(tmp_path)
    assert [path.name for _, path in files] == ["atp_matches_2024.csv", "wta_matches_2025.csv"]


def test_tennis_event_id_and_int_helper():
    row = SimpleNamespace(tourney_id="2024-001", match_num=7, tourney_date=20240115)
    assert tennis._event_id("atp", row) == "tennis-atp-2024-001-7-20240115"
    assert tennis._int(3.0) == 3
    assert tennis._int(float("nan")) is None


def test_poisson_cdf_and_model_output_shape():
    assert poisson._poisson_cdf(0, 0) == 1.0
    assert poisson._poisson_cdf(0, 2) == pytest.approx(np.exp(-2))
    x = np.zeros((2, len(poisson.HOCKEY_FEATURES)))
    probs = poisson.PoissonTotalsModel().predict_proba(x)
    assert probs.shape == (2, 2)
    assert np.all((probs >= 0.02) & (probs <= 0.98))
    assert np.allclose(probs.sum(axis=1), 1.0)
