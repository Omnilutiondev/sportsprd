from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Callable

from .. import db
from . import redact

log = logging.getLogger("sportsprd.queue")

MAX_ATTEMPTS = 3


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def enqueue(conn, kind: str, payload: dict | None = None, run_after: datetime | None = None, job_id: str | None = None) -> str:
    now = db.utcnow()
    jid = job_id or uuid.uuid4().hex[:16]
    with db.tx(conn):
        conn.execute(
            "INSERT OR IGNORE INTO jobs (id, kind, payload_json, status, attempts, run_after, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (jid, kind, json.dumps(payload or {}), "pending", 0, _iso(run_after or _now()), now, now),
        )
    return jid


def claim(conn, worker: str, lease_seconds: int = 300, limit: int = 5) -> list[dict]:
    now = _now()
    now_s = _iso(now)
    lease = _iso(now + timedelta(seconds=lease_seconds))
    claimed: list[dict] = []
    with db.tx(conn):
        rows = conn.execute(
            "SELECT * FROM jobs WHERE status = 'pending' AND run_after <= ? "
            "AND (lease_until IS NULL OR lease_until < ?) ORDER BY created_at LIMIT ?",
            (now_s, now_s, limit),
        ).fetchall()
        for row in rows:
            updated = conn.execute(
                "UPDATE jobs SET status = 'running', lease_until = ?, attempts = attempts + 1, updated_at = ? "
                "WHERE id = ? AND status = 'pending'",
                (lease, now_s, row["id"]),
            ).rowcount
            if updated:
                item = dict(row)
                item["attempts"] += 1
                item["worker"] = worker
                claimed.append(item)
    return claimed


def complete(conn, job_id: str) -> None:
    with db.tx(conn):
        conn.execute(
            "UPDATE jobs SET status = 'done', lease_until = NULL, updated_at = ? WHERE id = ?",
            (db.utcnow(), job_id),
        )


def fail(conn, job_id: str, error: str) -> str:
    now = _now()
    with db.tx(conn):
        row = conn.execute("SELECT attempts FROM jobs WHERE id = ?", (job_id,)).fetchone()
        attempts = int(row["attempts"]) if row else MAX_ATTEMPTS
        if attempts >= MAX_ATTEMPTS:
            conn.execute(
                "UPDATE jobs SET status = 'dead', lease_until = NULL, last_error = ?, updated_at = ? WHERE id = ?",
                (redact.text(error)[:500], db.utcnow(), job_id),
            )
            return "dead"
        backoff = timedelta(seconds=60 * attempts)
        conn.execute(
            "UPDATE jobs SET status = 'pending', lease_until = NULL, last_error = ?, run_after = ?, updated_at = ? WHERE id = ?",
            (redact.text(error)[:500], _iso(now + backoff), db.utcnow(), job_id),
        )
        return "retry"


def reap(conn) -> dict:
    """Return expired leases to the queue and close runs abandoned by a killed process."""
    now = _now()
    now_s = _iso(now)
    requeued = 0
    dead = 0
    cutoff = _iso(now - timedelta(minutes=30))
    with db.tx(conn):
        rows = conn.execute(
            "SELECT id, attempts FROM jobs WHERE status = 'running' AND lease_until IS NOT NULL AND lease_until < ?",
            (now_s,),
        ).fetchall()
        for row in rows:
            if int(row["attempts"]) >= MAX_ATTEMPTS:
                conn.execute(
                    "UPDATE jobs SET status = 'dead', lease_until = NULL, last_error = ?, updated_at = ? WHERE id = ?",
                    ("lease expired", now_s, row["id"]),
                )
                dead += 1
            else:
                conn.execute(
                    "UPDATE jobs SET status = 'pending', lease_until = NULL, run_after = ?, updated_at = ? WHERE id = ?",
                    (now_s, now_s, row["id"]),
                )
                requeued += 1
        conn.execute(
            "UPDATE run_journal SET status = 'failed', finished_at = ? WHERE status = 'running' AND started_at < ?",
            (now_s, cutoff),
        )
    return {"requeued": requeued, "dead": dead}


def drain(conn, handlers: dict[str, Callable], worker: str = "worker", max_jobs: int = 100) -> dict:
    reaped = reap(conn)
    processed = 0
    failed = 0
    while processed < max_jobs:
        jobs = claim(conn, worker)
        if not jobs:
            break
        for job in jobs:
            handler = handlers.get(job["kind"])
            if not handler:
                fail(conn, job["id"], f"no handler for {job['kind']}")
                failed += 1
                processed += 1
                continue
            try:
                handler(conn, json.loads(job["payload_json"]))
                complete(conn, job["id"])
            except Exception as exc:  # noqa: BLE001
                log.warning("job_failed", extra={"status": "error", "event_id": job["id"]})
                fail(conn, job["id"], str(exc))
                failed += 1
            processed += 1
    return {"processed": processed, "failed": failed, "reaped": reaped}


def stats(conn) -> dict:
    rows = conn.execute("SELECT status, COUNT(*) AS n FROM jobs GROUP BY status").fetchall()
    counts = {r["status"]: r["n"] for r in rows}
    recent = conn.execute(
        "SELECT id, kind, status, attempts, last_error, updated_at FROM jobs ORDER BY updated_at DESC LIMIT 10"
    ).fetchall()
    return {"counts": counts, "recent": [dict(r) for r in recent]}
