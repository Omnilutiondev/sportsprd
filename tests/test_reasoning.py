from datetime import datetime, timedelta, timezone

from app import db
from app.services import reasoning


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
    assert data["summary"] == {"clear": 0, "flag": 0, "unavailable": 8}
    summary = reasoning.summary(conn, "next")
    assert summary["available"] is True
    assert summary["unavailable_count"] == 8
    assert "not be assumed satisfied" in summary["note"]
