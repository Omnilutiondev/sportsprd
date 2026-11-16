from __future__ import annotations

import json
import logging
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from .. import db
from . import redact

log = logging.getLogger("sportsprd.journal")


class Run:
    def __init__(self, conn, run_id: str) -> None:
        self.conn = conn
        self.run_id = run_id
        self.failed = False
        self.error: str | None = None

    def mark_failed(self, reason: str) -> None:
        self.failed = True
        self.error = reason[:300]

    @contextmanager
    def step(self, name: str) -> Iterator[None]:
        started = time_now()
        try:
            yield
        except Exception as exc:
            with db.tx(self.conn):
                self.conn.execute(
                    "INSERT INTO run_steps (run_id, step, status, detail, recorded_at) VALUES (?,?,?,?,?)",
                    (self.run_id, name, "failed", str(exc)[:300], started),
                )
            raise
        with db.tx(self.conn):
            self.conn.execute(
                "INSERT INTO run_steps (run_id, step, status, detail, recorded_at) VALUES (?,?,?,?,?)",
                (self.run_id, name, "ok", None, started),
            )

    def checkpoint(self, name: str, payload: dict | None = None) -> None:
        with db.tx(self.conn):
            self.conn.execute(
                "INSERT INTO run_checkpoints (run_id, checkpoint, payload_json, recorded_at) VALUES (?,?,?,?)",
                (self.run_id, name, json.dumps(payload or {}), time_now()),
            )


def time_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@contextmanager
def run(conn, kind: str, meta: dict | None = None) -> Iterator[Run]:
    run_id = uuid.uuid4().hex[:16]
    started = time_now()
    with db.tx(conn):
        conn.execute(
            "INSERT INTO run_journal (id, kind, status, started_at, meta_json) VALUES (?,?,?,?,?)",
            (run_id, kind, "running", started, json.dumps(meta or {})),
        )
    handle = Run(conn, run_id)
    try:
        yield handle
    except Exception as exc:
        with db.tx(conn):
            conn.execute(
                "UPDATE run_journal SET status = 'failed', finished_at = ?, meta_json = ? WHERE id = ?",
                (time_now(), json.dumps({**(meta or {}), "error": str(exc)[:300]}), run_id),
            )
        raise
    else:
        status = "failed" if handle.failed else "completed"
        meta_final = meta or {}
        if handle.error:
            meta_final = {**meta_final, "error": handle.error}
        with db.tx(conn):
            conn.execute(
                "UPDATE run_journal SET status = ?, finished_at = ?, meta_json = ? WHERE id = ?",
                (status, time_now(), json.dumps(meta_final), run_id),
            )


def record_provider_attempt(conn, provider: str, operation: str, status: str, latency_ms: int, detail: str | None = None) -> None:
    with db.tx(conn):
        conn.execute(
            "INSERT INTO provider_attempts (provider, operation, status, latency_ms, detail, attempted_at) VALUES (?,?,?,?,?,?)",
            (provider, operation, status, latency_ms, redact.text(detail) if detail else None, time_now()),
        )


def recent_runs(conn, limit: int = 20) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM run_journal ORDER BY started_at DESC LIMIT ?", (limit,)
    ).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        steps = conn.execute(
            "SELECT step, status, recorded_at FROM run_steps WHERE run_id = ? ORDER BY id", (row["id"],)
        ).fetchall()
        item["steps"] = [dict(s) for s in steps]
        out.append(item)
    return out
