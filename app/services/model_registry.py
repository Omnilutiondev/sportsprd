from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .. import db
from ..config import settings


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def register(
    conn,
    *,
    version: str,
    sport: str,
    market: str,
    artifact: Path,
    metrics: dict,
    train_start: str | None,
    train_end: str | None,
    card: Path | None = None,
    status: str = "active",
) -> None:
    now = db.utcnow()
    with db.tx(conn):
        if status == "active":
            conn.execute(
                "UPDATE model_versions SET status = 'archived' WHERE sport = ? AND market = ? AND status = 'active'",
                (sport, market),
            )
        conn.execute(
            "INSERT OR REPLACE INTO model_versions (version, sport, market, artifact_path, sha256, trained_at, train_start, train_end, metrics_json, status, card_path) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                version,
                sport,
                market,
                str(artifact),
                sha256_file(artifact),
                now,
                train_start,
                train_end,
                json.dumps(metrics),
                status,
                str(card) if card else None,
            ),
        )
        for dataset, payload in metrics.items():
            if not isinstance(payload, dict):
                continue
            for metric, value in payload.items():
                if isinstance(value, (int, float)):
                    conn.execute(
                        "INSERT INTO model_metrics (model_version, dataset, metric, value, n, recorded_at) VALUES (?,?,?,?,?,?)",
                        (version, dataset, metric, float(value), payload.get("n"), now),
                    )


def active_models(conn) -> dict[str, dict]:
    rows = conn.execute(
        "SELECT * FROM model_versions WHERE status = 'active' ORDER BY sport, market"
    ).fetchall()
    return {f"{r['sport']}:{r['market']}": dict(r) for r in rows}


def artifact_dir() -> Path:
    path = settings.model_dir
    path.mkdir(parents=True, exist_ok=True)
    return path
