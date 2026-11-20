from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest
from sklearn.linear_model import LogisticRegression

from app import db
from app.services import (
    calibration,
    ensemble,
    live_calibration,
    model_monitor,
    sport_profile,
    training,
)
from app.services.glicko import GLICKO_FEATURES, Glicko2, build_glicko_features


def _predictions(conn, count: int, settled_at: str, probability: float = 0.6) -> None:
    now = db.utcnow()
    with db.tx(conn):
        for index in range(count):
            prediction_id = f"p{index}"
            conn.execute(
                "INSERT INTO predictions (id, event_id, sport, market, selection, probability, confidence, "
                "model_version, status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    prediction_id,
                    f"e{index}",
                    "hockey",
                    "moneyline",
                    "home",
                    probability,
                    0.6,
                    "v1",
                    "settled",
                    now,
                ),
            )
            conn.execute(
                "INSERT INTO settlements (prediction_id, outcome, correct, brier_component, log_loss_component, settled_at) "
                "VALUES (?,?,?,?,?,?)",
                (
                    prediction_id,
                    "home",
                    1,
                    (probability - 1) ** 2,
                    -np.log(probability),
                    settled_at,
                ),
            )


def _active_model(conn, trained_at: str) -> None:
    with db.tx(conn):
        conn.execute(
            "INSERT INTO model_versions (version, sport, market, artifact_path, sha256, trained_at, metrics_json, status) "
            "VALUES ('v1','hockey','moneyline','x',?,?,'{}','active')",
            ("0" * 64, trained_at),
        )


def test_beta_calibration_is_bounded_and_monotonic():
    rng = np.random.default_rng(7)
    raw = rng.uniform(0.05, 0.95, 2000)
    outcomes = rng.binomial(1, 1 / (1 + np.exp(-3 * (raw - 0.5))))
    fitted = calibration.fit(raw, outcomes, "beta")
    grid = np.linspace(0.02, 0.98, 200)
    predicted = fitted.predict(grid)
    assert np.all((predicted >= 0) & (predicted <= 1))
    assert np.all(np.diff(predicted) >= -1e-9)


def test_bootstrap_delta_flags_a_clear_improvement():
    outcomes = np.array([0, 0, 1, 1, 0, 1, 0, 1] * 100)
    baseline = np.full(len(outcomes), 0.5)
    candidate = np.where(outcomes == 1, 0.85, 0.15)
    result = calibration.bootstrap_delta(outcomes, candidate, baseline, samples=500)
    assert result["delta"] < 0
    assert result["upper"] < 0


def test_expanding_oof_returns_predictions_after_the_first_fold():
    rng = np.random.default_rng(3)
    features = rng.normal(size=(600, 3))
    outcomes = rng.integers(0, 2, size=600)
    model_factory = LogisticRegression
    oof, target, mask = calibration.expanding_oof(model_factory, features, outcomes, folds=5)
    assert len(oof) == len(target)
    assert len(oof) == mask.sum()
    assert len(oof) < len(outcomes)


def test_given_sport_profiles_when_calibration_config_read_then_tennis_and_volleyball_use_oof():
    assert sport_profile.calibration_config("tennis") == {"mode": "oof", "method": "isotonic"}
    assert sport_profile.calibration_config("volleyball") == {"mode": "oof", "method": "beta"}
    assert sport_profile.calibration_config("hockey")["mode"] == "legacy"
    assert sport_profile.calibration_config("esports") == {"mode": "oof", "method": "isotonic"}


def test_fit_oof_pair_returns_bounded_development_and_served_calibrators():
    rng = np.random.default_rng(11)
    features = rng.normal(size=(800, 3))
    outcomes = rng.integers(0, 2, size=800)
    dates = [f"2026-{1 + index // 100:02d}-{1 + index % 28:02d}" for index in range(800)]
    dev, served = calibration.fit_oof_pair(
        LogisticRegression, features, outcomes, dates, "2026-06-01", "beta", folds=5
    )
    grid = np.linspace(0.05, 0.95, 20)
    for calibrator in (dev, served):
        predicted = calibrator.predict(grid)
        assert np.all((predicted >= 0) & (predicted <= 1))


def test_glicko2_updates_winner_and_features_are_causal():
    model = Glicko2()
    before, _ = model.rating("home")
    model.update("home", "away")
    after, _ = model.rating("home")
    assert after > before
    events = [
        {
            "id": "e1",
            "start_time_utc": "2026-01-01T00:00:00Z",
            "home_team_id": "home",
            "away_team_id": "away",
            "is_final": 1,
            "home_score": 2,
            "away_score": 1,
        }
    ]
    features = build_glicko_features(events)
    assert set(GLICKO_FEATURES) <= set(features["e1"])


def test_time_decay_weights_rank_recent_matches_higher():
    weights = training.time_decay_weights(
        ["2026-01-01", "2026-06-01", "2026-11-01"], 180.0
    )
    assert np.all(weights > 0)
    assert weights[0] < weights[1] < weights[2]


def test_blended_model_averages_probabilities():
    class Fixed:
        def __init__(self, probability):
            self.probability = probability

        def predict_proba(self, features):
            return np.tile([1 - self.probability, self.probability], (len(features), 1))

    blended = ensemble.BlendedModel([Fixed(0.2), Fixed(0.8)], [0.75, 0.25])
    predicted = blended.predict_proba(np.zeros((4, 2)))
    assert predicted[:, 1] == pytest.approx([0.35] * 4)


def _live_rows(conn, count: int = 160) -> None:
    now = db.utcnow()
    with db.tx(conn):
        conn.execute(
            "INSERT INTO model_versions (version, sport, market, artifact_path, sha256, trained_at, metrics_json, status) "
            "VALUES ('v1','tennis','moneyline','x',?,?,'{}','active')",
            ("0" * 64, now),
        )
        for index in range(count):
            correct = 1 if index % 2 == 0 else 0
            conn.execute(
                "INSERT INTO predictions (id, event_id, sport, market, selection, probability, raw_probability, "
                "confidence, model_version, status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    f"p{index}",
                    f"e{index}",
                    "tennis",
                    "moneyline",
                    "home",
                    0.6,
                    0.6,
                    0.6,
                    "v1",
                    "settled",
                    now,
                ),
            )
            conn.execute(
                "INSERT INTO settlements (prediction_id, outcome, correct, brier_component, log_loss_component, settled_at) "
                "VALUES (?,?,?,?,?,?)",
                (f"p{index}", "home", correct, 0.16, 0.51, now),
            )


def test_live_calibration_shadow_stores_without_applying(conn, tmp_path, monkeypatch):
    _live_rows(conn)
    monkeypatch.setattr(
        live_calibration,
        "settings",
        SimpleNamespace(
            live_calibration_mode="shadow",
            live_calibration_min_rows=100,
            live_calibration_min_new=10,
            model_dir=tmp_path,
        ),
    )
    result = live_calibration.refresh(conn)
    assert result["stored"][0]["status"] == "shadow"
    assert live_calibration.load(conn, "tennis", "moneyline", "v1") is None


def test_live_calibration_apply_returns_fitted_calibrator(conn, tmp_path, monkeypatch):
    _live_rows(conn)
    monkeypatch.setattr(
        live_calibration,
        "settings",
        SimpleNamespace(
            live_calibration_mode="apply",
            live_calibration_min_rows=100,
            live_calibration_min_new=0,
            model_dir=tmp_path,
        ),
    )
    live_calibration.refresh(conn)
    calibrator = live_calibration.load(conn, "tennis", "moneyline", "v1")
    assert calibrator is not None
    assert 0.0 <= float(calibrator.predict([0.6])[0]) <= 1.0


def test_given_no_new_settlements_when_monitor_runs_then_status_is_no_new_data(conn):
    _active_model(conn, "2026-11-17T00:00:00Z")
    _predictions(conn, 60, "2026-11-16T00:00:00Z")
    result = model_monitor.evaluate(conn)
    window = result["windows"][0]
    assert window["new_settled"] == 0
    assert window["status"] == "no_new_data"
    assert result["triggers"] == []


def test_given_settlements_after_training_when_monitor_runs_then_new_settled_is_counted(conn):
    _active_model(conn, "2026-11-16T00:00:00Z")
    _predictions(conn, 60, "2026-11-16T12:00:00Z")
    result = model_monitor.evaluate(conn)
    window = result["windows"][0]
    assert window["new_settled"] == 60
    assert window["status"] in {"ok", "cooldown"}


def test_given_new_columns_when_schema_initialised_then_monitor_table_has_them(conn):
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(model_monitor_windows)")}
    assert {"new_settled", "log_loss_lower", "log_loss_upper", "significant"} <= columns
    assert db.schema_version(conn) == db.SCHEMA_VERSION
