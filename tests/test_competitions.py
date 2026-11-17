from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app import db


def _competition(conn, competition_id: str, sport: str, name: str, region: str):
    now = db.utcnow()
    with db.tx(conn):
        conn.execute(
            "INSERT OR IGNORE INTO competitions (id, sport, name, region, country, active, created_at, updated_at) "
            "VALUES (?,?,?,?,?,1,?,?)",
            (competition_id, sport, name, region, None, now, now),
        )


def _event(conn, event_id: str, sport: str, league: str, competition_id: str, region: str, final: int = 0):
    now = db.utcnow()
    start = (datetime.now(timezone.utc) + timedelta(hours=4)).isoformat().replace("+00:00", "Z")
    with db.tx(conn):
        for team_id, name in ((f"{event_id}-h", "Home"), (f"{event_id}-a", "Away")):
            conn.execute(
                "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (team_id, sport, league, name, name[:3].upper(), "test", now),
            )
        conn.execute(
            "INSERT INTO events (id, sport, league, competition_id, region, country, start_time_utc, "
            "home_team_id, away_team_id, status, is_final, home_score, away_score, source, ingested_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                event_id,
                sport,
                league,
                competition_id or None,
                region,
                "US" if region == "US" else None,
                start,
                f"{event_id}-h",
                f"{event_id}-a",
                "final" if final else "scheduled",
                final,
                2 if final else None,
                1 if final else None,
                "test",
                now,
                now,
            ),
        )


def test_backfill_maps_known_sports_and_esports_regions(conn):
    _event(conn, "h1", "hockey", "NHL", "", "", final=1)
    _event(conn, "t1", "tennis", "ATP", "", "", final=1)
    _event(conn, "e1", "esports", "DreamLeague Season 30", "", "", final=1)
    _event(conn, "e2", "esports", "ESL Australia", "", "", final=1)
    db._backfill_competitions(conn)
    hockey = conn.execute("SELECT competition_id, region, country FROM events WHERE id='h1'").fetchone()
    tennis = conn.execute("SELECT competition_id, region FROM events WHERE id='t1'").fetchone()
    europe = conn.execute("SELECT competition_id, region FROM events WHERE id='e1'").fetchone()
    australia = conn.execute("SELECT region FROM events WHERE id='e2'").fetchone()
    assert dict(hockey) == {"competition_id": "nhl", "region": "US", "country": "US/CA"}
    assert dict(tennis) == {"competition_id": "atp", "region": "Global"}
    assert europe["region"] == "Europe"
    assert australia["region"] == "Australia"


def test_competitions_endpoint_filters_by_sport_and_region(conn, client):
    _competition(conn, "nhl", "hockey", "National Hockey League", "US")
    _competition(conn, "esports-dreamleague", "esports", "DreamLeague", "Europe")
    _event(conn, "h2", "hockey", "NHL", "nhl", "US")
    _event(conn, "e3", "esports", "DreamLeague", "esports-dreamleague", "Europe")
    response = client.get("/api/v1/competitions?sport=esports&region=Europe")
    assert response.status_code == 200
    payload = response.json()
    assert payload["count"] == 1
    assert payload["competitions"][0]["id"] == "esports-dreamleague"


def test_events_endpoint_filters_by_competition_and_region(conn, client):
    _event(conn, "h3", "hockey", "NHL", "nhl", "US")
    _event(conn, "h4", "hockey", "SHL", "hockey-shl", "Europe")
    response = client.get(
        "/api/v1/events?sport=hockey&competition=hockey-shl&region=Europe"
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["count"] == 1
    assert payload["events"][0]["id"] == "h4"


def test_predictions_endpoint_filters_by_competition(conn, client):
    _event(conn, "h5", "hockey", "NHL", "nhl", "US")
    now = db.utcnow()
    with db.tx(conn):
        conn.execute(
            "INSERT INTO predictions (id, event_id, sport, market, selection, probability, confidence, "
            "model_version, status, created_at) VALUES ('p1','h5','hockey','moneyline','home',0.6,0.5,'v1','published',?)",
            (now,),
        )
    response = client.get("/api/v1/predictions?sport=hockey&competition=nhl&region=US")
    assert response.status_code == 200
    payload = response.json()
    assert payload["count"] == 1
    assert payload["predictions"][0]["competition_id"] == "nhl"


def test_settled_endpoint_filters_by_region(conn, client):
    _event(conn, "h6", "hockey", "NHL", "nhl", "US", final=1)
    now = db.utcnow()
    with db.tx(conn):
        conn.execute(
            "INSERT INTO predictions (id, event_id, sport, market, selection, probability, confidence, "
            "model_version, status, created_at) VALUES ('p2','h6','hockey','moneyline','home',0.6,0.5,'v1','settled',?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO settlements (prediction_id, outcome, correct, brier_component, log_loss_component, settled_at) "
            "VALUES ('p2','home',1,0.16,0.51,?)",
            (now,),
        )
    response = client.get("/api/v1/settled?sport=hockey&region=US")
    assert response.status_code == 200
    payload = response.json()
    assert payload["summary"]["n"] == 1
    assert payload["events"][0]["region"] == "US"


def test_init_db_upgrades_existing_events_table(tmp_path):
    path = tmp_path / "legacy.sqlite"
    conn = db.connect(path)
    try:
        conn.execute(
            "CREATE TABLE events (id TEXT PRIMARY KEY, sport TEXT NOT NULL, league TEXT NOT NULL, "
            "start_time_utc TEXT NOT NULL, home_team_id TEXT NOT NULL, away_team_id TEXT NOT NULL, "
            "is_final INTEGER NOT NULL DEFAULT 0)"
        )
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, is_final) "
            "VALUES ('legacy', 'hockey', 'NHL', '2026-01-01T00:00:00Z', 'h', 'a', 1)"
        )
        conn.commit()
    finally:
        conn.close()
    db.init_db(path)
    conn = db.connect(path)
    try:
        columns = {r["name"] for r in conn.execute("PRAGMA table_info(events)")}
        assert {"competition_id", "region", "country"} <= columns
        row = conn.execute("SELECT competition_id, region FROM events WHERE id = 'legacy'").fetchone()
        assert dict(row) == {"competition_id": "nhl", "region": "US"}
        indexes = {r["name"] for r in conn.execute("PRAGMA index_list(events)")}
        assert "idx_events_competition" in indexes
        assert "idx_events_region" in indexes
    finally:
        conn.close()
