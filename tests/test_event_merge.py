from app import db
from app.services import event_merge


def _team(conn, team_id, name):
    conn.execute(
        "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) "
        "VALUES (?, 'esports', 'Test League', ?, ?, 'test', ?)",
        (team_id, name, name[:3].upper(), db.utcnow()),
    )


def _event(conn, event_id, source, start, home, away, is_final=0):
    now = db.utcnow()
    conn.execute(
        "INSERT INTO events (id, sport, league, season, start_time_utc, home_team_id, away_team_id, "
        "status, is_final, source, ingested_at, updated_at) "
        "VALUES (?, 'esports', 'Test League', '2026', ?, ?, ?, 'scheduled', ?, ?, ?, ?)",
        (event_id, start, home, away, is_final, source, now, now),
    )


def _prediction(conn, prediction_id, event_id, status="published"):
    now = db.utcnow()
    conn.execute(
        "INSERT INTO predictions (id, event_id, sport, market, selection, probability, "
        "confidence, model_version, status, created_at, published_at) "
        "VALUES (?, ?, 'esports', 'moneyline', 'home', 0.6, 0.2, 'v1', ?, ?, ?)",
        (prediction_id, event_id, status, now, now if status == "published" else None),
    )


def test_repeated_fixture_is_merged_and_unpublished(conn):
    with db.tx(conn):
        _team(conn, "t1", "Alpha")
        _team(conn, "t2", "Beta")
        _event(conn, "ps-1", "pandascore", "2026-12-01T10:00:00Z", "t1", "t2")
        _event(conn, "lp-1", "liquipedia", "2026-12-01T10:00:00Z", "t1", "t2")
        _prediction(conn, "p1", "ps-1")
        _prediction(conn, "p2", "lp-1")

    result = event_merge.merge_repeated_events(conn, now="2026-11-18T00:00:00Z")
    assert result["merged"] == 1
    assert result["unpublished"] == 1
    canonical = conn.execute("SELECT merged_into FROM events WHERE id = 'ps-1'").fetchone()[0]
    repeated = conn.execute("SELECT merged_into FROM events WHERE id = 'lp-1'").fetchone()[0]
    assert canonical is None
    assert repeated == "ps-1"
    assert conn.execute("SELECT status FROM predictions WHERE id = 'p1'").fetchone()[0] == "published"
    row = conn.execute("SELECT status, abstain_reason FROM predictions WHERE id = 'p2'").fetchone()
    assert tuple(row) == ("skipped", "merged_event")
    assert event_merge.summary(conn, now="2026-11-18T00:00:00Z")["published_pairs"] == 0

    again = event_merge.merge_repeated_events(conn, now="2026-11-18T00:00:00Z")
    assert again["merged"] == 0


def test_same_day_doubleheader_is_not_merged(conn):
    with db.tx(conn):
        _team(conn, "t1", "Alpha")
        _team(conn, "t2", "Beta")
        _event(conn, "e1", "pandascore", "2026-12-01T10:00:00Z", "t1", "t2")
        _event(conn, "e2", "pandascore", "2026-12-01T18:00:00Z", "t1", "t2")
        _prediction(conn, "p1", "e1")
        _prediction(conn, "p2", "e2")

    result = event_merge.merge_repeated_events(conn, now="2026-11-18T00:00:00Z")
    assert result["merged"] == 0
    assert conn.execute("SELECT COUNT(*) FROM events WHERE merged_into IS NOT NULL").fetchone()[0] == 0
