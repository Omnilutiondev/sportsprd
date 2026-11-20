import json
from datetime import datetime, timedelta, timezone

from app import db
from app.services import runpod


def _team(conn, team_id, name):
    conn.execute(
        "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) "
        "VALUES (?, 'esports', 'Test League', ?, ?, 'test', ?)",
        (team_id, name, name[:3].upper(), db.utcnow()),
    )


def _event(conn, event_id, start, home, away, merged_into=None):
    now = db.utcnow()
    conn.execute(
        "INSERT INTO events (id, sport, league, season, start_time_utc, home_team_id, away_team_id, "
        "status, is_final, source, merged_into, ingested_at, updated_at) "
        "VALUES (?, 'esports', 'Test League', '2026', ?, ?, ?, 'scheduled', 0, 'opendota', ?, ?, ?)",
        (event_id, start, home, away, merged_into, now, now),
    )


def _prediction(conn, prediction_id, event_id, status):
    now = db.utcnow()
    conn.execute(
        "INSERT INTO predictions (id, event_id, sport, market, selection, probability, "
        "confidence, model_version, status, created_at, published_at) "
        "VALUES (?, ?, 'esports', 'moneyline', 'home', 0.6, 0.2, 'v1', ?, ?, ?)",
        (prediction_id, event_id, status, now, now if status == "published" else None),
    )


def _days_ago(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def test_stale_unresolved_is_abandoned(conn):
    with db.tx(conn):
        _team(conn, "t1", "Alpha")
        _team(conn, "t2", "Beta")
        _event(conn, "e1", _days_ago(10), "t1", "t2")
        _prediction(conn, "p1", "e1", "unresolved")

    result = runpod.abandon_stale_unresolved(conn)

    assert result["abandoned"] == 1
    row = conn.execute("SELECT status, abstain_reason FROM predictions WHERE id = 'p1'").fetchone()
    assert row["status"] == "abandoned"
    assert "7d" in row["abstain_reason"]


def test_recent_unresolved_is_kept(conn):
    with db.tx(conn):
        _team(conn, "t1", "Alpha")
        _team(conn, "t2", "Beta")
        _event(conn, "e1", _days_ago(2), "t1", "t2")
        _prediction(conn, "p1", "e1", "unresolved")

    assert runpod.abandon_stale_unresolved(conn)["abandoned"] == 0
    assert conn.execute("SELECT status FROM predictions WHERE id = 'p1'").fetchone()[0] == "unresolved"


def test_monitor_triggers_are_queued_once(conn):
    trigger = {
        "sport": "hockey",
        "market": "moneyline",
        "model_version": "hockey-moneyline-1",
        "hard": ["calibration_slope"],
        "soft": [],
        "metrics": {"n": 120},
    }
    conn.execute(
        "INSERT INTO board_facts (key, value_json, updated_at) VALUES ('model_monitor', ?, ?)",
        (json.dumps({"windows": 4, "triggers": 1, "triggered": [trigger]}), db.utcnow()),
    )

    first = runpod.queue_retraining(conn)
    second = runpod.queue_retraining(conn)

    assert first["queued"] == 1
    assert second["queued"] == 0
    assert second["skipped"] == 1
    row = conn.execute("SELECT sport, market, status, trigger FROM retraining_runs").fetchone()
    assert tuple(row) == ("hockey", "moneyline", "pending", "monitor:calibration_slope")


def test_checks_are_persisted_only_when_changed(conn):
    checks = [{"check": "demo", "status": "ok", "detail": "fine"}]

    assert runpod.record_checks(conn, checks) == 1
    assert runpod.record_checks(conn, checks) == 0
    assert runpod.record_checks(conn, [{"check": "demo", "status": "warn", "detail": "changed"}]) == 1
    assert conn.execute("SELECT COUNT(*) FROM data_quality_checks").fetchone()[0] == 2


def test_merged_event_cleanup_removes_hidden_duplicate(conn):
    with db.tx(conn):
        _team(conn, "t1", "Alpha")
        _team(conn, "t2", "Beta")
        _event(conn, "canonical", _days_ago(40), "t1", "t2")
        _event(conn, "duplicate", _days_ago(40), "t1", "t2", merged_into="canonical")
        _prediction(conn, "p1", "duplicate", "skipped")

    result = runpod.cleanup_merged_events(conn)

    assert result["removed"] == 1
    assert conn.execute("SELECT COUNT(*) FROM events WHERE id = 'duplicate'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM predictions WHERE id = 'p1'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM events WHERE id = 'canonical'").fetchone()[0] == 1


def test_merged_event_with_settlement_is_kept(conn):
    with db.tx(conn):
        _team(conn, "t1", "Alpha")
        _team(conn, "t2", "Beta")
        _event(conn, "canonical", _days_ago(40), "t1", "t2")
        _event(conn, "duplicate", _days_ago(40), "t1", "t2", merged_into="canonical")
        _prediction(conn, "p1", "duplicate", "settled")
        conn.execute(
            "INSERT INTO settlements (prediction_id, outcome, correct, brier_component, "
            "log_loss_component, settled_at) VALUES ('p1', 'home', 1, 0.1, 0.2, ?)",
            (db.utcnow(),),
        )

    assert runpod.cleanup_merged_events(conn)["removed"] == 0
    assert conn.execute("SELECT COUNT(*) FROM events WHERE id = 'duplicate'").fetchone()[0] == 1


def test_training_commands_come_from_profiles():
    from app.services import sport_profile

    assert sport_profile.training_command("hockey", "moneyline") == {
        "script": "train_hockey.py",
        "args": [],
    }
    assert sport_profile.training_command("tennis", "totals") == {
        "script": "train_totals.py",
        "args": ["--sport", "tennis"],
    }
    assert sport_profile.training_command("basketball", "moneyline") == {
        "script": "train_team.py",
        "args": ["--sport", "basketball"],
    }
    assert sport_profile.training_command("tennis", "unsupported") is None


def test_provider_usage_treats_daily_cap_as_warning(conn):
    budget = runpod.settings.search_daily_query_budget
    today = datetime.now(timezone.utc).date().isoformat()
    with db.tx(conn):
        conn.execute(
            "INSERT OR REPLACE INTO board_facts (key, value_json, updated_at) VALUES ('research_budget', ?, ?)",
            (json.dumps({"date": today, "count": budget}), db.utcnow()),
        )
    status, detail = runpod._provider_usage(conn)
    assert status == "warn"
    assert "daily cap" in detail
    with db.tx(conn):
        conn.execute(
            "INSERT OR REPLACE INTO board_facts (key, value_json, updated_at) VALUES ('research_budget', ?, ?)",
            (json.dumps({"date": today, "count": budget + 1}), db.utcnow()),
        )
    status, detail = runpod._provider_usage(conn)
    assert status == "fail"
    assert "over budget" in detail


def test_operational_checks_are_reported(conn):
    names = {check["check"] for check in runpod.checks(conn)}
    assert {
        "provider_health",
        "tennis_score_detail",
        "tbd_events",
        "ui_check",
        "retrain_queue",
        "live_calibration",
        "board_guard",
        "schema_version",
        "deploy_drift",
        "cycle_freshness",
        "cycle_capacity",
        "job_queue_lag",
        "storage_capacity",
        "provider_usage",
        "abandoned_results",
    } <= names
