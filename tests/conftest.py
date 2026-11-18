from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="sportsprd-test-"))
os.environ.setdefault("DATABASE_PATH", str(_TMP / "sports.sqlite"))
os.environ.setdefault("DATA_DIR", str(_TMP / "data"))
os.environ.setdefault("APP_ENV", "test")

import pytest  # noqa: E402

from app import db  # noqa: E402


TABLES = [
    "competitions",
    "settlements",
    "debriefs",
    "predictions",
    "outcomes",
    "feature_snapshots",
    "events",
    "teams",
    "players",
    "model_metrics",
    "model_versions",
    "evidence",
    "source_reliability",
    "vetting_queue",
    "jobs",
    "run_steps",
    "run_checkpoints",
    "run_journal",
    "provider_attempts",
    "data_quality_checks",
    "drift_metrics",
    "clocks",
    "claims",
    "board_facts",
    "backtest_predictions",
    "odds_raw",
    "odds_normalized",
    "odds_validated",
    "odds_quarantine",
    "subq_decisions",
    "research_requests",
    "tennis_match_stats",
    "tennis_tournaments",
    "prediction_diagnostics",
    "closing_snapshots",
    "context_signals",
    "model_monitor_windows",
    "retraining_runs",
    "live_calibrators",
    "hockey_team_seasons",
    "hockey_game_stats",
]


@pytest.fixture(autouse=True)
def clean_db():
    from app.main import _hits

    _hits.clear()
    db.init_db()
    conn = db.connect()
    try:
        with db.tx(conn):
            for table in TABLES:
                conn.execute(f"DELETE FROM {table}")
    finally:
        conn.close()
    yield


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    db.init_db()
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def conn():
    db.init_db()
    c = db.connect()
    yield c
    c.close()
