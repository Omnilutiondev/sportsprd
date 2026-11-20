from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app import db
from app.adapters import subq_context
from app.services import (
    context_signals,
    market_consensus,
    model_monitor,
    outlier_shield,
    prediction_diagnostics,
    sport_profile,
)


def test_sport_profiles_validate_and_share_12h_cooldown():
    for sport in ("hockey", "tennis", "volleyball", "esports", "basketball"):
        profile = sport_profile.get(sport)
        assert profile is not None
        sport_profile.validate(profile)
        assert profile["retraining"]["cooldown_hours"] == 12
        assert sport_profile.min_new_settled(sport) >= 20
        assert sport_profile.model_structure(sport)["features"] in {"base", "advanced"}
        vector = sport_profile.mechanism_vector(profile)
        assert len(vector) == 3
        assert all(0.0 <= value <= 1.0 for value in vector)
    assert sport_profile.get("volleyball")["market_available"] is False
    assert sport_profile.get("esports")["market_available"] is False
    assert sport_profile.get("basketball")["baseline_family"] == "elo"


def test_skellam_probability_is_bounded_and_directional():
    assert 0.0 <= outlier_shield.skellam_home_win(2.8, 2.8) <= 1.0
    assert outlier_shield.skellam_home_win(3.2, 2.0) > 0.5
    assert outlier_shield.skellam_home_win(2.0, 3.2) < 0.5


def test_backtest_residuals_use_selected_side_correctness(conn):
    now = db.utcnow()
    with db.tx(conn):
        conn.execute("DELETE FROM backtest_predictions")
        rows = []
        for index in range(30):
            if index < 10:
                probability, outcome, correct = 0.9, 0, 1
            elif index < 20:
                probability, outcome, correct = 0.8, 1, 0
            else:
                probability, outcome, correct = 0.6, 1, 1
            rows.append(
                (
                    f"b{index}",
                    "hockey",
                    "moneyline",
                    "v1",
                    now,
                    probability,
                    outcome,
                    correct,
                    0.0,
                    0.0,
                    "test",
                    now,
                )
            )
        conn.executemany(
            "INSERT INTO backtest_predictions "
            "(id, sport, market, model_version, start_time_utc, probability, outcome, correct, brier, log_loss, split, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            rows,
        )
    quantiles = outlier_shield._residual_quantiles(conn, "hockey", "moneyline")
    assert quantiles["q90"] == pytest.approx(0.8)
    assert quantiles["q95"] == pytest.approx(0.8)


def test_given_hockey_features_when_outlier_shield_runs_then_skellam_baseline_is_used(conn):
    features = {
        "home_gf_avg": 3.4,
        "home_ga_avg": 2.1,
        "away_gf_avg": 2.7,
        "away_ga_avg": 2.9,
    }
    result = outlier_shield.evaluate(conn, "hockey", "moneyline", 0.72, features)
    assert result["baseline_family"] == "skellam"
    assert 0.0 <= result["baseline_probability"] <= 1.0
    assert result["disagreement"] == pytest.approx(abs(0.72 - result["baseline_probability"]))
    assert result["flag"] in {"normal", "watch", "volatile", "abstain"}


def test_given_tennis_elo_when_outlier_shield_runs_then_elo_baseline_is_used(conn):
    result = outlier_shield.evaluate(conn, "tennis", "moneyline", 0.7, {"elo_diff": 120.0})
    assert result["baseline_family"] == "elo"
    assert result["baseline_probability"] > 0.5
    assert result["conformal_lower"] <= 0.7 <= result["conformal_upper"]


def test_given_large_disagreement_when_outlier_shield_runs_then_flag_escalates(conn):
    result = outlier_shield.evaluate(conn, "tennis", "moneyline", 0.95, {"elo_diff": -400.0})
    assert result["disagreement"] > 0.25
    assert result["flag"] == "abstain"


def test_given_away_selection_when_diagnostics_record_then_home_probability_is_compared(conn):
    with db.tx(conn):
        prediction_diagnostics.record(
            conn,
            "p2",
            "e2",
            "tennis",
            "moneyline",
            0.70,
            "v1",
            {"elo_diff": 120.0},
            selection="away",
        )
    row = conn.execute("SELECT * FROM prediction_diagnostics WHERE prediction_id = 'p2'").fetchone()
    assert row["selection"] == "away"
    assert row["champion_probability"] == pytest.approx(0.30)
    assert row["baseline_probability"] > 0.5
    assert row["disagreement"] == pytest.approx(row["baseline_probability"] - 0.30)


def test_given_checklist_and_factors_when_diagnostics_record_then_confidence_and_lean_are_stored(conn):
    checklist = {
        "sections": [
            {
                "title": "Form",
                "items": [
                    {"id": "form", "label": "Recent form", "status": "clear", "lean": "home", "weight": 1},
                    {"id": "missing", "label": "Missing", "status": "unavailable", "lean": None, "weight": 1},
                ],
            }
        ]
    }
    factors = {
        "sections": [
            {
                "title": "Market",
                "items": [
                    {"id": "drift", "label": "Drift", "status": "favours_away", "lean": "away", "weight": 2}
                ],
            }
        ]
    }
    features = {
        "home_gf_avg": 3.0,
        "home_ga_avg": 2.5,
        "away_gf_avg": 2.4,
        "away_ga_avg": 2.8,
    }
    with db.tx(conn):
        payload = prediction_diagnostics.record(
            conn,
            "p1",
            "e1",
            "hockey",
            "moneyline",
            0.65,
            "v1",
            features,
            checklist,
            factors,
        )
    row = conn.execute("SELECT * FROM prediction_diagnostics WHERE prediction_id = 'p1'").fetchone()
    assert row is not None
    assert 0.0 <= row["confidence_score"] <= 1.0
    assert 0.0 <= row["data_quality"] <= 1.0
    assert row["selection"] == "home"
    assert row["champion_probability"] == pytest.approx(0.65)
    assert row["lean"] == "away"
    assert row["lean_score"] == pytest.approx(-1 / 3, abs=1e-3)
    assert row["lean_coverage"] == pytest.approx(0.75)
    assert row["flag"] in {"normal", "watch", "volatile", "abstain"}
    assert json.loads(row["lean_contributions_json"]) == payload["lean_contributions"]


def test_lean_strength_is_not_multiplied_by_low_coverage():
    checklist = {
        "sections": [
            {
                "title": "Fatigue",
                "items": [
                    {"id": "b2b", "label": "Back-to-back", "status": "flag", "lean": "away"},
                    *[
                        {"id": f"missing_{index}", "label": "Missing", "status": "unavailable", "lean": None}
                        for index in range(14)
                    ],
                ],
            }
        ]
    }
    lean = prediction_diagnostics._lean(checklist, None)
    assert lean["lean_strength"] == pytest.approx(1.0)
    assert lean["lean_coverage"] == pytest.approx(2 / 16, abs=1e-3)
    assert lean["lean_confidence"] == pytest.approx(1 / 3, abs=1e-3)
    assert lean["lean_available"] == 1
    assert lean["lean"] is None


def test_lean_weights_attention_items():
    checklist = {
        "sections": [
            {
                "title": "Expected goals",
                "items": [
                    {"id": "xg", "label": "xG", "status": "flag", "lean": "home"},
                    {"id": "missing", "label": "Missing", "status": "unavailable", "lean": None},
                ],
            }
        ]
    }
    lean = prediction_diagnostics._lean(checklist, None)
    assert lean["contributions"][0]["weight"] == 2.0
    assert lean["lean_score"] == pytest.approx(1.0)


def test_model_registry_partitions_active_models_by_title(conn, tmp_path):
    from app.services import model_registry

    artifact = tmp_path / "model.joblib"
    artifact.write_bytes(b"model")
    metrics = {"validation_calibrated": {"log_loss": 0.65}}
    model_registry.register(
        conn,
        version="d1",
        sport="esports",
        market="moneyline",
        artifact=artifact,
        metrics=metrics,
        train_start=None,
        train_end="2026-01-01",
        title="Dota 2",
    )
    model_registry.register(
        conn,
        version="c1",
        sport="esports",
        market="moneyline",
        artifact=artifact,
        metrics=metrics,
        train_start=None,
        train_end="2026-01-01",
        title="CS2",
    )
    active = model_registry.active_models(conn)
    assert "esports:moneyline:Dota 2" in active
    assert "esports:moneyline:CS2" in active

    model_registry.register(
        conn,
        version="c2",
        sport="esports",
        market="moneyline",
        artifact=artifact,
        metrics=metrics,
        train_start=None,
        train_end="2026-02-01",
        title="CS2",
    )
    statuses = {
        row["version"]: row["status"]
        for row in conn.execute("SELECT version, status FROM model_versions")
    }
    assert statuses == {"d1": "active", "c1": "archived", "c2": "active"}


def test_totals_gate_requires_auc_and_brier():
    from app.services import model_registry

    assert model_registry.totals_gate({"auc": 0.60, "brier": 0.23})["pass"] is True
    assert model_registry.totals_gate({"auc": 0.55, "brier": 0.23})["pass"] is False
    assert model_registry.totals_gate({"auc": 0.60, "brier": 0.25})["pass"] is False


def test_given_insufficient_settlements_when_monitor_runs_then_window_is_stored_without_trigger(conn):
    now = db.utcnow()
    with db.tx(conn):
        conn.execute(
            "INSERT INTO model_versions (version, sport, market, artifact_path, sha256, trained_at, metrics_json, status) "
            "VALUES ('v1','hockey','moneyline','x',?,?,'{}','active')",
            ("0" * 64, now),
        )
    result = model_monitor.evaluate(conn)
    assert result["triggers"] == []
    window = result["windows"][0]
    assert window["status"] == "insufficient_sample"
    stored = conn.execute("SELECT COUNT(*) AS n FROM model_monitor_windows").fetchone()
    assert stored["n"] == 1


def test_given_recent_retraining_run_when_cooldown_checked_then_12h_window_is_active(conn):
    now = db.utcnow()
    with db.tx(conn):
        conn.execute(
            "INSERT INTO retraining_runs (sport, market, trigger, status, started_at) "
            "VALUES ('hockey','moneyline','test','shadow',?)",
            (now,),
        )
    assert model_monitor._cooldown_active(conn, "hockey", "moneyline") is True


def test_given_odds_snapshot_when_consensus_runs_then_probability_is_de_vigged(conn):
    now = db.utcnow()
    start = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat().replace("+00:00", "Z")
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
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) "
            "VALUES ('e1','hockey','NHL',?,'h1','a1','scheduled',0,'test',?,?)",
            (start, now, now),
        )
        for side, price in (("Bruins", 1.80), ("Rangers", 2.20)):
            conn.execute(
                "INSERT INTO odds_normalized (event_id, provider, market, side, line, decimal_odds, captured_at) "
                "VALUES ('e1','test','h2h',?,NULL,?,?)",
                (side, price, now),
            )
    probability = market_consensus.consensus_probability(conn, "e1", "Bruins")
    assert probability == pytest.approx((1 / 1.8) / ((1 / 1.8) + (1 / 2.2)), abs=1e-4)
    assert market_consensus.capture(conn, "hockey") == {"skipped": "market consensus disabled"}


def test_given_context_signals_when_stored_then_weighted_summary_is_returned(conn):
    payload = {
        "availability_impact": -0.5,
        "morale_impact": -0.25,
        "coaching_stability": 0.0,
        "travel_disruption": -0.75,
        "evidence_confidence": 0.8,
    }
    with db.tx(conn):
        context_signals.store(conn, "e1", "hockey", "test", payload, [{"url": "https://example.com"}], "h1")
    result = context_signals.summary(conn, "e1")
    assert result["available"] is True
    assert result["coverage"] == 1.0
    assert result["score"] == pytest.approx(-0.375)
    assert result["confidence"] == pytest.approx(0.8)


def test_given_out_of_range_context_signal_when_validated_then_value_error_is_raised():
    with pytest.raises(ValueError):
        context_signals.validate({"availability_impact": 1.5, "evidence_confidence": 0.5})


def test_given_open_events_and_sports_when_budget_runs_then_limits_scale(conn, monkeypatch):
    monkeypatch.setattr(
        subq_context,
        "settings",
        SimpleNamespace(
            subq_context_daily_token_budget=1000,
            subq_context_max_events_per_day=10,
            subq_context_tokens_per_event=500,
            subq_context_tokens_per_sport=1000,
            subq_context_tokens_per_retrain=100,
            subq_context_daily_token_ceiling=100000,
            subq_context_max_events_ceiling=1000,
            retrain_cooldown_hours=12,
        ),
    )
    now = db.utcnow()
    start = (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat().replace("+00:00", "Z")
    with db.tx(conn):
        for index, sport in enumerate(("hockey", "hockey", "tennis", "tennis")):
            conn.execute(
                "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) "
                "VALUES (?,?,?,?,?,?,'scheduled',0,'test',?,?)",
                (f"b{index}", sport, "L", start, f"h{index}", f"a{index}", now, now),
            )
    limits = subq_context.budget(conn)
    assert limits["sports"] == 2
    assert limits["open_events"] == 4
    assert limits["retrains_per_day"] == 2
    assert limits["tokens"] == 4400
    assert limits["events"] == 10


def test_given_subq_answers_when_context_extract_runs_then_scores_are_parsed(conn, monkeypatch):
    monkeypatch.setattr(
        subq_context,
        "settings",
        SimpleNamespace(
            subq_api_key="test",
            subq_api_base="https://example.invalid/v1",
            subq_model="subq-snap-latest",
            context_signals_mode="internal",
            subq_context_daily_token_budget=1000000,
            subq_context_max_events_per_day=300,
            subq_context_max_tokens_per_request=4000,
            subq_context_tokens_per_event=12000,
            subq_context_tokens_per_sport=250000,
            subq_context_tokens_per_retrain=100000,
            subq_context_daily_token_ceiling=24000000,
            subq_context_max_events_ceiling=3000,
            retrain_cooldown_hours=12,
        ),
    )

    class Response:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {
                "answers": {
                    "availability_impact": {"score": 0.5},
                    "morale_impact": {"score": 1.0},
                    "coaching_stability": {"score": 2.0},
                    "travel_disruption": {"score": 2.5},
                    "evidence_confidence": {"score": 3.6},
                }
            }

    monkeypatch.setattr(subq_context, "_post", lambda *args, **kwargs: Response())
    signals = subq_context.extract(conn, "Team news text", "test")
    assert signals["availability_impact"] == -0.75
    assert signals["evidence_confidence"] == 0.9
    assert context_signals.refresh(conn) == {"skipped": "context signals disabled"}
