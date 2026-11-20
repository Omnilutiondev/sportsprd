import json
from datetime import datetime, timedelta, timezone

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


def test_track_record_filters_by_esports_title(conn):
    now = db.utcnow()
    with db.tx(conn):
        conn.execute("DELETE FROM settlements")
        conn.execute("DELETE FROM predictions")
        conn.execute("DELETE FROM events")
        for index, title in enumerate(("Dota 2", "CS2")):
            conn.execute(
                "INSERT INTO events (id, sport, league, title, start_time_utc, home_team_id, "
                "away_team_id, status, is_final, source, ingested_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,'final',1,'test',?,?)",
                (f"e{index}", "esports", "L", title, now, f"h{index}", f"a{index}", now, now),
            )
            conn.execute(
                "INSERT INTO predictions (id, event_id, sport, market, selection, probability, "
                "confidence, model_version, status, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (f"p{index}", f"e{index}", "esports", "moneyline", "home", 0.6, 0.2, "v", "settled", now),
            )
            conn.execute(
                "INSERT INTO settlements (prediction_id, outcome, correct, brier_component, "
                "log_loss_component, settled_at) VALUES (?,?,?,?,?,?)",
                (f"p{index}", "home", 1, 0.16, 0.51, now),
            )
    record = analytics.track_record(conn, "esports", "CS2")
    assert record["title"] == "CS2"
    assert record["overall"]["n"] == 1
    calibration = analytics.calibration(conn, "esports", "moneyline", "Dota 2")
    assert calibration["title"] == "Dota 2"
    assert calibration["n"] == 1


def test_backtest_filters_by_esports_title(conn):
    now = db.utcnow()
    with db.tx(conn):
        conn.execute("DELETE FROM backtest_predictions")
        for index, (title, correct) in enumerate([("Dota 2", 1), ("CS2", 0)]):
            conn.execute(
                "INSERT INTO backtest_predictions (id, sport, market, title, model_version, "
                "start_time_utc, probability, outcome, correct, brier, log_loss, split, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    f"b{index}",
                    "esports",
                    "moneyline",
                    title,
                    "v",
                    now,
                    0.6,
                    1,
                    correct,
                    0.16,
                    0.51,
                    "test",
                    now,
                ),
            )
    dota = analytics.backtest(conn, "esports")
    assert dota["title"] == "Dota 2"
    assert dota["n"] == 1
    assert dota["accuracy"] == 1.0
    cs2 = analytics.backtest(conn, "esports", "moneyline", "CS2")
    assert cs2["title"] == "CS2"
    assert cs2["n"] == 1
    assert cs2["accuracy"] == 0.0


def test_score_detail_counts_hockey_period_stats(conn):
    now = db.utcnow()
    start = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat().replace("+00:00", "Z")
    with db.tx(conn):
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, "
            "status, is_final, source, ingested_at, updated_at) "
            "VALUES ('h1','hockey','NHL',?,'a','b','final',1,'test',?,?)",
            (start, now, now),
        )
        conn.execute(
            "INSERT INTO hockey_game_stats (event_id, period_scores, source, updated_at) "
            "VALUES ('h1','[{\"period\":1,\"home\":1,\"away\":0}]','test',?)",
            (now,),
        )
    cutoff = (datetime.now(timezone.utc) - timedelta(days=120)).isoformat().replace("+00:00", "Z")
    status, detail = analytics._score_detail(conn, "hockey", cutoff)
    assert status == "ok"
    assert detail == "1/1 recent completed events with score detail"


def test_backtest_bins_use_selected_side_probability(conn):
    now = db.utcnow()
    rows = [
        # high-confidence correct picks: predicted 0.9, observed ~0.9
        *[
            (f"a{i}", "hockey", "moneyline", "v1", now, 0.9, 1, 1, 0.01, 0.105, "test", now)
            for i in range(9)
        ],
        ("a9", "hockey", "moneyline", "v1", now, 0.9, 0, 0, 0.81, 2.303, "test", now),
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


def _settled_fixture(conn):
    now = db.utcnow()
    with db.tx(conn):
        conn.execute(
            "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES ('h1','hockey','NHL','Bruins','BOS','test',?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES ('a1','hockey','NHL','Rangers','NYR','test',?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, home_score, away_score, is_final, source, ingested_at, updated_at) "
            "VALUES ('e1','hockey','NHL',?,'h1','a1','final',3,2,1,'test',?,?)",
            (now, now, now),
        )
        conn.execute(
            "INSERT INTO feature_snapshots (id, event_id, sport, model_version, features_json, created_at) "
            "VALUES ('s1','e1','hockey','v1',?,?)",
            (
                json.dumps(
                    {"home_gf_avg": 3.4, "home_ga_avg": 2.1, "away_gf_avg": 2.7, "away_ga_avg": 2.9}
                ),
                now,
            ),
        )
        conn.execute(
            "INSERT INTO predictions (id, event_id, sport, market, selection, probability, confidence, model_version, feature_snapshot_id, status, created_at, published_at) "
            "VALUES ('p1','e1','hockey','moneyline','home',0.62,0.24,'v1','s1','settled',?,?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO settlements (prediction_id, outcome, correct, brier_component, log_loss_component, settled_at) "
            "VALUES ('p1','home',1,0.1444,0.478,?)",
            (now,),
        )


def test_settled_events_include_selection_actual_and_score(conn):
    _settled_fixture(conn)
    rows = analytics.settled_events(conn, 10)
    assert len(rows) == 1
    row = rows[0]
    assert row["selection_label"] == "Bruins"
    assert row["actual_label"] == "Bruins"
    assert row["score"] == "3-2"
    assert row["correct"] == 1
    assert row["brier_component"] == 0.1444
    assert row["actual_probability"] == pytest.approx(0.62)
    assert [l["label"] for l in row["likelihoods"]] == ["Bruins", "Rangers"]
    assert [l["probability"] for l in row["likelihoods"]] == pytest.approx([0.62, 0.38])
    assert row["likelihoods"][0]["actual"] is True
    assert row["likelihoods"][0]["selected"] is True
    derived = row["derived"]
    assert derived["kind"] == "team_goals"
    flags = {item["label"]: item["actual"] for item in derived["items"]}
    assert flags["Bruins scores 2+"] is True
    assert flags["Rangers scores 2+"] is True


def test_given_missed_estimate_when_settled_events_run_then_actual_likelihood_is_other_side(conn):
    _settled_fixture(conn)
    with db.tx(conn):
        conn.execute("UPDATE settlements SET outcome = 'away', correct = 0 WHERE prediction_id = 'p1'")
    row = analytics.settled_events(conn, 10)[0]
    assert row["actual_label"] == "Rangers"
    assert row["actual_probability"] == pytest.approx(0.38)
    assert row["likelihoods"][1]["actual"] is True
    assert row["likelihoods"][1]["selected"] is False


def test_settled_events_filter_by_sport(conn):
    _settled_fixture(conn)
    assert analytics.settled_events(conn, 10, "hockey")
    assert analytics.settled_events(conn, 10, "tennis") == []


def test_settled_events_filter_by_day_and_result(conn):
    _settled_fixture(conn)
    now = datetime.now(timezone.utc)
    start = (now - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    end = (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    later = (now + timedelta(days=1)).isoformat().replace("+00:00", "Z")
    assert len(analytics.settled_events(conn, 10, start=start, end=end)) == 1
    assert analytics.settled_events(conn, 10, start=end, end=later) == []
    assert len(analytics.settled_events(conn, 10, result="matched")) == 1
    assert analytics.settled_events(conn, 10, result="missed") == []
    summary = analytics.settled_summary(conn, start=start, end=end)
    assert summary["n"] == 1
    assert summary["matched"] == 1
    assert summary["missed"] == 0


def test_track_record_covers_all_sports_and_low_confidence(conn):
    _settled_fixture(conn)
    record = analytics.track_record(conn)
    assert record["overall"]["n"] == 1
    buckets = {row["bucket"]: row for row in record["by_confidence"]}
    assert buckets["0-50%"]["n"] == 1
    calibration = analytics.calibration(conn, None, "moneyline")
    assert calibration["sport"] == "all"
    assert calibration["n"] == 1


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
