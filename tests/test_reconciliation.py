from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app import db
from app.services import game, reconciliation, settlement


def _seed(conn):
    now = db.utcnow()
    old = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat().replace("+00:00", "Z")
    with db.tx(conn):
        conn.execute(
            "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) "
            "VALUES ('h','hockey','NHL','Home','HOM','test',?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) "
            "VALUES ('a','hockey','NHL','Away','AWY','test',?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) "
            "VALUES ('e','hockey','NHL',?,'h','a','scheduled',0,'test',?,?)",
            (old, now, now),
        )
        conn.execute(
            "INSERT INTO predictions (id, event_id, sport, market, selection, probability, confidence, model_version, status, created_at, published_at) "
            "VALUES ('p','e','hockey','moneyline','home',0.6,0.2,'v1','published',?,?)",
            (now, now),
        )


def test_stale_published_prediction_becomes_unresolved(conn):
    _seed(conn)
    result = reconciliation.expire_unresolved(conn, grace_hours=12)
    assert result["expired"] == 1
    row = conn.execute("SELECT status, abstain_reason FROM predictions WHERE id = 'p'").fetchone()
    assert row["status"] == "unresolved"
    assert "no final result" in row["abstain_reason"]


def test_unresolved_prediction_can_still_settle_when_late_result_arrives(conn):
    _seed(conn)
    reconciliation.expire_unresolved(conn, grace_hours=12)
    with db.tx(conn):
        conn.execute(
            "UPDATE events SET is_final = 1, status = 'final', home_score = 3, away_score = 1 WHERE id = 'e'"
        )
    result = settlement.settle(conn)
    assert result["settled"] == 1
    assert conn.execute("SELECT status FROM predictions WHERE id = 'p'").fetchone()["status"] == "settled"


def test_settle_clock_closes_only_when_nothing_is_waiting(conn):
    _seed(conn)
    game.open_clock(conn, "settle", "e:moneyline", datetime.now(timezone.utc))
    assert reconciliation.close_orphan_clocks(conn)["closed"] == 0
    with db.tx(conn):
        conn.execute("UPDATE predictions SET status = 'void' WHERE id = 'p'")
    assert reconciliation.close_orphan_clocks(conn)["closed"] == 1
    assert conn.execute("SELECT status FROM clocks WHERE id = 'settle:e:moneyline'").fetchone()["status"] == "met"
