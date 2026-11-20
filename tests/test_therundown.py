import json
from datetime import datetime, timedelta, timezone

import pytest

from app import db
from app.adapters import therundown


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(therundown.time, "sleep", lambda *_: None)


def _event(event_id, home, away, hours=24, status="STATUS_SCHEDULED", winner_home=0, winner_away=0):
    start = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat().replace("+00:00", "Z")
    return {
        "event_id": event_id,
        "event_date": start,
        "teams": [
            {"name": home, "is_home": True},
            {"name": away, "is_away": True},
        ],
        "score": {
            "event_status": status,
            "winner_home": winner_home,
            "winner_away": winner_away,
        },
    }


def _seed_players(conn):
    now = db.utcnow()
    with db.tx(conn):
        for tid, name in (("p1", "Jannik Sinner"), ("p2", "Carlos Alcaraz"), ("p3", "Novak Djokovic")):
            conn.execute(
                "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES (?,?,?,?,NULL,?,?)",
                (tid, "tennis", "ATP", name, "sackmann", now),
            )


def test_refresh_inserts_singles_and_skips_doubles(conn, monkeypatch):
    _seed_players(conn)
    events = [
        _event("e1", "Jannik Sinner", "Carlos Alcaraz"),
        _event("e2", "Granollers/Zeballos", "Bolelli/Vavassori"),
    ]
    monkeypatch.setattr(therundown, "configured", lambda: True)
    monkeypatch.setattr(therundown, "_events", lambda sport_id, day: events if sport_id == 38 else [])

    result = therundown.refresh(conn, days=0, days_back=0)

    assert result["inserted"] == 1
    assert result["skipped"] == 1
    row = conn.execute("SELECT * FROM events WHERE id = 'rundown-e1'").fetchone()
    assert row["home_team_id"] == "p1"
    assert row["away_team_id"] == "p2"
    assert row["is_final"] == 0
    assert row["source"] == "therundown"


def test_refresh_settles_finished_event(conn, monkeypatch):
    _seed_players(conn)
    monkeypatch.setattr(therundown, "configured", lambda: True)
    monkeypatch.setattr(
        therundown,
        "_events",
        lambda sport_id, day: [_event("e3", "Novak Djokovic", "Carlos Alcaraz")] if sport_id == 38 else [],
    )
    therundown.refresh(conn, days=0)

    monkeypatch.setattr(
        therundown,
        "_events",
        lambda sport_id, day: [
            _event("e3", "Novak Djokovic", "Carlos Alcaraz", status="STATUS_FINAL", winner_home=1)
        ]
        if sport_id == 38
        else [],
    )
    result = therundown.refresh(conn, days=0)

    assert result["updated"] == 1
    row = conn.execute("SELECT * FROM events WHERE id = 'rundown-e3'").fetchone()
    assert row["is_final"] == 1
    assert (row["home_score"], row["away_score"]) == (1, 0)
    assert json.loads(row["score_detail"])["status"] == "STATUS_FINAL"


def test_set_detail_uses_period_games():
    assert therundown._set_detail(
        {"score_home_by_period": [6, 4, 7], "score_away_by_period": [3, 6, 5]}
    ) == "6-3 4-6 7-5"
    assert therundown._set_detail({"score_home_by_period": [], "score_away_by_period": []}) is None
    assert therundown._set_detail({"score_home_by_period": [6, None], "score_away_by_period": [3, 4]}) == "6-3"


def test_refresh_stores_period_scores_as_set_detail(conn, monkeypatch):
    _seed_players(conn)
    monkeypatch.setattr(therundown, "configured", lambda: True)
    scheduled = _event("e4", "Jannik Sinner", "Carlos Alcaraz")
    monkeypatch.setattr(
        therundown, "_events", lambda sport_id, day: [scheduled] if sport_id == 38 else []
    )
    therundown.refresh(conn, days=0)

    final = _event("e4", "Jannik Sinner", "Carlos Alcaraz", status="STATUS_FINAL", winner_home=1)
    final["score"].update(
        {"score_home_by_period": [6, 4, 7], "score_away_by_period": [3, 6, 5]}
    )
    monkeypatch.setattr(
        therundown, "_events", lambda sport_id, day: [final] if sport_id == 38 else []
    )
    result = therundown.refresh(conn, days=0)

    assert result["updated"] == 1
    row = conn.execute("SELECT score_detail FROM events WHERE id = 'rundown-e4'").fetchone()
    assert row["score_detail"] == "6-3 4-6 7-5"


def test_refresh_skips_match_already_ingested_from_odds_feed(conn, monkeypatch):
    _seed_players(conn)
    now = db.utcnow()
    start = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat().replace("+00:00", "Z")
    with db.tx(conn):
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) "
            "VALUES ('odds-1','tennis','ATP',?,'p1','p2','scheduled',0,'the-odds-api',?,?)",
            (start, now, now),
        )
    monkeypatch.setattr(therundown, "configured", lambda: True)
    monkeypatch.setattr(
        therundown,
        "_events",
        lambda sport_id, day: [_event("e1", "Jannik Sinner", "Carlos Alcaraz")] if sport_id == 38 else [],
    )

    result = therundown.refresh(conn, days=0, days_back=0)

    assert result["inserted"] == 0
    assert result["skipped"] == 1
    assert conn.execute("SELECT COUNT(*) AS n FROM events WHERE sport = 'tennis'").fetchone()["n"] == 1


def test_refresh_updates_prior_day_final(conn, monkeypatch):
    _seed_players(conn)
    now = db.utcnow()
    start = (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat().replace("+00:00", "Z")
    with db.tx(conn):
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) "
            "VALUES ('rundown-e9','tennis','ATP',?,'p1','p2','scheduled',0,'therundown',?,?)",
            (start, now, now),
        )
    monkeypatch.setattr(therundown, "configured", lambda: True)
    monkeypatch.setattr(
        therundown,
        "_events",
        lambda sport_id, day: [
            _event("e9", "Jannik Sinner", "Carlos Alcaraz", hours=-30, status="STATUS_FINAL", winner_home=1)
        ]
        if sport_id == 38
        else [],
    )

    result = therundown.refresh(conn, days=0, days_back=1)

    assert result["updated"] == 1
    row = conn.execute("SELECT is_final, home_score, away_score FROM events WHERE id = 'rundown-e9'").fetchone()
    assert row["is_final"] == 1
    assert (row["home_score"], row["away_score"]) == (1, 0)
