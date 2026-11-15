from types import SimpleNamespace

import pytest

from app.adapters import subq


class _Resp:
    def __init__(self, content):
        self._content = content

    def raise_for_status(self):
        return None

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


def _configure(monkeypatch, mode="flag"):
    monkeypatch.setattr(
        subq,
        "settings",
        SimpleNamespace(
            subq_api_key="test-key",
            subq_api_base="https://example.invalid/v1",
            subq_model="test-model",
            subq_mode=mode,
            subq_max_per_cycle=3,
        ),
    )


def test_disabled_without_base_and_model(conn):
    assert subq.review(conn, "p1", {"sport": "hockey"}) is None
    assert conn.execute("SELECT COUNT(*) AS n FROM subq_decisions").fetchone()["n"] == 0


def test_review_records_decision(conn, monkeypatch):
    _configure(monkeypatch)
    monkeypatch.setattr(
        subq, "_post", lambda *a, **k: _Resp('{"decision": "review", "risk": "medium", "reason": "thin data"}')
    )
    result = subq.review(conn, "p1", {"sport": "hockey", "probability": 0.6})
    assert result["decision"] == "review"
    assert result["risk"] == "medium"
    row = conn.execute("SELECT * FROM subq_decisions WHERE prediction_id = 'p1'").fetchone()
    assert row["decision"] == "review"
    assert row["fallback"] is None


def test_review_caches_decision(conn, monkeypatch):
    _configure(monkeypatch)
    calls = []
    monkeypatch.setattr(subq, "_post", lambda *a, **k: (calls.append(1), _Resp('{"decision": "publish"}'))[1])
    subq.review(conn, "p1", {})
    subq.review(conn, "p1", {})
    assert len(calls) == 1


def test_failure_falls_back_to_publish(conn, monkeypatch):
    _configure(monkeypatch)

    def boom(*args, **kwargs):
        raise RuntimeError("provider down")

    monkeypatch.setattr(subq, "_post", boom)
    result = subq.review(conn, "p1", {})
    assert result["decision"] == "publish"
    assert result["fallback"] == "provider down"
    row = conn.execute("SELECT * FROM subq_decisions WHERE prediction_id = 'p1'").fetchone()
    assert row["decision"] == "publish"


def test_unknown_decision_is_coerced(conn, monkeypatch):
    _configure(monkeypatch)
    monkeypatch.setattr(subq, "_post", lambda *a, **k: _Resp('{"decision": "bet now", "risk": "low"}'))
    assert subq.review(conn, "p1", {})["decision"] == "publish"
