from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from .. import db
from . import redact


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def open_clock(conn, kind: str, subject: str, due_at: datetime) -> str:
    clock_id = f"{kind}:{subject}"
    now = db.utcnow()
    with db.tx(conn):
        conn.execute(
            "INSERT INTO clocks (id, kind, subject, due_at, status, created_at, updated_at) VALUES (?,?,?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET due_at = excluded.due_at, status = 'pending', updated_at = excluded.updated_at",
            (clock_id, kind, subject, _iso(due_at), "pending", now, now),
        )
    return clock_id


def resolve_clock(conn, kind: str, subject: str) -> None:
    with db.tx(conn):
        conn.execute(
            "UPDATE clocks SET status = 'met', updated_at = ? WHERE id = ? AND status IN ('pending', 'breached')",
            (db.utcnow(), f"{kind}:{subject}"),
        )


def breach_clocks(conn) -> int:
    now = db.utcnow()
    with db.tx(conn):
        return conn.execute(
            "UPDATE clocks SET status = 'breached', updated_at = ? WHERE status = 'pending' AND due_at < ?",
            (now, now),
        ).rowcount


def open_clocks(conn, limit: int = 50) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM clocks WHERE status IN ('pending', 'breached') ORDER BY due_at LIMIT ?", (limit,)
    ).fetchall()
    return [dict(r) for r in rows]


def set_fact(conn, key: str, value) -> None:
    with db.tx(conn):
        conn.execute(
            "INSERT OR REPLACE INTO board_facts (key, value_json, updated_at) VALUES (?,?,?)",
            (key, json.dumps(redact.value(value)), db.utcnow()),
        )


def facts(conn) -> dict:
    rows = conn.execute("SELECT key, value_json, updated_at FROM board_facts").fetchall()
    return {r["key"]: {"value": json.loads(r["value_json"]), "updated_at": r["updated_at"]} for r in rows}


def enqueue_vetting(conn, prediction_id: str, risk: str) -> None:
    exists = conn.execute(
        "SELECT 1 FROM vetting_queue WHERE prediction_id = ? AND status = 'open'", (prediction_id,)
    ).fetchone()
    if exists:
        return
    with db.tx(conn):
        conn.execute(
            "INSERT INTO vetting_queue (prediction_id, risk, status, created_at) VALUES (?,?,?,?)",
            (prediction_id, risk, "open", db.utcnow()),
        )


def vetting_queue(conn, limit: int = 50) -> list[dict]:
    rows = conn.execute(
        "SELECT v.*, p.event_id, p.market, p.probability, p.confidence FROM vetting_queue v "
        "JOIN predictions p ON p.id = v.prediction_id WHERE v.status = 'open' ORDER BY v.created_at LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]


def claim_resource(conn, resource: str, holder: str, ttl_seconds: int = 600) -> bool:
    now = datetime.now(timezone.utc)
    lease = _iso(now + timedelta(seconds=ttl_seconds))
    with db.tx(conn):
        row = conn.execute("SELECT holder, leased_until FROM claims WHERE resource = ?", (resource,)).fetchone()
        if row and row["leased_until"] >= _iso(now) and row["holder"] != holder:
            return False
        conn.execute(
            "INSERT OR REPLACE INTO claims (resource, holder, leased_until, created_at, updated_at) VALUES (?,?,?,?,?)",
            (resource, holder, lease, db.utcnow(), db.utcnow()),
        )
    return True


def release_resource(conn, resource: str, holder: str) -> None:
    with db.tx(conn):
        conn.execute("DELETE FROM claims WHERE resource = ? AND holder = ?", (resource, holder))


def model_reputation(conn) -> list[dict]:
    rows = conn.execute(
        """
        SELECT p.model_version,
               COUNT(*) AS n,
               AVG(s.correct) AS accuracy,
               AVG(s.brier_component) AS brier,
               AVG(s.log_loss_component) AS log_loss
        FROM settlements s JOIN predictions p ON p.id = s.prediction_id
        GROUP BY p.model_version ORDER BY p.model_version
        """
    ).fetchall()
    return [dict(r) for r in rows]
