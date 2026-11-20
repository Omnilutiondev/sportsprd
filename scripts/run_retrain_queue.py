from __future__ import annotations

import argparse
import fcntl
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.services import game, sport_profile  # noqa: E402

LOCK_PATH = "/var/lib/sports-prediction/sportsprd-maintenance.lock"
PYTHON = str(ROOT / ".venv" / "bin" / "python")
TIMEOUT_SECONDS = 1800
STUCK_HOURS = 2


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _command(sport: str, market: str, title: str | None = None) -> list[str] | None:
    entry = sport_profile.training_command(sport, market)
    if not entry:
        return None
    script = ROOT / "scripts" / entry["script"]
    if not script.exists():
        return None
    args = list(entry.get("args", []))
    if title:
        args.extend(["--title", title])
    return [PYTHON, str(script), *args]


def _latest_version(conn, sport: str, market: str, title: str | None = None) -> str | None:
    row = conn.execute(
        "SELECT version FROM model_versions WHERE sport = ? AND market = ? "
        "AND COALESCE(title, '') = COALESCE(?, '') ORDER BY trained_at DESC LIMIT 1",
        (sport, market, title),
    ).fetchone()
    return row["version"] if row else None


def _latest_metrics(conn, sport: str, market: str, title: str | None = None) -> str | None:
    row = conn.execute(
        "SELECT metrics_json FROM model_versions WHERE sport = ? AND market = ? "
        "AND COALESCE(title, '') = COALESCE(?, '') ORDER BY trained_at DESC LIMIT 1",
        (sport, market, title),
    ).fetchone()
    return row["metrics_json"] if row else None


def _recover_stuck(conn) -> int:
    cutoff = _iso(datetime.now(timezone.utc) - timedelta(hours=STUCK_HOURS))
    with db.tx(conn):
        changed = conn.execute(
            "UPDATE retraining_runs SET status = 'failed', detail = 'stuck running', finished_at = ? "
            "WHERE status = 'running' AND started_at < ?",
            (db.utcnow(), cutoff),
        ).rowcount
    return changed


def _queue_summary(conn) -> dict:
    rows = conn.execute(
        "SELECT status, COUNT(*) AS n FROM retraining_runs "
        "WHERE status IN ('pending', 'running') GROUP BY status"
    ).fetchall()
    return {row["status"]: int(row["n"]) for row in rows}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lock-held", action="store_true", help="caller already holds the maintenance lock")
    parser.add_argument("--limit", type=int, default=4)
    args = parser.parse_args()

    handle = None
    if not args.lock_held:
        handle = open(LOCK_PATH, "w")
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            handle.close()
            print(json.dumps({"skipped": "maintenance lock held by another job"}))
            return 0

    conn = db.connect()
    summary = {"recovered": 0, "ran": [], "failed": 0}
    try:
        summary["recovered"] = _recover_stuck(conn)
        rows = conn.execute(
            "SELECT id, sport, market, title, trigger FROM retraining_runs "
            "WHERE status = 'pending' ORDER BY started_at LIMIT ?",
            (args.limit,),
        ).fetchall()
        for row in rows:
            command = _command(row["sport"], row["market"], row["title"])
            if command is None:
                with db.tx(conn):
                    conn.execute(
                        "UPDATE retraining_runs SET status = 'failed', detail = ?, finished_at = ? WHERE id = ?",
                        ("no training command for market", db.utcnow(), row["id"]),
                    )
                summary["failed"] += 1
                continue
            champion = _latest_version(conn, row["sport"], row["market"], row["title"])
            with db.tx(conn):
                conn.execute(
                    "UPDATE retraining_runs SET status = 'running' WHERE id = ?", (row["id"],)
                )
            started = datetime.now(timezone.utc)
            try:
                proc = subprocess.run(
                    command,
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                    timeout=TIMEOUT_SECONDS,
                )
                ok = proc.returncode == 0
                output = (proc.stdout or "").strip().splitlines()
                detail = output[-1][:300] if output else ""
                if not ok:
                    detail = ((proc.stderr or "").strip().splitlines() or [detail])[-1][:300]
            except subprocess.TimeoutExpired:
                ok = False
                detail = f"training exceeded {TIMEOUT_SECONDS}s"
            challenger = _latest_version(conn, row["sport"], row["market"], row["title"])
            metrics = _latest_metrics(conn, row["sport"], row["market"], row["title"])
            with db.tx(conn):
                conn.execute(
                    "UPDATE retraining_runs SET status = ?, detail = ?, champion_version = ?, "
                    "challenger_version = ?, metrics_json = ?, finished_at = ? WHERE id = ?",
                    (
                        "completed" if ok else "failed",
                        detail,
                        champion,
                        challenger,
                        metrics,
                        db.utcnow(),
                        row["id"],
                    ),
                )
            elapsed = (datetime.now(timezone.utc) - started).total_seconds()
            summary["ran"].append(
                {
                    "sport": row["sport"],
                    "market": row["market"],
                    "status": "completed" if ok else "failed",
                    "seconds": round(elapsed, 1),
                }
            )
            if not ok:
                summary["failed"] += 1
        summary["queue"] = _queue_summary(conn)
        game.set_fact(conn, "retrain_queue", summary)
    finally:
        conn.close()
        if handle is not None:
            handle.close()
    print(json.dumps(summary))
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
