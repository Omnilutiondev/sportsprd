from datetime import datetime, timedelta, timezone

from app import db
from app.services import game, reasoning


def _iso(delta_days: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=delta_days)).isoformat().replace("+00:00", "Z")


def _team(conn, tid, name, sport, league):
    with db.tx(conn):
        conn.execute(
            "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES (?,?,?,?,NULL,?,?)",
            (tid, sport, league, name, "test", db.utcnow()),
        )


def _event(conn, eid, sport, start, home, away, final=False, home_score=None, away_score=None):
    with db.tx(conn):
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, is_final, "
            "home_score, away_score, source, ingested_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                eid,
                sport,
                "Test",
                start,
                home,
                away,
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


def test_hockey_back_to_back_is_flagged(conn):
    _team(conn, "h1", "Home", "hockey", "NHL")
    _team(conn, "a1", "Away", "hockey", "NHL")
    _event(conn, "prev", "hockey", _iso(0), "h1", "a1", True, 3, 2)
    _event(conn, "next", "hockey", _iso(1), "h1", "a1")
    data = reasoning.build(conn, "next")
    item = _item(data, "b2b")
    assert item["status"] == "flag"
    assert "played yesterday" in item["detail"]
    assert data["summary"]["unavailable"] == 7


def test_tennis_h2h_flags_underdog_leader(conn):
    _team(conn, "p1", "Favourite", "tennis", "ATP")
    _team(conn, "p2", "Underdog", "tennis", "ATP")
    for i in range(3):
        _event(conn, f"old{i}", "tennis", _iso(-10 - i), "p1", "p2", True, 0, 2)
    _event(conn, "next", "tennis", _iso(1), "p1", "p2")
    data = reasoning.build(conn, "next", selection="home")
    item = _item(data, "h2h")
    assert item["status"] == "flag"
    assert "Underdog leads despite being the model underdog" in item["detail"]


def test_volleyball_road_record_is_flagged(conn):
    _team(conn, "v1", "Home", "volleyball", "NCAA")
    _team(conn, "v2", "Away", "volleyball", "NCAA")
    for i in range(5):
        _event(conn, f"h{i}", "volleyball", _iso(-20 - i), "v1", "v2", True, 3, 0)
        _event(conn, f"a{i}", "volleyball", _iso(-10 - i), "v2", "v1", True, 0, 3)
    _event(conn, "next", "volleyball", _iso(1), "v1", "v2")
    data = reasoning.build(conn, "next")
    item = _item(data, "home_away")
    assert item["status"] == "flag"
    assert "poor road record" in item["detail"]


def test_esports_checklist_reports_unavailable_not_checked(conn):
    _team(conn, "e1", "Team A", "esports", "Dota 2")
    _team(conn, "e2", "Team B", "esports", "Dota 2")
    _event(conn, "next", "esports", _iso(1), "e1", "e2")
    data = reasoning.build(conn, "next")
    assert data["summary"] == {"clear": 0, "flag": 0, "unavailable": 9}
    summary = reasoning.summary(conn, "next")
    assert summary["available"] is True
    assert summary["unavailable_count"] == 9
    assert "not be assumed satisfied" in summary["note"]


def test_esports_lineup_stability_uses_opendota_profiles(conn):
    _team(conn, "e1", "Team A", "esports", "Dota 2")
    _team(conn, "e2", "Team B", "esports", "Dota 2")
    _event(conn, "next", "esports", _iso(1), "e1", "e2")
    game.set_fact(conn, "opendota_profiles", {"profiles": {
        "e1": {"lineup_stability": 1.0, "lineup_matches": 5},
        "e2": {"lineup_stability": 0.4, "lineup_matches": 5},
    }})
    data = reasoning.build(conn, "next")
    item = _item(data, "lineup_stability")
    assert item["status"] == "flag"
    assert item["lean"] == "home"
    assert "100%" in item["detail"]


def test_hockey_special_teams_use_nhl_team_stats(conn):
    _team(conn, "h1", "Home", "hockey", "NHL")
    _team(conn, "a1", "Away", "hockey", "NHL")
    _event(conn, "next", "hockey", _iso(1), "h1", "a1")
    game.set_fact(conn, "nhl_team_stats", {"teams": {
        "h1": {"power_play_pct": 0.28, "power_play_rank": 3, "penalty_kill_pct": 0.75, "penalty_kill_rank": 25,
               "shots_for_pg": 33.0, "shots_for_rank": 2, "shots_against_pg": 30.0, "shots_against_rank": 20,
               "point_pct": 0.65, "point_pct_rank": 4},
        "a1": {"power_play_pct": 0.18, "power_play_rank": 22, "penalty_kill_pct": 0.70, "penalty_kill_rank": 31,
               "shots_for_pg": 28.0, "shots_for_rank": 25, "shots_against_pg": 33.0, "shots_against_rank": 29,
               "point_pct": 0.45, "point_pct_rank": 26},
    }})
    data = reasoning.build(conn, "next", selection="home")
    pp = _item(data, "pp_pk")
    pace = _item(data, "pace_sog")
    assert pp["status"] == "flag"
    assert "bottom-five penalty kill" in pp["detail"]
    assert pace["status"] == "flag"
    assert "High shot volume" in pace["detail"]


def test_tennis_surface_alias_and_handedness(conn):
    _team(conn, "p1", "Righty", "tennis", "ATP")
    _team(conn, "p2", "Lefty", "tennis", "ATP")
    with db.tx(conn):
        conn.execute("UPDATE teams SET hand = 'R' WHERE id = 'p1'")
        conn.execute("UPDATE teams SET hand = 'L' WHERE id = 'p2'")
    for i in range(3):
        _event(conn, f"old{i}", "tennis", _iso(-30 - i), "p1", "p2", True, 1, 0)
        with db.tx(conn):
            conn.execute("UPDATE events SET surface = 'Hard', venue = 'Tour Finals' WHERE id = ?", (f"old{i}",))
    _event(conn, "next", "tennis", _iso(1), "p1", "p2")
    with db.tx(conn):
        conn.execute("UPDATE events SET venue = 'ATP Finals' WHERE id = 'next'")
    data = reasoning.build(conn, "next", selection="home")
    surface = _item(data, "surface_winrate")
    hand = _item(data, "handedness")
    assert surface["status"] == "clear"
    assert "Hard" in surface["detail"]
    assert hand["status"] == "clear"
    assert "Lefty is left-handed" in hand["detail"]


def test_volleyball_serve_and_block_use_ncaa_stats(conn):
    _team(conn, "v1", "Nebraska Cornhuskers", "volleyball", "NCAA")
    _team(conn, "v2", "Iowa Hawkeyes", "volleyball", "NCAA")
    _event(conn, "next", "volleyball", _iso(1), "v1", "v2")
    game.set_fact(conn, "ncaa_volleyball_stats", {"teams": {
        "nebraska": {"name": "Nebraska", "aces_per_set": 2.1, "blocks_per_set": 3.4},
        "iowa": {"name": "Iowa", "aces_per_set": 1.0, "blocks_per_set": 1.8},
    }})
    data = reasoning.build(conn, "next", selection="home")
    serve = _item(data, "serve_error")
    block = _item(data, "height_block")
    assert serve["status"] == "flag"
    assert serve["lean"] == "home"
    assert "Aces per set" in serve["detail"]
    assert block["status"] == "flag"
    assert block["lean"] == "home"


def test_tennis_fatigue_is_unavailable_when_last_match_is_stale(conn):
    _team(conn, "p1", "Player One", "tennis", "ATP")
    _team(conn, "p2", "Player Two", "tennis", "ATP")
    _event(conn, "old", "tennis", _iso(-200), "p1", "p2", True, 2, 0)
    _event(conn, "next", "tennis", _iso(1), "p1", "p2")
    data = reasoning.build(conn, "next")
    item = _item(data, "match_fatigue")
    assert item["status"] == "unavailable"
    assert "No recent match" in item["detail"]


def test_defending_points_matches_tournament_alias(conn):
    _team(conn, "p1", "Champion", "tennis", "ATP")
    _team(conn, "p2", "Challenger", "tennis", "ATP")
    with db.tx(conn):
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, venue, status, is_final, "
            "home_score, away_score, round, source, ingested_at, updated_at) VALUES "
            "('old','tennis','ATP',?, 'p1','p2','Tour Finals','final',1,1,0,'F','test',?,?)",
            (_iso(-365), db.utcnow(), db.utcnow()),
        )
    _event(conn, "next", "tennis", _iso(1), "p1", "p2")
    with db.tx(conn):
        conn.execute(
            "UPDATE events SET venue = 'Nitto ATP Finals - Group Stage - Inalpi Arena' WHERE id = 'next'"
        )
    data = reasoning.build(conn, "next", selection="home")
    item = _item(data, "defending_points")
    assert item["status"] == "clear"
    assert "won the title" in item["detail"]


def test_missing_prior_game_is_unavailable(conn):
    _team(conn, "h1", "Home", "hockey", "NHL")
    _team(conn, "a1", "Away", "hockey", "NHL")
    _event(conn, "next", "hockey", _iso(1), "h1", "a1")
    data = reasoning.build(conn, "next")
    item = _item(data, "b2b")
    assert item["status"] == "unavailable"
    assert "No prior game" in item["detail"]
