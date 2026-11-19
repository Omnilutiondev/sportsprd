import json
from datetime import datetime, timedelta, timezone

import pytest

from app import db
from app.services import insights


def _future() -> str:
    return (datetime.now(timezone.utc) + timedelta(days=1)).isoformat().replace("+00:00", "Z")


def _diagnostics(conn, prediction_id, event_id, sport, lean, confidence):
    now = db.utcnow()
    conn.execute(
        "INSERT OR REPLACE INTO prediction_diagnostics "
        "(prediction_id, event_id, sport, market, flag, lean, lean_confidence, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (prediction_id, event_id, sport, "moneyline", "ok", lean, confidence, now, now),
    )


def _assert_sorted(items):
    probabilities = [item["probability"] for item in items]
    assert probabilities == sorted(probabilities, reverse=True)


def _seed_hockey(conn, lean="home", confidence=0.55, with_snapshot=True):
    now = db.utcnow()
    future = _future()
    past = [
        ("h1", "2026-01-01T00:00:00Z", 4, 2),
        ("h2", "2026-02-01T00:00:00Z", 1, 3),
    ]
    with db.tx(conn):
        for tid, name, abbr in (("A", "Bruins", "BOS"), ("B", "Rangers", "NYR"), ("C", "Islanders", "NYI")):
            conn.execute(
                "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES (?,?,?,?,?,?,?)",
                (tid, "hockey", "NHL", name, abbr, "nhl", now),
            )
        for eid, start, hs, as_ in past:
            conn.execute(
                "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, home_score, away_score, is_final, source, ingested_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (eid, "hockey", "NHL", start, "A", "B", "final", hs, as_, 1, "nhl", now, now),
            )
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) "
            "VALUES ('f1','hockey','NHL',?,'A','B','scheduled',0,'nhl',?,?)",
            (future, now, now),
        )
        if with_snapshot:
            conn.execute(
                "INSERT INTO feature_snapshots (id, event_id, sport, model_version, features_json, created_at) VALUES ('s1','f1','hockey','v1',?,?)",
                (json.dumps({"home_gf_avg": 3.5, "home_ga_avg": 2.0, "away_gf_avg": 2.5, "away_ga_avg": 3.0}), now),
            )
        conn.execute(
            "INSERT INTO predictions (id, event_id, sport, market, selection, probability, confidence, model_version, feature_snapshot_id, status, created_at, published_at) "
            "VALUES ('p1','f1','hockey','moneyline','home',0.6,0.2,'v1',?,'published',?,?)",
            ("s1" if with_snapshot else None, now, now),
        )
        _diagnostics(conn, "p1", "f1", "hockey", lean, confidence)


def test_hockey_insights_h2h_form_and_thresholds(conn):
    _seed_hockey(conn)
    data = insights.event_insights(conn, "f1")
    assert data["event"]["home"] == "Bruins"
    assert len(data["h2h"]) == 2
    assert data["h2h"][0]["date"] == "2026-02-01"
    assert len(data["form"]["home"]) == 2
    assert data["form"]["home"][0]["result"] in ("W", "L", "D")
    derived = data["derived"]
    assert derived["kind"] == "team_goals"
    _assert_sorted(derived["items"])
    assert all(0.0 <= item["probability"] <= 1.0 for item in derived["items"])
    items = {item["label"]: item for item in derived["items"]}
    expected = {
        "Bruins wins",
        "Rangers wins",
        "Draw after 60 minutes",
        "Both teams score",
        "Total goals over 5.5",
        "Total goals under 5.5",
        "Bruins scores 1+",
        "Bruins scores 2+",
        "Rangers scores 1+",
        "Rangers scores 2+",
        "Bruins wins by 2+",
        "Rangers wins by 2+",
    }
    assert expected <= set(items)
    assert items["Bruins scores 1+"]["probability"] > items["Bruins scores 2+"]["probability"]
    assert items["Rangers scores 1+"]["probability"] > items["Rangers scores 2+"]["probability"]
    assert items["Bruins wins"]["probability"] == pytest.approx(0.6)
    assert items["Rangers wins"]["probability"] == pytest.approx(0.4)
    assert derived["expected_goals"]["home"] > derived["expected_goals"]["away"]
    assert derived["lean"] == "home"
    assert derived["lean_confidence"] == pytest.approx(0.55)
    assert items["Bruins wins"]["lean_aligned"] is True
    assert items["Bruins wins"]["lean"] == "home"
    assert items["Rangers wins"]["lean_aligned"] is False
    assert items["Rangers wins"]["lean"] is None
    assert items["Both teams score"]["lean_aligned"] is False


def test_derived_items_mark_what_happened(conn):
    _seed_hockey(conn)
    with db.tx(conn):
        conn.execute("UPDATE events SET is_final = 1, status = 'final', home_score = 4, away_score = 1 WHERE id = 'f1'")
    derived = insights.derived_insights(conn, "f1")
    items = {item["label"]: item for item in derived["items"]}
    assert items["Bruins scores 1+"]["actual"] is True
    assert items["Bruins scores 2+"]["actual"] is True
    assert items["Rangers scores 1+"]["actual"] is True
    assert items["Rangers scores 2+"]["actual"] is False
    assert items["Bruins wins"]["actual"] is True
    assert items["Rangers wins"]["actual"] is False
    assert items["Bruins wins by 2+"]["actual"] is True
    assert items["Rangers wins by 2+"]["actual"] is False
    assert items["Both teams score"]["actual"] is True
    assert items["Total goals over 5.5"]["actual"] is False
    assert items["Total goals under 5.5"]["actual"] is True
    assert items["Draw after 60 minutes"]["actual"] is None
    assert {item["scope"] for item in derived["items"]} == {"team", "match"}
    assert {item["subject"] for item in derived["items"]} == {"Bruins", "Rangers", None}
    _assert_sorted(derived["items"])
    assert insights.event_insights(conn, "f1")["derived"] == derived


def test_hockey_without_feature_snapshot_keeps_published_wins(conn):
    _seed_hockey(conn, with_snapshot=False)
    derived = insights.derived_insights(conn, "f1")
    assert derived["kind"] == "team_goals"
    items = {item["label"]: item for item in derived["items"]}
    assert set(items) == {"Bruins wins", "Rangers wins"}
    assert items["Bruins wins"]["probability"] == pytest.approx(0.6)
    _assert_sorted(derived["items"])
    assert "expected_goals" not in derived


def test_hockey_period_first_goal_and_shot_outcomes(conn):
    _seed_hockey(conn)
    now = db.utcnow()
    with db.tx(conn):
        conn.execute(
            "UPDATE events SET is_final = 1, status = 'final', home_score = 4, away_score = 1 WHERE id = 'f1'"
        )
        conn.execute(
            "INSERT INTO hockey_game_stats "
            "(event_id, period_scores, first_goal_team_id, home_shots, away_shots, "
            "regulation_home_score, regulation_away_score, last_period_type, source, updated_at) "
            "VALUES ('f1', ?, 'A', 32, 24, 4, 1, 'REG', 'nhl-api', ?)",
            (
                json.dumps(
                    [
                        {"period": 1, "home": 2, "away": 0},
                        {"period": 2, "home": 1, "away": 1},
                        {"period": 3, "home": 1, "away": 0},
                    ]
                ),
                now,
            ),
        )
        conn.execute(
            "INSERT INTO hockey_game_stats "
            "(event_id, period_scores, first_goal_team_id, home_shots, away_shots, "
            "regulation_home_score, regulation_away_score, last_period_type, source, updated_at) "
            "VALUES ('h1', '[]', 'A', 30, 28, 4, 2, 'REG', 'nhl-api', ?)",
            (now,),
        )
    derived = insights.derived_insights(conn, "f1")
    items = {item["label"]: item for item in derived["items"]}
    expected = {
        "First period: Bruins",
        "First period: Rangers",
        "First period draw",
        "First period total over 1.5",
        "First period total under 1.5",
        "First goal: Bruins",
        "First goal: Rangers",
        "Bruins 30+ shots",
        "Rangers 30+ shots",
        "Total shots over 60.5",
        "Total shots under 60.5",
    }
    assert expected <= set(items)
    assert items["First period: Bruins"]["actual"] is True
    assert items["First period: Rangers"]["actual"] is False
    assert items["First period draw"]["actual"] is False
    assert items["First period total over 1.5"]["actual"] is True
    assert items["First period total under 1.5"]["actual"] is False
    assert items["First goal: Bruins"]["actual"] is True
    assert items["First goal: Rangers"]["actual"] is False
    assert items["Draw after 60 minutes"]["actual"] is False
    assert items["Bruins 30+ shots"]["actual"] is True
    assert items["Rangers 30+ shots"]["actual"] is False
    assert items["Total shots over 60.5"]["actual"] is False
    assert items["Total shots under 60.5"]["actual"] is True
    assert derived["period_scores"][0] == {"period": 1, "home": 2, "away": 0}
    assert derived["expected_shots"]["home"] > 0
    _assert_sorted(derived["items"])


def _seed_tennis(conn, score_detail="6-2 7-6(4)", home_score=1, away_score=0, lean="home", confidence=0.4):
    now = db.utcnow()
    future = _future()
    with db.tx(conn):
        for tid, name in (("A", "Alcaraz"), ("B", "Tiafoe")):
            conn.execute(
                "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES (?,?,?,?,NULL,?,?)",
                (tid, "tennis", "ATP", name, "sackmann", now),
            )
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, home_score, away_score, is_final, score_detail, source, ingested_at, updated_at) "
            "VALUES ('t1','tennis','ATP',?,'A','B','final',?,?,1,?,'the-odds-api',?,?)",
            (future, home_score, away_score, score_detail, now, now),
        )
        conn.execute(
            "INSERT INTO predictions (id, event_id, sport, market, selection, probability, confidence, model_version, status, created_at, published_at) "
            "VALUES ('p1','t1','tennis','moneyline','home',0.8,0.6,'v1','published',?,?)",
            (now, now),
        )
        _diagnostics(conn, "p1", "t1", "tennis", lean, confidence)


def test_tennis_set_probabilities_and_actuals(conn):
    _seed_tennis(conn)
    data = insights.event_insights(conn, "t1")
    derived = data["derived"]
    items = {item["label"]: item for item in derived["items"]}
    expected = {
        "Alcaraz wins",
        "Tiafoe wins",
        "Alcaraz wins 2-0",
        "Alcaraz wins 2-1",
        "Tiafoe wins 2-0",
        "Tiafoe wins 2-1",
        "Alcaraz wins at least 1 set",
        "Tiafoe wins at least 1 set",
    }
    assert expected <= set(items)
    assert items["Alcaraz wins at least 1 set"]["probability"] > 0.8
    assert 0.0 < items["Alcaraz wins 2-0"]["probability"] < items["Alcaraz wins at least 1 set"]["probability"]
    # score_detail and the winner columns now agree that the home player won 2-0.
    assert items["Alcaraz wins"]["actual"] is True
    assert items["Tiafoe wins"]["actual"] is False
    assert items["Alcaraz wins 2-0"]["actual"] is True
    assert items["Alcaraz wins 2-1"]["actual"] is False
    assert items["Tiafoe wins 2-0"]["actual"] is False
    assert items["Tiafoe wins 2-1"]["actual"] is False
    assert items["Alcaraz wins at least 1 set"]["actual"] is True
    assert items["Tiafoe wins at least 1 set"]["actual"] is False
    _assert_sorted(derived["items"])
    assert items["Alcaraz wins"]["lean_aligned"] is True
    assert items["Alcaraz wins"]["lean"] == "home"
    assert items["Tiafoe wins"]["lean_aligned"] is False
    assert items["Tiafoe wins"]["lean"] is None
    assert data["h2h"] == []


def test_tennis_winner_actual_without_set_detail(conn):
    _seed_tennis(
        conn,
        score_detail='{"source": "therundown", "status": "STATUS_FINAL"}',
        home_score=0,
        away_score=1,
    )
    derived = insights.derived_insights(conn, "t1")
    assert derived and derived["items"]
    items = {item["label"]: item for item in derived["items"]}
    assert items["Tiafoe wins"]["actual"] is True
    assert items["Alcaraz wins"]["actual"] is False
    assert items["Alcaraz wins 2-0"]["actual"] is None
    assert items["Alcaraz wins 2-1"]["actual"] is None


def test_tennis_set_actuals_use_full_set_counts(conn):
    _seed_tennis(conn, score_detail="6-2 3-6 7-5", home_score=2, away_score=1)
    derived = insights.derived_insights(conn, "t1")
    items = {item["label"]: item for item in derived["items"]}
    assert items["Alcaraz wins"]["actual"] is True
    assert items["Alcaraz wins 2-1"]["actual"] is True
    assert items["Alcaraz wins 2-0"]["actual"] is False


def test_tennis_set_counts_parse_score_detail():
    assert insights._tennis_set_counts("6-2 7-6(4)") == (2, 0)
    assert insights._tennis_set_counts("6-2 3-6 7-5") == (2, 1)
    assert insights._tennis_set_counts("6-7(4) 6-4 6-3") == (2, 1)
    assert insights._tennis_set_counts("2-0 sets") == (2, 0)
    assert insights._tennis_set_counts("W/O") is None
    assert insights._tennis_set_counts("6-5 RET") is None
    assert insights._tennis_set_counts(None) is None


def _seed_volleyball(conn, lean="home", confidence=0.3):
    now = db.utcnow()
    future = _future()
    detail = json.dumps({"sets": [3, 1]})
    with db.tx(conn):
        for tid, name in (("A", "Falcons"), ("B", "Eagles")):
            conn.execute(
                "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES (?,?,?,?,NULL,?,?)",
                (tid, "volleyball", "NCAA", name, "espn", now),
            )
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, home_score, away_score, is_final, score_detail, source, ingested_at, updated_at) "
            "VALUES ('v1','volleyball','NCAA',?,'A','B','final',3,1,1,?,'espn',?,?)",
            (future, detail, now, now),
        )
        conn.execute(
            "INSERT INTO predictions (id, event_id, sport, market, selection, probability, confidence, model_version, status, created_at, published_at) "
            "VALUES ('p1','v1','volleyball','moneyline','home',0.72,0.3,'v1','published',?,?)",
            (now, now),
        )
        _diagnostics(conn, "p1", "v1", "volleyball", lean, confidence)


def test_volleyball_expanded_set_markets(conn):
    _seed_volleyball(conn)
    derived = insights.derived_insights(conn, "v1")
    items = {item["label"]: item for item in derived["items"]}
    expected = {
        "Falcons wins",
        "Eagles wins",
        "Falcons wins 3-0",
        "Falcons wins 3-1",
        "Falcons wins 3-2",
        "Eagles wins 3-0",
        "Eagles wins 3-1",
        "Eagles wins 3-2",
        "Match goes 4 sets",
        "Match goes 5 sets",
        "Both teams win at least 1 set",
    }
    assert expected <= set(items)
    assert items["Falcons wins"]["probability"] == pytest.approx(0.72)
    assert items["Falcons wins"]["actual"] is True
    assert items["Eagles wins"]["actual"] is False
    assert items["Falcons wins 3-1"]["actual"] is True
    assert items["Falcons wins 3-0"]["actual"] is False
    assert items["Falcons wins 3-2"]["actual"] is False
    assert items["Eagles wins 3-1"]["actual"] is False
    assert items["Match goes 4 sets"]["actual"] is True
    assert items["Match goes 5 sets"]["actual"] is False
    assert items["Both teams win at least 1 set"]["actual"] is True
    _assert_sorted(derived["items"])
    assert items["Falcons wins"]["lean_aligned"] is True
    assert items["Eagles wins"]["lean_aligned"] is False
    assert items["Match goes 4 sets"]["lean_aligned"] is False


def test_volleyball_point_linescores_drive_first_set_and_totals(conn):
    _seed_volleyball(conn)
    with db.tx(conn):
        conn.execute(
            "UPDATE events SET score_detail = ? WHERE id = 'v1'",
            (
                json.dumps(
                    {
                        "sets": [3, 1],
                        "linescores": {
                            "home": ["25", "22", "25", "25"],
                            "away": ["20", "25", "20", "18"],
                        },
                    }
                ),
            ),
        )
    derived = insights.derived_insights(conn, "v1")
    items = {item["label"]: item for item in derived["items"]}
    assert items["First set: Falcons"]["actual"] is True
    assert items["First set: Eagles"]["actual"] is False
    assert items["Total points over 139.5"]["actual"] is True
    assert items["Total points under 139.5"]["actual"] is False
    assert derived["expected_points"] > 139.5
    _assert_sorted(derived["items"])


def _seed_esports(conn, best_of="Bo3", home_maps=2, away_maps=1, lean="away", confidence=0.25):
    now = db.utcnow()
    future = _future()
    detail = json.dumps({"best_of": best_of})
    with db.tx(conn):
        for tid, name in (("A", "Team A"), ("B", "Team B")):
            conn.execute(
                "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES (?,?,?,?,NULL,?,?)",
                (tid, "esports", "Dota 2", name, "pandascore", now),
            )
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, home_score, away_score, is_final, score_detail, source, ingested_at, updated_at) "
            "VALUES ('e1','esports','Dota 2',?,'A','B','final',?,?,1,?,'pandascore',?,?)",
            (future, home_maps, away_maps, detail, now, now),
        )
        conn.execute(
            "INSERT INTO predictions (id, event_id, sport, market, selection, probability, confidence, model_version, status, created_at, published_at) "
            "VALUES ('p1','e1','esports','moneyline','home',0.65,0.3,'v1','published',?,?)",
            (now, now),
        )
        _diagnostics(conn, "p1", "e1", "esports", lean, confidence)


def test_esports_bo3_expanded_map_markets(conn):
    _seed_esports(conn)
    derived = insights.derived_insights(conn, "e1")
    items = {item["label"]: item for item in derived["items"]}
    expected = {
        "Team A wins",
        "Team B wins",
        "Team A wins 2-0",
        "Team A wins 2-1",
        "Team B wins 2-0",
        "Team B wins 2-1",
        "Series goes 3 maps",
        "Both teams win at least 1 map",
    }
    assert expected <= set(items)
    assert items["Team A wins"]["probability"] == pytest.approx(0.65)
    assert items["Team A wins"]["actual"] is True
    assert items["Team B wins"]["actual"] is False
    assert items["Team A wins 2-1"]["actual"] is True
    assert items["Team A wins 2-0"]["actual"] is False
    assert items["Team B wins 2-1"]["actual"] is False
    assert items["Series goes 3 maps"]["actual"] is True
    assert items["Both teams win at least 1 map"]["actual"] is True
    _assert_sorted(derived["items"])
    assert items["Team B wins"]["lean_aligned"] is True
    assert items["Team B wins"]["lean"] == "away"
    assert items["Team A wins"]["lean_aligned"] is False
    assert items["Series goes 3 maps"]["lean_aligned"] is False


def test_esports_bo5_expanded_map_markets(conn):
    _seed_esports(conn, best_of="Bo5", home_maps=3, away_maps=2, lean="home", confidence=0.2)
    derived = insights.derived_insights(conn, "e1")
    items = {item["label"]: item for item in derived["items"]}
    expected = {
        "Team A wins",
        "Team B wins",
        "Team A wins 3-0",
        "Team A wins 3-1",
        "Team A wins 3-2",
        "Team B wins 3-0",
        "Team B wins 3-1",
        "Team B wins 3-2",
        "Series goes 4 maps",
        "Series goes 5 maps",
        "Both teams win at least 1 map",
    }
    assert expected <= set(items)
    assert items["Team A wins 3-2"]["actual"] is True
    assert items["Team A wins 3-0"]["actual"] is False
    assert items["Team B wins 3-2"]["actual"] is False
    assert items["Series goes 4 maps"]["actual"] is False
    assert items["Series goes 5 maps"]["actual"] is True
    assert items["Both teams win at least 1 map"]["actual"] is True
    _assert_sorted(derived["items"])
    assert items["Team A wins"]["lean_aligned"] is True
    assert items["Team B wins"]["lean_aligned"] is False
