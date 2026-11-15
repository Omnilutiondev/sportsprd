import pytest

from app import db
from app.services import analytics


def _insert(conn, rows):
    with db.tx(conn):
        conn.execute("DELETE FROM backtest_predictions")
        conn.executemany(
            "INSERT INTO backtest_predictions (id, sport, market, model_version, start_time_utc, probability, outcome, correct, brier, log_loss, split, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            rows,
        )


def test_backtest_bins_use_selected_side_probability(conn):
    now = db.utcnow()
    rows = [
        # high-confidence correct picks: predicted 0.9, observed ~0.9
        *[
            (f"a{i}", "hockey", "moneyline", "v1", now, 0.9, 1, 1, 0.01, 0.105, "test", now)
            for i in range(9)
        ],
        (f"a9", "hockey", "moneyline", "v1", now, 0.9, 0, 0, 0.81, 2.303, "test", now),
        # low-confidence picks near 0.55
        *[
            (f"b{i}", "hockey", "moneyline", "v1", now, 0.55, 1 if i % 2 == 0 else 0, 1 if i % 2 == 0 else 0, 0.2, 0.6, "test", now)
            for i in range(10)
        ],
    ]
    _insert(conn, rows)
    result = analytics.backtest(conn, "hockey")
    assert result["n"] == 20
    top = [b for b in result["bins"] if b["mean_pred"] and b["mean_pred"] > 0.85][0]
    assert top["observed"] == 0.9
    assert result["log_loss"] < 1.0
    assert result["ece"] < 0.1


def test_backtest_empty_returns_zero(conn):
    _insert(conn, [])
    result = analytics.backtest(conn, "hockey")
    assert result["n"] == 0
    assert result["bins"] == []


def test_backtest_exact_metrics(conn):
    now = db.utcnow()
    _insert(conn, [("x1", "hockey", "moneyline", "v1", now, 0.9, 1, 1, 0.01, 0.1053605, "test", now)])
    result = analytics.backtest(conn, "hockey")
    assert result["n"] == 1
    assert result["accuracy"] == 1.0
    assert result["brier"] == pytest.approx(0.01, abs=1e-4)
    assert result["log_loss"] == pytest.approx(0.1054, abs=1e-3)


def test_data_quality_flags_missing_artifact(conn):
    with db.tx(conn):
        conn.execute("DELETE FROM model_versions")
        conn.execute(
            "INSERT INTO model_versions (version, sport, market, artifact_path, sha256, trained_at, metrics_json, status) "
            "VALUES ('bad','hockey','moneyline','/nonexistent/model.joblib',?,?, '{}','active')",
            ("0" * 64, db.utcnow()),
        )
    result = analytics.data_quality(conn)
    statuses = {c["check"]: c["status"] for c in result["checks"]}
    assert statuses["artifact:bad"] == "fail"
