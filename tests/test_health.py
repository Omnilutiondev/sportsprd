from app import db


def test_health_degraded_without_data(client, conn):
    with db.tx(conn):
        conn.execute("DELETE FROM model_versions")
        conn.execute("DELETE FROM events")
    resp = client.get("/healthz")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["models"]["status"] == "missing"


def test_health_ok_with_model_and_event(client, conn):
    db.init_db()
    now = db.utcnow()
    with db.tx(conn):
        conn.execute(
            "INSERT OR REPLACE INTO model_versions (version, sport, market, artifact_path, sha256, trained_at, metrics_json, status) VALUES (?,?,?,?,?,?,?,?)",
            ("hockey-v1", "hockey", "moneyline", "x", "0" * 64, now, "{}", "active"),
        )
        conn.execute(
            "INSERT OR REPLACE INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("e1", "hockey", "NHL", now, "h", "a", "final", 1, "nhl", now, now),
        )
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_schema_version(conn):
    assert db.schema_version(conn) == db.SCHEMA_VERSION
