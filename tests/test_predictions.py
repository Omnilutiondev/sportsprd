from datetime import datetime, timedelta, timezone

import joblib
import numpy as np

from app import db
from app.services import predictions


class StubModel:
    def __init__(self, probability: float) -> None:
        self.probability = probability

    def predict_proba(self, x):
        return np.array([[1 - self.probability, self.probability] for _ in x])


class StubCalibrator:
    def predict(self, values):
        return np.array(values, dtype=float)


def _artifact(tmp_path, probability: float):
    path = tmp_path / "model.joblib"
    joblib.dump({"model": StubModel(probability), "calibrator": StubCalibrator(), "features": []}, path)
    return path


def _seed(conn, tmp_path, probability: float, start: datetime | None = None) -> None:
    now = db.utcnow()
    start = start or (datetime.now(timezone.utc) + timedelta(days=1))
    path = _artifact(tmp_path, probability)
    with db.tx(conn):
        conn.execute(
            "INSERT INTO events (id, sport, league, season, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) "
            "VALUES ('e1','hockey','NHL','20262027',?,'h','a','scheduled',0,'nhl',?,?)",
            (start.replace(microsecond=0).isoformat().replace("+00:00", "Z"), now, now),
        )
        conn.execute(
            "INSERT INTO model_versions (version, sport, market, artifact_path, sha256, trained_at, train_start, train_end, metrics_json, status) "
            "VALUES ('v1','hockey','moneyline',?,?,?,?,?,'{}','active')",
            (str(path), "0" * 64, now, "2017-09-01", "2026-01-01"),
        )


def test_generate_publishes_and_is_idempotent(conn, tmp_path):
    _seed(conn, tmp_path, 0.7)
    result = predictions.generate(conn)
    assert result["created"] == 1

    row = conn.execute("SELECT * FROM predictions").fetchone()
    assert row["status"] == "published"
    assert row["selection"] == "home"
    assert row["probability"] == 0.7
    assert row["confidence"] == 0.4
    assert 0.02 <= row["probability"] <= 0.98
    assert conn.execute("SELECT COUNT(*) AS n FROM clocks WHERE kind = 'settle'").fetchone()["n"] == 1

    predictions.generate(conn)
    assert conn.execute("SELECT COUNT(*) AS n FROM predictions").fetchone()["n"] == 1


def test_generate_abstains_when_edge_is_tiny(conn, tmp_path):
    _seed(conn, tmp_path, 0.51)
    predictions.generate(conn)
    row = conn.execute("SELECT * FROM predictions").fetchone()
    assert row["status"] == "abstain"
    assert row["abstain_reason"] == "low_edge"
    assert row["published_at"] is None
    assert conn.execute("SELECT COUNT(*) AS n FROM clocks").fetchone()["n"] == 0


def test_generate_clamps_extreme_probability(conn, tmp_path):
    _seed(conn, tmp_path, 0.995)
    predictions.generate(conn)
    row = conn.execute("SELECT * FROM predictions").fetchone()
    assert row["probability"] <= 0.98


def test_generate_skips_past_events(conn, tmp_path):
    _seed(conn, tmp_path, 0.7, start=datetime.now(timezone.utc) - timedelta(days=1))
    result = predictions.generate(conn)
    assert result["created"] == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM predictions").fetchone()["n"] == 0


def test_generate_skips_esports_titles_without_a_model(conn, tmp_path):
    now = db.utcnow()
    start = (
        (datetime.now(timezone.utc) + timedelta(days=1))
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )
    path = _artifact(tmp_path, 0.6)
    with db.tx(conn):
        for event_id, title in (("dota1", "Dota 2"), ("cs1", "CS2")):
            conn.execute(
                "INSERT INTO events (id, sport, league, title, season, start_time_utc, home_team_id, "
                "away_team_id, status, is_final, source, ingested_at, updated_at) "
                "VALUES (?, 'esports', ?, ?, '2026', ?, ?, ?, 'scheduled', 0, 'test', ?, ?)",
                (event_id, title, title, start, f"{event_id}-h", f"{event_id}-a", now, now),
            )
        conn.execute(
            "INSERT INTO model_versions (version, sport, market, title, artifact_path, sha256, trained_at, "
            "train_start, train_end, metrics_json, status) "
            "VALUES ('v-es','esports','moneyline','Dota 2',?,?,?,?,?,'{}','active')",
            (str(path), "0" * 64, now, "2020-01-01", "2026-01-01"),
        )
    predictions.generate(conn)
    rows = conn.execute("SELECT event_id FROM predictions WHERE sport = 'esports'").fetchall()
    assert {row["event_id"] for row in rows} == {"dota1"}


def test_generate_without_active_model_is_a_noop(conn, tmp_path):
    result = predictions.generate(conn)
    assert result == {"created": 0, "reason": "no active models"}
