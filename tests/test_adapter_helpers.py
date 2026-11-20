from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pytest

from app import db
from app.adapters import dota, espn_volleyball, moneypuck, ncaa_volleyball, nhl, pandascore, tennis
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


def test_pandascore_refresh_ingests_cs2_with_title_and_teams(conn, monkeypatch):
    start = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat().replace("+00:00", "Z")
    match = {
        "id": 555,
        "begin_at": start,
        "number_of_games": 3,
        "league": {"name": "ESL Pro League"},
        "serie": {"full_name": "ESL Pro League Season 21"},
        "opponents": [
            {"opponent": {"id": 11, "name": "Team Alpha", "acronym": "TA"}},
            {"opponent": {"id": 12, "name": "Team Beta", "acronym": "TB"}},
        ],
    }

    def fake_get(path, params=None, timeout=25):
        if path == "/csgo/matches/upcoming":
            return [match]
        return []

    monkeypatch.setattr(pandascore, "configured", lambda: True)
    monkeypatch.setattr(pandascore, "_get", fake_get)
    result = pandascore.refresh(conn)

    assert result["inserted"] == 1
    event = conn.execute("SELECT * FROM events WHERE id = 'ps-csgo-555'").fetchone()
    assert event["sport"] == "esports"
    assert event["title"] == "CS2"
    assert event["league"] == "ESL Pro League Season 21"
    teams = {
        row["id"]
        for row in conn.execute("SELECT id FROM teams WHERE id LIKE 'ps-csgo-team-%'")
    }
    assert teams == {"ps-csgo-team-11", "ps-csgo-team-12"}


def test_pandascore_refresh_inserts_past_cs2_result(conn, monkeypatch):
    start = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat().replace("+00:00", "Z")
    match = {
        "id": 777,
        "begin_at": start,
        "number_of_games": 3,
        "status": "finished",
        "league": {"name": "ESL Pro League"},
        "serie": {"full_name": "ESL Pro League Season 21"},
        "opponents": [
            {"opponent": {"id": 21, "name": "Team Alpha", "acronym": "TA"}},
            {"opponent": {"id": 22, "name": "Team Beta", "acronym": "TB"}},
        ],
        "results": [{"team_id": 21, "score": 2}, {"team_id": 22, "score": 0}],
    }

    def fake_get(path, params=None, timeout=25):
        if path == "/csgo/matches/past" and (params or {}).get("page[number]") == 1:
            return [match]
        return []

    monkeypatch.setattr(pandascore, "configured", lambda: True)
    monkeypatch.setattr(pandascore, "_get", fake_get)
    result = pandascore.refresh(conn)

    assert result["inserted"] == 1
    event = conn.execute("SELECT * FROM events WHERE id = 'ps-csgo-777'").fetchone()
    assert event["is_final"] == 1
    assert event["title"] == "CS2"
    assert (event["home_score"], event["away_score"]) == (2, 0)
    assert event["home_team_id"] == "ps-csgo-team-21"
    assert event["away_team_id"] == "ps-csgo-team-22"


def test_tennis_match_files_excludes_doubles_futures_and_old_years(tmp_path):
    (tmp_path / "atp").mkdir()
    (tmp_path / "wta").mkdir()
    for name in ("atp_matches_2024.csv", "atp_matches_2019.csv", "atp_matches_2024_doubles.csv"):
        (tmp_path / "atp" / name).write_text("")
    (tmp_path / "wta" / "wta_matches_2025.csv").write_text("")
    files = tennis._match_files(tmp_path)
    assert [path.name for _, path in files] == ["atp_matches_2024.csv", "wta_matches_2025.csv"]


def test_tennis_score_is_stored_home_first():
    assert tennis.home_first_score("6-2 7-6(4)", True) == "6-2 7-6(4)"
    assert tennis.home_first_score("6-2 7-6(4)", False) == "2-6 6-7(4)"
    assert tennis.home_first_score("6-4 3-6 7-5 RET", False) == "4-6 6-3 5-7 RET"
    assert tennis.home_first_score(None, False) is None


def test_tennis_event_id_and_int_helper():
    row = SimpleNamespace(tourney_id="2024-001", match_num=7, tourney_date=20240115)
    assert tennis._event_id("atp", row) == "tennis-atp-2024-001-7-20240115"
    assert tennis._int(3.0) == 3
    assert tennis._int(float("nan")) is None


def test_nhl_period_scores_skip_shootout():
    plays = [
        {"typeDescKey": "goal", "periodDescriptor": {"number": 1, "periodType": "REG"}, "details": {"eventOwnerTeamId": 1}},
        {"typeDescKey": "goal", "periodDescriptor": {"number": 1, "periodType": "REG"}, "details": {"eventOwnerTeamId": 1}},
        {"typeDescKey": "goal", "periodDescriptor": {"number": 2, "periodType": "REG"}, "details": {"eventOwnerTeamId": 2}},
        {"typeDescKey": "goal", "periodDescriptor": {"number": 5, "periodType": "SO"}, "details": {"eventOwnerTeamId": 2}},
    ]
    periods, first_goal = nhl._period_scores(plays, 1, 2)
    assert first_goal == "nhl-1"
    assert periods == [
        {"period": 1, "home": 2, "away": 0},
        {"period": 2, "home": 0, "away": 1},
    ]


def test_nhl_fetch_game_stats_stores_periods_first_goal_and_shots(conn):
    class FakeClient:
        def _get(self, path):
            if path.endswith("/boxscore"):
                return {
                    "homeTeam": {"id": 1, "sog": 31},
                    "awayTeam": {"id": 2, "sog": 24},
                    "gameOutcome": {"lastPeriodType": "REG"},
                }
            return {
                "plays": [
                    {"typeDescKey": "goal", "periodDescriptor": {"number": 1, "periodType": "REG"}, "details": {"eventOwnerTeamId": 1}},
                    {"typeDescKey": "goal", "periodDescriptor": {"number": 2, "periodType": "REG"}, "details": {"eventOwnerTeamId": 2}},
                    {"typeDescKey": "goal", "periodDescriptor": {"number": 3, "periodType": "REG"}, "details": {"eventOwnerTeamId": 1}},
                ]
            }

    result = nhl.fetch_game_stats(conn, "nhl-123", FakeClient())
    assert result["periods"] == 3
    assert result["first_goal_team_id"] == "nhl-1"
    assert result["regulation"] == [2, 1]
    row = conn.execute("SELECT * FROM hockey_game_stats WHERE event_id = 'nhl-123'").fetchone()
    assert row["home_shots"] == 31
    assert row["away_shots"] == 24
    assert row["last_period_type"] == "REG"


def test_espn_volleyball_ingest_keeps_point_linescores(conn, monkeypatch):
    monkeypatch.setattr(
        espn_volleyball,
        "_get",
        lambda day: {
            "events": [
                {
                    "id": "401",
                    "date": "2026-11-16T17:00Z",
                    "season": {"year": 2026},
                    "competitions": [
                        {
                            "status": {"type": {"completed": True, "state": "post", "name": "STATUS_FINAL"}},
                            "venue": {"fullName": "Test Hall"},
                            "competitors": [
                                {
                                    "homeAway": "home",
                                    "team": {"id": "1", "displayName": "Falcons", "abbreviation": "FAL"},
                                    "score": "3",
                                    "linescores": [
                                        {"displayValue": "25"},
                                        {"displayValue": "22"},
                                        {"displayValue": "25"},
                                        {"displayValue": "25"},
                                    ],
                                },
                                {
                                    "homeAway": "away",
                                    "team": {"id": "2", "displayName": "Eagles", "abbreviation": "EAG"},
                                    "score": "1",
                                    "linescores": [
                                        {"displayValue": "20"},
                                        {"displayValue": "25"},
                                        {"displayValue": "20"},
                                        {"displayValue": "18"},
                                    ],
                                },
                            ],
                        }
                    ],
                }
            ]
        },
    )
    result = espn_volleyball.ingest_day(conn, "20261116")
    assert result["inserted"] == 1
    row = conn.execute("SELECT score_detail FROM events WHERE id = 'espn-vb-401'").fetchone()
    detail = json.loads(row["score_detail"])
    assert detail["linescores"]["home"] == ["25", "22", "25", "25"]
    assert detail["linescores"]["away"] == ["20", "25", "20", "18"]


def test_dota_series_score_waits_for_best_of_three_completion():
    group = [
        {"start_time": 1, "radiant_team_id": 1, "dire_team_id": 2, "radiant_win": True, "series_type": 1},
    ]
    _, home, away, wins, complete = dota._series_score(group)
    assert (home, away, wins) == (1, 2, {1: 1, 2: 0})
    assert complete is False

    group.append(
        {"start_time": 2, "radiant_team_id": 2, "dire_team_id": 1, "radiant_win": False, "series_type": 1}
    )
    _, home, away, wins, complete = dota._series_score(group)
    assert wins == {1: 2, 2: 0}
    assert complete is True


def test_dota_find_events_returns_fixture_and_series_rows(conn):
    now = db.utcnow()
    with db.tx(conn):
        for event_id, source in (("ps-dota-1", "pandascore"), ("dota-series-1", "opendota")):
            conn.execute(
                "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (event_id, "esports", "Dota 2", now, "dota-1", "dota-2", "final", 1, source, now, now),
            )
    start = datetime.fromisoformat(now.replace("Z", "+00:00"))
    rows = dota._find_events(conn, "dota-1", "dota-2", start)
    assert {row["id"] for row in rows} == {"ps-dota-1", "dota-series-1"}


def test_dota_write_result_orientates_to_fixture_home_and_away(conn):
    now = db.utcnow()
    with db.tx(conn):
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) "
            "VALUES ('e1','esports','Dota 2',?, 'dota-2','dota-1','scheduled',0,'opendota',?,?)",
            (now, now, now),
        )
    event = conn.execute("SELECT * FROM events WHERE id = 'e1'").fetchone()
    result = dota._write_result(
        conn, event, 1, 2, {1: 2, 2: 0}, True, '{"games": 2}', now
    )
    assert result == "updated"
    row = conn.execute("SELECT home_score, away_score, is_final FROM events WHERE id = 'e1'").fetchone()
    assert (row["home_score"], row["away_score"], row["is_final"]) == (0, 2, 1)


def test_poisson_cdf_and_model_output_shape():
    assert poisson._poisson_cdf(0, 0) == 1.0
    assert poisson._poisson_cdf(0, 2) == pytest.approx(np.exp(-2))
    x = np.zeros((2, len(poisson.HOCKEY_FEATURES)))
    probs = poisson.PoissonTotalsModel().predict_proba(x)
    assert probs.shape == (2, 2)
    assert np.all((probs >= 0.02) & (probs <= 0.98))
    assert np.allclose(probs.sum(axis=1), 1.0)
