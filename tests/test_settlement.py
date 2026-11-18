import pytest

from app import db
from app.services import settlement


@pytest.fixture()
def seeded(conn):
    now = db.utcnow()
    with db.tx(conn):
        conn.execute("DELETE FROM debriefs")
        conn.execute("DELETE FROM settlements")
        conn.execute("DELETE FROM predictions")
        conn.execute("DELETE FROM outcomes")
        conn.execute("DELETE FROM events")
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, home_score, away_score, is_final, source, ingested_at, updated_at) "
            "VALUES ('e1','hockey','NHL',?, 'h','a','final',4,2,1,'nhl',?,?)",
            (now, now, now),
        )
        conn.execute(
            "INSERT INTO predictions (id, event_id, sport, market, selection, line, probability, confidence, model_version, status, created_at, published_at) "
            "VALUES ('p1','e1','hockey','moneyline','home',NULL,0.7,0.4,'v1','published',?,?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO predictions (id, event_id, sport, market, selection, line, probability, confidence, model_version, status, created_at, published_at) "
            "VALUES ('p2','e1','hockey','totals','over',5.5,0.55,0.1,'v1','published',?,?)",
            (now, now),
        )
    return conn


def test_settle_correct_pick(seeded):
    result = settlement.settle(seeded)
    assert result["settled"] == 2
    row = seeded.execute("SELECT * FROM settlements WHERE prediction_id = 'p1'").fetchone()
    assert row["correct"] == 1
    assert row["outcome"] == "home"
    assert row["brier_component"] == pytest.approx(0.09)
    assert row["log_loss_component"] == pytest.approx(0.3566749, rel=1e-4)


def test_settle_writes_debriefs(seeded):
    settlement.settle(seeded)
    rows = {
        r["prediction_id"]: r["taxonomy"]
        for r in seeded.execute("SELECT prediction_id, taxonomy FROM debriefs").fetchall()
    }
    assert rows["p1"] == "correct_high_confidence"
    assert rows["p2"] == "correct_low_confidence"


def test_settle_totals_over(seeded):
    settlement.settle(seeded)
    row = seeded.execute("SELECT * FROM settlements WHERE prediction_id = 'p2'").fetchone()
    assert row["outcome"] == "over"
    assert row["correct"] == 1


def test_settle_incorrect_pick_math(seeded):
    with db.tx(seeded):
        seeded.execute("UPDATE predictions SET selection = 'away' WHERE id = 'p1'")
    settlement.settle(seeded)
    row = seeded.execute("SELECT * FROM settlements WHERE prediction_id = 'p1'").fetchone()
    assert row["correct"] == 0
    assert row["brier_component"] == pytest.approx(0.49)
    assert row["log_loss_component"] == pytest.approx(1.2039728, rel=1e-5)
    taxonomy = seeded.execute("SELECT taxonomy FROM debriefs WHERE prediction_id = 'p1'").fetchone()["taxonomy"]
    assert taxonomy == "incorrect_high_confidence"


def test_tie_voids_moneyline_prediction(seeded):
    with db.tx(seeded):
        seeded.execute("UPDATE events SET home_score = 3, away_score = 3 WHERE id = 'e1'")
    settlement.settle(seeded)
    assert seeded.execute("SELECT COUNT(*) AS n FROM settlements WHERE prediction_id = 'p1'").fetchone()["n"] == 0
    status = seeded.execute("SELECT status FROM predictions WHERE id = 'p1'").fetchone()["status"]
    assert status == "void"


def test_abstain_is_skipped_not_settled(seeded):
    now = db.utcnow()
    with db.tx(seeded):
        seeded.execute(
            "INSERT INTO predictions (id, event_id, sport, market, selection, probability, confidence, model_version, status, created_at) "
            "VALUES ('p3','e1','hockey','moneyline','home',0.51,0.02,'v1','abstain',?)",
            (now,),
        )
    settlement.settle(seeded)
    assert seeded.execute("SELECT COUNT(*) AS n FROM settlements WHERE prediction_id = 'p3'").fetchone()["n"] == 0
    status = seeded.execute("SELECT status FROM predictions WHERE id = 'p3'").fetchone()["status"]
    assert status == "skipped"


def test_resettle_event_corrects_outcome_and_debrief(seeded):
    settlement.settle(seeded)
    with db.tx(seeded):
        seeded.execute("UPDATE events SET home_score = 2, away_score = 4 WHERE id = 'e1'")
        seeded.execute("UPDATE predictions SET selection = 'home' WHERE id = 'p1'")
    result = settlement.resettle_event(seeded, "e1")
    assert result["updated"] == 2
    row = seeded.execute("SELECT * FROM settlements WHERE prediction_id = 'p1'").fetchone()
    assert row["outcome"] == "away"
    assert row["correct"] == 0
    assert seeded.execute("SELECT taxonomy FROM debriefs WHERE prediction_id = 'p1'").fetchone()["taxonomy"] == "incorrect_high_confidence"
    outcome = seeded.execute("SELECT winner, home_score, away_score FROM outcomes WHERE event_id = 'e1'").fetchone()
    assert (outcome["winner"], outcome["home_score"], outcome["away_score"]) == ("away", 2, 4)


def test_settle_is_idempotent(seeded):
    assert settlement.settle(seeded)["settled"] == 2
    assert settlement.settle(seeded)["settled"] == 0
    count = seeded.execute("SELECT COUNT(*) AS n FROM settlements").fetchone()["n"]
    assert count == 2
    assert seeded.execute("SELECT COUNT(*) AS n FROM debriefs").fetchone()["n"] == 2
    assert seeded.execute("SELECT COUNT(*) AS n FROM outcomes").fetchone()["n"] == 1
