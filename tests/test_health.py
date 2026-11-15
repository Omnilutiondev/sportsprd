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
        conn.execute("DELETE FROM jobs")
        conn.execute("DELETE FROM clocks")
        conn.execute("DELETE FROM run_journal")
        conn.execute(
            "INSERT OR REPLACE INTO model_versions (version, sport, market, artifact_path, sha256, trained_at, metrics_json, status) VALUES (?,?,?,?,?,?,?,?)",
            ("hockey-v1", "hockey", "moneyline", "x", "0" * 64, now, "{}", "active"),
        )
        conn.execute(
            "INSERT OR REPLACE INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("e1", "hockey", "NHL", now, "h", "a", "final", 1, "nhl", now, now),
        )
        conn.execute(
            "INSERT INTO run_journal (id, kind, status, started_at, finished_at, meta_json) VALUES ('r1','cycle','completed',?,?,'{}')",
            (now, now),
        )
        conn.execute(
            "INSERT OR REPLACE INTO predictions (id, event_id, sport, market, selection, probability, confidence, model_version, status, created_at, published_at) "
            "VALUES ('p1','e1','hockey','moneyline','home',0.6,0.2,'v1','published',?,?)",
            (now, now),
        )
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_schema_version(conn):
    assert db.schema_version(conn) == db.SCHEMA_VERSION
