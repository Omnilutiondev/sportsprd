from __future__ import annotations

from app.adapters import hockey_europe
from app.services import tennis_geo


def test_tennis_geo_maps_major_tournaments():
    assert tennis_geo.classify("Roland Garros") == ("Europe", "FR")
    assert tennis_geo.classify("Australian Open") == ("Australia", "AU")
    assert tennis_geo.classify("Us Open") == ("US", "US")
    assert tennis_geo.classify("Nitto ATP Finals - Group Stage: A at B") == (
        "Europe",
        "IT",
    )
    assert tennis_geo.classify("LP Open by IND - Round 1: A at B") == ("Global", "CL")
    assert tennis_geo.classify("Unknown Invitational") is None


def test_tennis_geo_refresh_updates_existing_events(conn):
    now = "2026-11-17T00:00:00Z"
    with conn:
        conn.execute(
            "INSERT INTO events (id, sport, league, competition_id, region, start_time_utc, "
            "home_team_id, away_team_id, venue, status, is_final, source, ingested_at, updated_at) "
            "VALUES ('t1','tennis','ATP','atp','Global',?,?,?,?, 'scheduled',0,'test',?,?)",
            (now, "h", "a", "Roland Garros", now, now),
        )
    assert tennis_geo.refresh_event_geo(conn) == 1
    conn.commit()
    row = conn.execute("SELECT region, country FROM events WHERE id = 't1'").fetchone()
    assert dict(row) == {"region": "Europe", "country": "FR"}


def test_liiga_refresh_stores_xg_and_competition(conn, monkeypatch):
    sample = {
        "id": 1,
        "season": 2027,
        "homeTeamName": "HPK",
        "awayTeamName": "TPS",
        "homeTeamId": "1:hpk",
        "awayTeamId": "2:tps",
        "homeTeamGoals": 2,
        "awayTeamGoals": 3,
        "expectedHomeTeamGoals": 2.2,
        "expectedAwayTeamGoals": 3.0,
        "start": "2026-09-01T15:30:00Z",
        "ended": True,
        "finishedType": "ENDED_DURING_REGULAR_GAME_TIME",
        "iceRink": {"name": "Test Rink"},
    }
    monkeypatch.setattr(hockey_europe, "_get", lambda *args, **kwargs: [sample])
    result = hockey_europe.refresh_liiga(conn, now="2026-11-17T00:00:00Z")
    assert result["inserted"] == 5
    row = conn.execute(
        "SELECT competition_id, region, country, league, venue, home_score, away_score, score_detail "
        "FROM events WHERE id = 'liiga-2027-1'"
    ).fetchone()
    assert row["competition_id"] == "liiga"
    assert row["region"] == "Europe"
    assert row["country"] == "FI"
    assert row["league"] == "Liiga"
    assert row["venue"] == "Test Rink"
    assert (row["home_score"], row["away_score"]) == (2, 3)
    assert '"xg_home": 2.2' in row["score_detail"]


def test_del_refresh_converts_local_start_to_utc(conn, monkeypatch):
    sample = {
        "matches": [
            {
                "id": 3939,
                "start_date": "2026-11-17 19:30:00",
                "status": "AFTER_MATCH",
                "home": {"id": 3, "name": "Eisbären Berlin"},
                "guest": {"id": 62, "name": "Dresdner Eislöwen"},
                "results": {
                    "extra_time": False,
                    "shooting": False,
                    "score": {"final": {"score_home": 6, "score_guest": 2}},
                },
            }
        ]
    }
    monkeypatch.setattr(hockey_europe, "_get", lambda *args, **kwargs: sample)
    result = hockey_europe.refresh_del(conn, now="2026-11-17T00:00:00Z")
    assert result["inserted"] == 1
    row = conn.execute(
        "SELECT competition_id, region, country, start_time_utc, home_score, away_score "
        "FROM events WHERE id = 'del-3939'"
    ).fetchone()
    assert row["competition_id"] == "del"
    assert row["region"] == "Europe"
    assert row["country"] == "DE"
    assert row["start_time_utc"] == "2026-11-17T18:30:00Z"
    assert (row["home_score"], row["away_score"]) == (6, 2)


def test_backfill_registers_european_hockey_competitions(conn):
    with conn:
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, "
            "status, is_final, source, ingested_at, updated_at) "
            "VALUES ('h1','hockey','SHL','2026-11-17T00:00:00Z','h','a','scheduled',0,'test','x','x')"
        )
    import app.db as db_module

    db_module._backfill_competitions(conn)
    row = conn.execute("SELECT competition_id, region, country FROM events WHERE id='h1'").fetchone()
    assert dict(row) == {"competition_id": "shl", "region": "Europe", "country": "SE"}
    competition = conn.execute("SELECT name, region, country FROM competitions WHERE id='shl'").fetchone()
    assert dict(competition) == {
        "name": "Swedish Hockey League",
        "region": "Europe",
        "country": "SE",
    }
