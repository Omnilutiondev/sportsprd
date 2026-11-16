from types import SimpleNamespace

from app import db
from app.adapters import subq


class _Resp:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


def _configure(monkeypatch, mode="flag"):
    monkeypatch.setattr(
        subq,
        "settings",
        SimpleNamespace(
            subq_api_key="test-key",
            subq_api_base="https://example.invalid/v1",
            subq_model="subq-snap-latest",
            subq_mode=mode,
            subq_max_per_cycle=5,
            subq_publish_threshold=0.65,
            subq_abstain_threshold=0.45,
        ),
    )


def _noul(value):
    return lambda *a, **k: _Resp({"model": "subq-snap-latest", "answers": {"publish": {"type": "noul", "noul": value}}})


def test_disabled_without_key(conn):
    assert subq.review(conn, "p1", {"sport": "hockey"}) is None
    assert conn.execute("SELECT COUNT(*) AS n FROM subq_decisions").fetchone()["n"] == 0


def test_high_noul_publishes(conn, monkeypatch):
    _configure(monkeypatch)
    monkeypatch.setattr(subq, "_post", _noul(0.9))
    result = subq.review(conn, "p1", {"probability": 0.6})
    assert result["decision"] == "publish"
    assert result["risk"] == "low"


def test_middle_noul_reviews(conn, monkeypatch):
    _configure(monkeypatch)
    monkeypatch.setattr(subq, "_post", _noul(0.5))
    assert subq.review(conn, "p1", {})["decision"] == "review"


def test_low_noul_abstains(conn, monkeypatch):
    _configure(monkeypatch)
    monkeypatch.setattr(subq, "_post", _noul(0.2))
    result = subq.review(conn, "p1", {})
    assert result["decision"] == "abstain"
    assert result["risk"] == "high"


def test_review_caches_decision(conn, monkeypatch):
    _configure(monkeypatch)
    calls = []
    monkeypatch.setattr(subq, "_post", lambda *a, **k: (calls.append(1), _Resp({"answers": {"publish": {"noul": 0.8}}}))[1])
    subq.review(conn, "p1", {})
    subq.review(conn, "p1", {})
    assert len(calls) == 1


def test_cache_is_invalidated_when_model_version_changes(conn, monkeypatch):
    _configure(monkeypatch)
    calls = []
    monkeypatch.setattr(subq, "_post", lambda *a, **k: (calls.append(1), _Resp({"answers": {"publish": {"noul": 0.8}}}))[1])
    subq.review(conn, "p1", {"model_version": "v1"})
    subq.review(conn, "p1", {"model_version": "v2"})
    assert len(calls) == 2
    assert subq.cached(conn, "p1", "v2")
    assert not subq.cached(conn, "p1", "v1")


def test_failure_falls_back_to_publish(conn, monkeypatch):
    _configure(monkeypatch)

    def boom(*args, **kwargs):
        raise RuntimeError("provider down")

    monkeypatch.setattr(subq, "_post", boom)
    result = subq.review(conn, "p1", {})
    assert result["decision"] == "publish"
    assert result["fallback"] == "provider down"


def test_insufficient_credits_falls_back(conn, monkeypatch):
    _configure(monkeypatch)
    monkeypatch.setattr(subq, "_post", lambda *a, **k: _Resp({}, status_code=402))
    result = subq.review(conn, "p1", {})
    assert result["decision"] == "publish"
    assert "credits" in result["fallback"]


def _prediction(conn, prediction_id: str = "p1", model_version: str = "v1"):
    now = db.utcnow()
    with db.tx(conn):
        conn.execute(
            "INSERT INTO predictions (id, event_id, sport, market, selection, probability, confidence, "
            "model_version, status, created_at, published_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (prediction_id, "e1", "hockey", "moneyline", "home", 0.6, 0.2, model_version, "published", now, now),
        )


def test_withhold_abstains_unpublishes_current_verdict(conn):
    _prediction(conn)
    now = db.utcnow()
    with db.tx(conn):
        conn.execute(
            "INSERT INTO subq_decisions (prediction_id, decision, model_version, created_at) VALUES (?,?,?,?)",
            ("p1", "abstain", "v1", now),
        )
        conn.execute(
            "INSERT INTO clocks (id, kind, subject, due_at, status, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
            ("settle:e1:moneyline", "settle", "e1:moneyline", now, "pending", now, now),
        )
    assert subq.withhold_abstains(conn) == 1
    row = conn.execute("SELECT status, abstain_reason, published_at FROM predictions WHERE id = 'p1'").fetchone()
    assert row["status"] == "abstain"
    assert row["abstain_reason"] == "subq_abstain"
    assert row["published_at"] is None
    clock = conn.execute("SELECT status FROM clocks WHERE id = 'settle:e1:moneyline'").fetchone()
    assert clock["status"] == "met"


def test_withhold_abstains_ignores_stale_model_versions(conn):
    _prediction(conn, model_version="v2")
    with db.tx(conn):
        conn.execute(
            "INSERT INTO subq_decisions (prediction_id, decision, model_version, created_at) VALUES (?,?,?,?)",
            ("p1", "abstain", "v1", db.utcnow()),
        )
    assert subq.withhold_abstains(conn) == 0
    assert conn.execute("SELECT status FROM predictions WHERE id = 'p1'").fetchone()["status"] == "published"
