import json
from datetime import datetime, timedelta, timezone

from app import db
from app.services import insights


def _seed_hockey(conn):
    now = db.utcnow()
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat().replace("+00:00", "Z")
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
        conn.execute(
            "INSERT INTO feature_snapshots (id, event_id, sport, model_version, features_json, created_at) VALUES ('s1','f1','hockey','v1',?,?)",
            (json.dumps({"home_gf_avg": 3.5, "home_ga_avg": 2.0, "away_gf_avg": 2.5, "away_ga_avg": 3.0}), now),
        )
        conn.execute(
            "INSERT INTO predictions (id, event_id, sport, market, selection, probability, confidence, model_version, feature_snapshot_id, status, created_at, published_at) "
            "VALUES ('p1','f1','hockey','moneyline','home',0.6,0.2,'v1','s1','published',?,?)",
            (now, now),
        )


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
    probs = [item["probability"] for item in derived["items"]]
    assert all(0.0 <= p <= 1.0 for p in probs)
    # home scores 2+ must be less likely than home scores 1+
    assert probs[1] < probs[0]
    assert derived["expected_goals"]["home"] > derived["expected_goals"]["away"]


def test_derived_items_mark_what_happened(conn):
    _seed_hockey(conn)
    with db.tx(conn):
        conn.execute("UPDATE events SET is_final = 1, status = 'final', home_score = 4, away_score = 1 WHERE id = 'f1'")
    derived = insights.derived_insights(conn, "f1")
    flags = {item["label"]: item["actual"] for item in derived["items"]}
    assert flags["Bruins scores 1+"] is True
    assert flags["Bruins scores 2+"] is True
    assert flags["Rangers scores 1+"] is True
    assert flags["Rangers scores 2+"] is False
    assert {item["scope"] for item in derived["items"]} == {"team"}
    assert {item["subject"] for item in derived["items"]} == {"Bruins", "Rangers"}
    assert insights.event_insights(conn, "f1")["derived"] == derived


def test_tennis_set_probabilities(conn):
    now = db.utcnow()
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat().replace("+00:00", "Z")
    with db.tx(conn):
        for tid, name in (("A", "Alcaraz"), ("B", "Tiafoe")):
            conn.execute(
                "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES (?,?,?,?,NULL,?,?)",
                (tid, "tennis", "ATP", name, "sackmann", now),
            )
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) "
            "VALUES ('t1','tennis','ATP',?,'A','B','scheduled',0,'the-odds-api',?,?)",
            (future, now, now),
        )
        conn.execute(
            "INSERT INTO predictions (id, event_id, sport, market, selection, probability, confidence, model_version, status, created_at, published_at) "
            "VALUES ('p1','t1','tennis','moneyline','home',0.8,0.6,'v1','published',?,?)",
            (now, now),
        )
    data = insights.event_insights(conn, "t1")
    items = {item["label"]: item["probability"] for item in data["derived"]["items"]}
    assert items["Alcaraz wins at least 1 set"] > 0.8
    assert 0.0 < items["Alcaraz wins 2 sets"] < items["Alcaraz wins at least 1 set"]
    assert 0.0 < items["Match goes to 3 sets"] <= 0.5
    assert data["h2h"] == []
