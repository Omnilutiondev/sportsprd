import pytest
from starlette.requests import Request

from app import db
from app.main import _client_ip


def test_client_ip_uses_resolved_peer_not_forwarded_header():
    request = Request(
        {
            "type": "http",
            "client": ("203.0.113.9", 1234),
            "headers": [(b"x-forwarded-for", b"198.51.100.7")],
        }
    )
    assert _client_ip(request) == "203.0.113.9"


def _seed(conn):
    now = db.utcnow()
    with db.tx(conn):
        conn.execute("DELETE FROM predictions")
        conn.execute("DELETE FROM events")
        conn.execute("DELETE FROM teams")
        conn.execute("DELETE FROM model_versions")
        conn.execute(
            "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES ('nhl-1','hockey','NHL','Bruins','BOS','nhl',?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES ('nhl-2','hockey','NHL','Rangers','NYR','nhl',?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO events (id, sport, league, season, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) "
            "VALUES ('e1','hockey','NHL','20262027','2099-01-01T00:00:00Z','nhl-1','nhl-2','scheduled',0,'nhl',?,?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO model_versions (version, sport, market, artifact_path, sha256, trained_at, metrics_json, status) VALUES ('v1','hockey','moneyline','x',?,?,'{\"test_calibrated\":{\"n\":10}}','active')",
            ("0" * 64, now),
        )
        conn.execute(
            "INSERT INTO predictions (id, event_id, sport, market, selection, probability, raw_probability, confidence, model_version, status, created_at, published_at) "
            "VALUES ('p1','e1','hockey','moneyline','home',0.62,0.6,0.24,'v1','published',?,?)",
            (now, now),
        )


def test_settled_endpoint_includes_matched_and_missed_likelihoods(client, conn):
    _seed(conn)
    with db.tx(conn):
        conn.execute(
            "INSERT INTO settlements (prediction_id, outcome, correct, brier_component, log_loss_component, settled_at) "
            "VALUES ('p1','away',0,0.3844,0.9676,?)",
            (db.utcnow(),),
        )
    body = client.get("/api/v1/settled").json()
    assert body["summary"]["matched"] == 0
    assert body["summary"]["missed"] == 1
    assert body["summary"]["missed_avg_likelihood"] == pytest.approx(0.38)
    row = body["events"][0]
    assert row["actual_label"] == "Rangers"
    assert row["actual_probability"] == pytest.approx(0.38)
    assert row["likelihoods"][1]["actual"] is True
    assert row["likelihoods"][0]["selected"] is True


def test_track_record_and_calibration_default_to_all_sports(client, conn):
    _seed(conn)
    with db.tx(conn):
        conn.execute(
            "INSERT INTO settlements (prediction_id, outcome, correct, brier_component, log_loss_component, settled_at) "
            "VALUES ('p1','away',0,0.3844,0.9676,?)",
            (db.utcnow(),),
        )
    record = client.get("/api/v1/track-record").json()
    assert record["overall"]["n"] == 1
    calibration = client.get("/api/v1/calibration").json()
    assert calibration["sport"] == "all"
    assert calibration["n"] == 1


def test_settled_endpoint_orders_by_event_start(client, conn):
    _seed(conn)
    with db.tx(conn):
        conn.execute(
            "INSERT INTO events (id, sport, league, season, start_time_utc, home_team_id, away_team_id, "
            "status, is_final, home_score, away_score, source, ingested_at, updated_at) "
            "VALUES ('e0','hockey','NHL','20262027','2098-12-31T00:00:00Z','nhl-1','nhl-2',"
            "'final',1,3,1,'nhl',?,?)",
            (db.utcnow(), db.utcnow()),
        )
        conn.execute(
            "INSERT INTO predictions (id, event_id, sport, market, selection, probability, confidence, "
            "model_version, status, created_at, published_at) "
            "VALUES ('p0','e0','hockey','moneyline','home',0.6,0.2,'v1','settled',?,?)",
            (db.utcnow(), db.utcnow()),
        )
        conn.execute(
            "INSERT INTO settlements (prediction_id, outcome, correct, brier_component, log_loss_component, settled_at) "
            "VALUES ('p0','home',1,0.16,0.51,?)",
            (db.utcnow(),),
        )
        conn.execute("UPDATE predictions SET status = 'settled' WHERE id = 'p1'")
        conn.execute(
            "INSERT INTO settlements (prediction_id, outcome, correct, brier_component, log_loss_component, settled_at) "
            "VALUES ('p1','home',1,0.16,0.51,?)",
            (db.utcnow(),),
        )
    body = client.get("/api/v1/settled").json()
    starts = [row["start_time_utc"] for row in body["events"]]
    assert len(starts) >= 2
    assert starts == sorted(starts, reverse=True)


def test_settled_endpoint_filters_by_day_and_result(client, conn):
    _seed(conn)
    with db.tx(conn):
        conn.execute(
            "INSERT INTO settlements (prediction_id, outcome, correct, brier_component, log_loss_component, settled_at) "
            "VALUES ('p1','away',0,0.3844,0.9676,?)",
            (db.utcnow(),),
        )
    inside = client.get(
        "/api/v1/settled", params={"start": "2098-01-01T00:00:00Z", "end": "2100-01-01T00:00:00Z"}
    ).json()
    assert inside["total"] == 1
    assert inside["summary"]["missed"] == 1
    outside = client.get(
        "/api/v1/settled", params={"start": "2100-01-01T00:00:00Z", "end": "2101-01-01T00:00:00Z"}
    ).json()
    assert outside["total"] == 0
    missed = client.get("/api/v1/settled", params={"result": "missed"}).json()
    assert missed["total"] == 1
    matched = client.get("/api/v1/settled", params={"result": "matched"}).json()
    assert matched["total"] == 0
    assert client.get("/api/v1/settled", params={"start": "not-a-date"}).status_code == 400


def test_predictions_endpoint(client, conn):
    _seed(conn)
    with db.tx(conn):
        conn.execute(
            "INSERT INTO prediction_diagnostics (prediction_id, event_id, sport, market, flag, "
            "lean_score, lean_confidence, lean_coverage, created_at, updated_at) "
            "VALUES ('p1','e1','hockey','moneyline','ok',-0.6,0.42,0.7,'2026-01-01T00:00:00Z','2026-01-01T00:00:00Z')"
        )
    resp = client.get("/api/v1/predictions?sport=hockey&market=moneyline")
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 1
    item = body["predictions"][0]
    assert item["home_name"] == "Bruins"
    assert item["away_abbrev"] == "NYR"
    assert item["raw_probability"] == 0.6
    assert item["lean_score"] == -0.6
    assert item["lean_confidence"] == 0.42


def test_predictions_flag_uncalibrated_competitions(client, conn):
    _seed(conn)
    body = client.get("/api/v1/predictions?sport=hockey&market=moneyline").json()
    assert body["predictions"][0]["warning"] is None
    with db.tx(conn):
        conn.execute("UPDATE events SET competition_id = 'avsl-women' WHERE id = 'e1'")
    body = client.get("/api/v1/predictions?sport=hockey&market=moneyline").json()
    assert body["predictions"][0]["warning"]


def test_status_counts_only_upcoming_published(client, conn):
    _seed(conn)
    assert client.get("/api/v1/status").json()["published_predictions"] == 1
    with db.tx(conn):
        conn.execute("UPDATE events SET start_time_utc = '2020-01-01T00:00:00Z' WHERE id = 'e1'")
    assert client.get("/api/v1/status").json()["published_predictions"] == 0


def test_models_endpoint(client, conn):
    _seed(conn)
    body = client.get("/api/v1/models").json()
    assert body["count"] == 1
    assert body["models"][0]["metrics"]["test_calibrated"]["n"] == 10


def test_events_endpoint(client, conn):
    _seed(conn)
    body = client.get("/api/v1/events?sport=hockey&status=upcoming").json()
    assert body["count"] == 1


def test_unknown_prediction_returns_404(client, conn):
    _seed(conn)
    assert client.get("/api/v1/predictions/nope").status_code == 404


def test_prediction_brief_returns_context(client, conn):
    _seed(conn)
    body = client.get("/api/v1/predictions/p1/brief").json()
    assert body["prediction"]["id"] == "p1"
    assert body["model"]["version"] == "v1"
    assert body["event"]["home"] == "Bruins"
    assert "Bruins" in body["summary"]


def test_prediction_brief_unknown_returns_404(client):
    assert client.get("/api/v1/predictions/nope/brief").status_code == 404


def test_rate_limit_returns_429(client):
    status = None
    for _ in range(300):
        status = client.get("/api/v1/models").status_code
        if status == 429:
            break
    assert status == 429
    assert client.get("/healthz").status_code in (200, 503)


def test_sport_validation(client):
    assert client.get("/api/v1/predictions?sport=cricket").status_code == 422


def test_open_predictions_exclude_past_events(client, conn):
    _seed(conn)
    with db.tx(conn):
        conn.execute("UPDATE events SET start_time_utc = '2020-01-01T00:00:00Z' WHERE id = 'e1'")
    body = client.get("/api/v1/predictions?sport=hockey&market=moneyline").json()
    assert body["count"] == 0


def test_invalid_parameters_are_rejected(client):
    assert client.get("/api/v1/predictions?limit=0").status_code == 422
    assert client.get("/api/v1/predictions?market=bogus").status_code == 422


def test_missing_team_rows_return_null_names(client, conn):
    _seed(conn)
    with db.tx(conn):
        conn.execute("DELETE FROM teams")
    body = client.get("/api/v1/predictions?sport=hockey").json()
    assert body["count"] == 1
    assert body["predictions"][0]["home_name"] is None
