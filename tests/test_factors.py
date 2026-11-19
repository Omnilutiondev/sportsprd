from datetime import datetime, timedelta, timezone

from app import db
from app.services import factors, game


def _iso(delta_days: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=delta_days)).isoformat().replace("+00:00", "Z")


def _team(conn, tid, name, sport, league, abbrev=None):
    with db.tx(conn):
        conn.execute(
            "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES (?,?,?,?,?,?,?)",
            (tid, sport, league, name, abbrev, "test", db.utcnow()),
        )


def _event(conn, eid, sport, start, home, away, final=False, home_score=None, away_score=None, venue=None):
    with db.tx(conn):
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, venue, status, is_final, "
            "home_score, away_score, source, ingested_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                eid,
                sport,
                "Test",
                start,
                home,
                away,
                venue,
                "final" if final else "scheduled",
                1 if final else 0,
                home_score,
                away_score,
                "test",
                db.utcnow(),
                db.utcnow(),
            ),
        )


def _item(data, item_id):
    for section in data["sections"]:
        for item in section["items"]:
            if item["id"] == item_id:
                return item
    return None


def test_market_drift_favours_moving_side(conn):
    _team(conn, "h1", "Home Team", "hockey", "NHL", "NJD")
    _team(conn, "a1", "Away Team", "hockey", "NHL", "NYR")
    _event(conn, "e1", "hockey", _iso(1), "h1", "a1")
    with db.tx(conn):
        for captured, home_price, away_price in (
            ("2026-01-01T00:00:00Z", 1.50, 2.60),
            ("2026-01-02T00:00:00Z", 1.90, 1.95),
        ):
            for side, price in (("Home Team", home_price), ("Away Team", away_price)):
                conn.execute(
                    "INSERT INTO odds_normalized (event_id, provider, market, side, line, decimal_odds, captured_at) "
                    "VALUES ('e1','test','h2h',?,NULL,?,?)",
                    (side, price, captured),
                )
    data = factors.build(conn, "e1", "home")
    item = _item(data, "market_drift")
    assert item["status"] == "favours_away"
    assert "Away Team" in item["detail"]


def test_sub_threshold_market_drift_does_not_score(conn):
    _team(conn, "h1", "Home Team", "hockey", "NHL", "NJD")
    _team(conn, "a1", "Away Team", "hockey", "NHL", "NYR")
    _event(conn, "e1", "hockey", _iso(1), "h1", "a1")
    with db.tx(conn):
        for captured, home_price, away_price in (
            ("2026-01-01T00:00:00Z", 1.95, 1.95),
            ("2026-01-02T00:00:00Z", 1.85, 2.05),
        ):
            for side, price in (("Home Team", home_price), ("Away Team", away_price)):
                conn.execute(
                    "INSERT INTO odds_normalized (event_id, provider, market, side, line, decimal_odds, captured_at) "
                    "VALUES ('e1','test','h2h',?,NULL,?,?)",
                    (side, price, captured),
                )
    data = factors.build(conn, "e1", "home")
    item = _item(data, "market_drift")
    assert item["status"] == "neutral"
    assert item["lean"] is None
    assert data["score"] == 0


def test_road_trip_flags_long_away_stretch(conn):
    _team(conn, "h1", "Home Team", "hockey", "NHL", "NJD")
    _team(conn, "a1", "Away Team", "hockey", "NHL", "NYR")
    for i in range(4):
        _event(conn, f"old{i}", "hockey", _iso(-10 + i), "h1", "a1", True, 2, 1)
    _event(conn, "e1", "hockey", _iso(1), "h1", "a1")
    data = factors.build(conn, "e1", "home")
    item = _item(data, "road_trip")
    assert item["status"] == "favours_home"
    assert "road trip" in item["detail"]


def test_goalie_quality_uses_moneypuck_fact(conn):
    _team(conn, "h1", "Home Team", "hockey", "NHL", "NJD")
    _team(conn, "a1", "Away Team", "hockey", "NHL", "NYR")
    _event(conn, "e1", "hockey", _iso(1), "h1", "a1")
    game.set_fact(conn, "moneypuck_goalie_stats", {"goalies": {
        "NJD": {"name": "Home Goalie", "games_played": 20, "gsae": 8.0},
        "NYR": {"name": "Away Goalie", "games_played": 18, "gsae": 1.0},
    }})
    data = factors.build(conn, "e1", "home")
    item = _item(data, "goalie_quality")
    assert item["status"] == "favours_home"
    assert "Home Goalie" in item["detail"]


def test_defending_champion_favours_holder(conn):
    _team(conn, "p1", "Champion", "tennis", "ATP")
    _team(conn, "p2", "Challenger", "tennis", "ATP")
    with db.tx(conn):
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, venue, status, is_final, "
            "home_score, away_score, round, source, ingested_at, updated_at) VALUES "
            "('old','tennis','ATP',?, 'p1','p2','Test Open','final',1,1,0,'F','test',?,?)",
            (_iso(-365), db.utcnow(), db.utcnow()),
        )
    _event(conn, "e1", "tennis", _iso(1), "p1", "p2", venue="Test Open")
    data = factors.build(conn, "e1", "home")
    item = _item(data, "defending_champion")
    assert item["status"] == "favours_home"
    assert "defending the title" in item["detail"]


def test_given_tennis_venue_with_surface_speed_when_factors_build_then_conditions_are_checked(conn):
    _team(conn, "p1", "Player One", "tennis", "ATP")
    _team(conn, "p2", "Player Two", "tennis", "ATP")
    _event(conn, "e1", "tennis", _iso(1), "p1", "p2", venue="Paris Masters")
    game.set_fact(conn, "tennis_surface_speed", {"events": {
        "parismasters": {"surface": "Hard", "speed": 1.42, "ace_pct": "8%"},
    }})
    data = factors.build(conn, "e1", "home")
    item = _item(data, "conditions")
    assert item["status"] == "neutral"
    assert "Court speed index 1.42" in item["detail"]
    assert "Hard" in item["detail"]


def test_given_volleyball_team_changed_venue_when_factors_build_then_bus_travel_flags(conn):
    _team(conn, "v1", "Home", "volleyball", "NCAA")
    _team(conn, "v2", "Away", "volleyball", "NCAA")
    _team(conn, "v3", "Other", "volleyball", "NCAA")
    _event(conn, "old", "volleyball", _iso(-1), "v1", "v3", True, 3, 0, venue="Arena A")
    _event(conn, "e1", "volleyball", _iso(1), "v1", "v2", venue="Arena B")
    data = factors.build(conn, "e1", "home")
    item = _item(data, "bus_travel")
    assert item["status"] == "favours_away"
    assert "Arena A" in item["detail"]


def test_given_uneven_rest_when_volleyball_factors_build_then_rest_edge_flags(conn):
    _team(conn, "v1", "Home", "volleyball", "NCAA")
    _team(conn, "v2", "Away", "volleyball", "NCAA")
    _team(conn, "v3", "Other", "volleyball", "NCAA")
    _event(conn, "old1", "volleyball", _iso(-5), "v1", "v3", True, 3, 0)
    _event(conn, "old2", "volleyball", _iso(-1), "v3", "v2", True, 3, 2)
    _event(conn, "e1", "volleyball", _iso(1), "v1", "v2")
    data = factors.build(conn, "e1", "home")
    item = _item(data, "rest_edge")
    assert item["status"] == "favours_home"
    assert "Rest days: Home 6, Away 2" in item["detail"]


def test_given_lopsided_late_season_load_when_volleyball_factors_build_then_load_flags(conn):
    _team(conn, "v1", "Home", "volleyball", "NCAA")
    _team(conn, "v2", "Away", "volleyball", "NCAA")
    _team(conn, "v3", "Other", "volleyball", "NCAA")
    for index in range(4):
        _event(conn, f"load{index}", "volleyball", _iso(-2 - index), "v1", "v3", True, 3, 0)
    _event(conn, "e1", "volleyball", _iso(1), "v1", "v2")
    data = factors.build(conn, "e1", "home")
    item = _item(data, "late_season_load")
    assert item["status"] == "favours_away"
    assert "Home 4, Away 0" in item["detail"]


def test_volleyball_reports_unavailable_without_lean(conn):
    _team(conn, "v1", "Home", "volleyball", "NCAA")
    _team(conn, "v2", "Away", "volleyball", "NCAA")
    _event(conn, "e1", "volleyball", _iso(1), "v1", "v2")
    data = factors.build(conn, "e1", None)
    assert data["lean"] is None
    assert data["summary"]["unavailable"] == 7


def test_defending_champion_matches_tournament_alias(conn):
    _team(conn, "p1", "Champion", "tennis", "ATP")
    _team(conn, "p2", "Challenger", "tennis", "ATP")
    with db.tx(conn):
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, venue, status, is_final, "
            "home_score, away_score, round, source, ingested_at, updated_at) VALUES "
            "('old','tennis','ATP',?, 'p1','p2','Tour Finals','final',1,1,0,'F','test',?,?)",
            (_iso(-365), db.utcnow(), db.utcnow()),
        )
    _event(conn, "e1", "tennis", _iso(1), "p1", "p2", venue="Nitto ATP Finals - Group Stage - Inalpi Arena")
    data = factors.build(conn, "e1", "home")
    item = _item(data, "defending_champion")
    assert item["status"] == "favours_home"
    assert "defending the title" in item["detail"]


def test_jet_lag_is_unavailable_without_timezone_data(conn):
    _team(conn, "h1", "Home", "hockey", "Liiga", "JYP")
    _team(conn, "a1", "Away", "hockey", "Liiga", "SPO")
    _event(conn, "old", "hockey", _iso(-1), "h1", "a1", True, 3, 2)
    _event(conn, "e1", "hockey", _iso(1), "h1", "a1")
    data = factors.build(conn, "e1", "home")
    item = _item(data, "jet_lag")
    assert item["status"] == "unavailable"


def test_defending_champion_tolerates_missing_away_score(conn):
    _team(conn, "p1", "Champion", "tennis", "ATP")
    _team(conn, "p2", "Challenger", "tennis", "ATP")
    with db.tx(conn):
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, venue, status, is_final, "
            "home_score, away_score, round, source, ingested_at, updated_at) VALUES "
            "('old','tennis','ATP',?, 'p1','p2','Test Open','final',1,1,NULL,'F','test',?,?)",
            (_iso(-365), db.utcnow(), db.utcnow()),
        )
    _event(conn, "e1", "tennis", _iso(1), "p1", "p2", venue="Test Open")
    data = factors.build(conn, "e1", "home")
    item = _item(data, "defending_champion")
    assert item["status"] == "neutral"
