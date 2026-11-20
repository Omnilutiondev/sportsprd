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
    title: str | None = None,
) -> None:
    now = db.utcnow()
    with db.tx(conn):
        if status == "active":
            conn.execute(
                "UPDATE model_versions SET status = 'archived' "
                "WHERE sport = ? AND market = ? AND COALESCE(title, '') = COALESCE(?, '') "
                "AND status = 'active'",
                (sport, market, title),
            )
        conn.execute(
            "INSERT OR REPLACE INTO model_versions (version, sport, market, title, artifact_path, sha256, trained_at, train_start, train_end, metrics_json, status, card_path) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                version,
                sport,
                market,
                title,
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


TOTALS_MIN_AUC = 0.58
TOTALS_MAX_BRIER = 0.235


def totals_gate(metrics: dict) -> dict:
    auc = metrics.get("auc")
    brier = metrics.get("brier")
    reasons = []
    if auc is None or float(auc) < TOTALS_MIN_AUC:
        reasons.append(f"auc {auc} < {TOTALS_MIN_AUC}")
    if brier is None or float(brier) > TOTALS_MAX_BRIER:
        reasons.append(f"brier {brier} > {TOTALS_MAX_BRIER}")
    return {"pass": not reasons, "reasons": reasons, "auc": auc, "brier": brier}


def choose_status(
    conn,
    *,
    sport: str,
    market: str,
    validation_log_loss: float,
    train_end: str | None,
    force: bool = False,
    title: str | None = None,
) -> str:
    """Champion/challenger policy.

    A refit on a wider training window leaves the walk-forward validation score
    unchanged, so it cannot clear a "beat the champion" margin. Treat that case
    as a promotion as long as it is not materially worse.
    """
    if force:
        return "active"
    active = conn.execute(
        "SELECT metrics_json, train_end FROM model_versions "
        "WHERE sport = ? AND market = ? AND COALESCE(title, '') = COALESCE(?, '') AND status = 'active'",
        (sport, market, title),
    ).fetchone()
    if not active:
        return "active"
    try:
        active_val = json.loads(active["metrics_json"])["validation_calibrated"]["log_loss"]
    except (KeyError, TypeError, ValueError):
        return "active"
    if validation_log_loss < active_val - 0.002:
        return "active"
    if (train_end or "") > (active["train_end"] or "") and validation_log_loss <= active_val + 0.0005:
        return "active"
    return "challenger"


def active_models(conn) -> dict[str, dict]:
    rows = conn.execute(
        "SELECT * FROM model_versions WHERE status = 'active' ORDER BY sport, market, title"
    ).fetchall()
    return {
        f"{r['sport']}:{r['market']}:{r['title'] or ''}": dict(r) for r in rows
    }


def artifact_dir() -> Path:
    path = settings.model_dir
    path.mkdir(parents=True, exist_ok=True)
    return path
