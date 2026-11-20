from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import db
from ..config import settings
from . import game

ROOT = Path(__file__).resolve().parents[2]

log = logging.getLogger("sportsprd.runpod")

UNRESOLVED_ABANDON_DAYS = 7
PROVIDER_WINDOW_HOURS = 24
UI_CHECK_STALE_HOURS = 48
CYCLE_STALE_MINUTES = 75
CLEANUP_DAYS = 30
CHECK_RETENTION_DAYS = 180


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _due(conn, key: str, hours: float) -> bool:
    row = conn.execute("SELECT updated_at FROM board_facts WHERE key = ?", (key,)).fetchone()
    if not row or not row["updated_at"]:
        return True
    moment = _parse(row["updated_at"])
    if moment is None:
        return True
    return (_now() - moment).total_seconds() >= hours * 3600


def _find_error(value, path: str = "") -> str | None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "error" and item:
                return f"{path}{key}: {str(item)[:120]}"
            found = _find_error(item, f"{path}{key}.")
            if found:
                return found
        if isinstance(value.get("errors"), list) and value["errors"]:
            return f"{path}errors: {str(value['errors'][0])[:120]}"
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found = _find_error(item, f"{path}{index}.")
            if found:
                return found
    return None


def refresh_unresolved_results(conn) -> dict:
    """Retry result sources for events whose predictions are still unresolved."""
    if not _due(conn, "runpod_unresolved_refresh", 6):
        return {"skipped": True}
    sources = {
        row["source"]
        for row in conn.execute(
            "SELECT DISTINCT e.source FROM predictions p JOIN events e ON e.id = p.event_id "
            "WHERE p.status = 'unresolved' AND e.is_final = 0"
        )
    }
    out: dict = {"sources": sorted(source for source in sources if source)}
    if "hockey-europe" in sources:
        from ..adapters import hockey_europe

        try:
            out["hockey-europe"] = hockey_europe.refresh(conn)
        except Exception as exc:  # noqa: BLE001
            out["hockey-europe"] = {"error": str(exc)[:200]}
    if sources & {"opendota", "liquipedia", "pandascore"}:
        from ..adapters import dota

        try:
            out["dota"] = dota.history(conn, pages=3)
        except Exception as exc:  # noqa: BLE001
            out["dota"] = {"error": str(exc)[:200]}
    game.set_fact(conn, "runpod_unresolved_refresh", out)
    return out


def abandon_stale_unresolved(conn, days: int = UNRESOLVED_ABANDON_DAYS) -> dict:
    """Close unresolved rows once a result is old enough that it will not arrive."""
    cutoff = _iso(_now() - timedelta(days=days))
    rows = conn.execute(
        "SELECT p.id, p.event_id, p.market, p.sport, e.source FROM predictions p "
        "JOIN events e ON e.id = p.event_id "
        "WHERE p.status = 'unresolved' AND e.start_time_utc < ?",
        (cutoff,),
    ).fetchall()
    by_sport: dict[str, int] = {}
    with db.tx(conn):
        for row in rows:
            conn.execute(
                "UPDATE predictions SET status = 'abandoned', abstain_reason = ? WHERE id = ?",
                (f"no final result after {days}d", row["id"]),
            )
            game.resolve_clock(conn, "settle", f"{row['event_id']}:{row['market']}")
            by_sport[row["sport"]] = by_sport.get(row["sport"], 0) + 1
    return {"abandoned": len(rows), "by_sport": by_sport}


def queue_retraining(conn) -> dict:
    """Turn model-monitor triggers into retraining rows the retrain timer can run."""
    row = conn.execute("SELECT value_json FROM board_facts WHERE key = 'model_monitor'").fetchone()
    if not row:
        return {"queued": 0, "skipped": 0}
    try:
        payload = json.loads(row["value_json"])
    except (TypeError, ValueError):
        return {"queued": 0, "skipped": 0}
    triggers = payload.get("triggered") or []
    queued = skipped = 0
    inserted = []
    for trigger in triggers:
        sport = trigger.get("sport")
        market = trigger.get("market")
        title = trigger.get("title")
        if not sport or not market:
            continue
        existing = conn.execute(
            "SELECT 1 FROM retraining_runs WHERE sport = ? AND market = ? "
            "AND COALESCE(title, '') = COALESCE(?, '') "
            "AND status IN ('pending', 'running') LIMIT 1",
            (sport, market, title),
        ).fetchone()
        if existing:
            skipped += 1
            continue
        reasons = ",".join(trigger.get("hard", []) + trigger.get("soft", [])) or "monitor"
        with db.tx(conn):
            conn.execute(
                "INSERT OR IGNORE INTO retraining_runs "
                "(sport, market, title, trigger, status, detail, champion_version, metrics_json, started_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    sport,
                    market,
                    title,
                    f"monitor:{reasons}",
                    "pending",
                    "queued by run pod",
                    trigger.get("model_version"),
                    json.dumps(trigger.get("metrics", {})),
                    db.utcnow(),
                ),
            )
        queued += 1
        inserted.append({"sport": sport, "market": market, "title": title, "reasons": reasons})
    summary = {"queued": queued, "skipped": skipped, "items": inserted}
    if queued:
        game.set_fact(conn, "retrain_queue", summary)
    return summary


def _provider_health(conn) -> tuple[str, str]:
    cutoff = _iso(_now() - timedelta(hours=PROVIDER_WINDOW_HOURS))
    failures = conn.execute(
        "SELECT provider, COUNT(*) AS n, MAX(attempted_at) AS last FROM provider_attempts "
        "WHERE status != 'ok' AND attempted_at >= ? GROUP BY provider ORDER BY n DESC",
        (cutoff,),
    ).fetchall()
    errors = []
    for fact in conn.execute("SELECT key, value_json, updated_at FROM board_facts"):
        if fact["updated_at"] and fact["updated_at"] < cutoff:
            continue
        try:
            value = json.loads(fact["value_json"])
        except (TypeError, ValueError):
            continue
        found = _find_error(value)
        if found:
            errors.append(f"{fact['key']} ({found})")
    parts = []
    if failures:
        parts.append(
            "failed: " + ", ".join(f"{row['provider']} x{row['n']}" for row in failures[:4])
        )
    if errors:
        parts.append("fact errors: " + "; ".join(errors[:3]))
    if parts:
        status = "fail" if failures and failures[0]["n"] >= 3 else "warn"
        return status, " · ".join(parts)
    return "ok", "no provider failures or error facts in the last 24h"


def _tennis_score_detail(conn) -> tuple[str, str]:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM events WHERE sport = 'tennis' AND is_final = 1 "
        "AND (score_detail IS NULL OR score_detail LIKE '{%')"
    ).fetchone()
    missing = int(row["n"] or 0)
    return ("ok" if missing == 0 else "warn"), f"{missing} tennis finals without set detail"


def _tbd_watch(conn) -> tuple[str, str]:
    now = db.utcnow()
    upcoming = conn.execute(
        "SELECT COUNT(*) AS n FROM events e "
        "JOIN teams th ON th.id = e.home_team_id JOIN teams ta ON ta.id = e.away_team_id "
        "WHERE e.is_final = 0 AND e.start_time_utc >= ? AND e.merged_into IS NULL "
        "AND (th.name LIKE 'TBD%' OR ta.name LIKE 'TBD%')",
        (now,),
    ).fetchone()["n"]
    started = conn.execute(
        "SELECT COUNT(*) AS n FROM events e "
        "JOIN teams th ON th.id = e.home_team_id JOIN teams ta ON ta.id = e.away_team_id "
        "WHERE e.is_final = 0 AND e.start_time_utc < ? AND e.merged_into IS NULL "
        "AND (th.name LIKE 'TBD%' OR ta.name LIKE 'TBD%')",
        (now,),
    ).fetchone()["n"]
    if started:
        return "fail", f"{started} started events still have TBD teams ({upcoming} upcoming TBD)"
    return ("ok" if upcoming == 0 else "warn"), f"{upcoming} upcoming events still have TBD teams"


def _ui_check(conn) -> tuple[str, str]:
    row = conn.execute("SELECT value_json, updated_at FROM board_facts WHERE key = 'ui_check'").fetchone()
    if not row:
        return "warn", "no UI check has been recorded"
    try:
        value = json.loads(row["value_json"])
    except (TypeError, ValueError):
        return "warn", "recorded UI check is unreadable"
    moment = _parse(row["updated_at"])
    age_h = ((_now() - moment).total_seconds() / 3600) if moment else None
    if value.get("status") != "pass":
        return "fail", f"last UI check failed ({len(value.get('failures') or [])} failures)"
    if age_h is not None and age_h > UI_CHECK_STALE_HOURS:
        return "warn", f"last UI check passed {age_h:.0f}h ago"
    return "ok", "last UI check passed" + (f" {age_h:.0f}h ago" if age_h is not None else "")


def _retrain_queue(conn) -> tuple[str, str]:
    rows = conn.execute(
        "SELECT status, COUNT(*) AS n, MIN(started_at) AS oldest FROM retraining_runs "
        "WHERE status IN ('pending', 'running') GROUP BY status"
    ).fetchall()
    counts = {row["status"]: int(row["n"]) for row in rows}
    pending = counts.get("pending", 0)
    running = counts.get("running", 0)
    if not pending and not running:
        return "ok", "retraining queue empty"
    oldest = min((row["oldest"] for row in rows if row["oldest"]), default=None)
    moment = _parse(oldest)
    age_h = ((_now() - moment).total_seconds() / 3600) if moment else 0
    if age_h > 12:
        return "warn", f"{pending} pending and {running} running; oldest waits {age_h:.0f}h"
    return "ok", f"{pending} pending and {running} running"


def _live_calibration(conn) -> tuple[str, str]:
    from ..config import settings

    active = conn.execute(
        "SELECT version, sport, market FROM model_versions WHERE status = 'active' ORDER BY sport, market"
    ).fetchall()
    stored = {
        (row["sport"], row["market"], row["model_version"])
        for row in conn.execute(
            "SELECT sport, market, model_version FROM live_calibrators WHERE status = 'active'"
        )
    }
    missing = [
        f"{model['sport']}/{model['market']}"
        for model in active
        if (model["sport"], model["market"], model["version"]) not in stored
    ]
    if settings.live_calibration_mode != "apply":
        return "ok", f"{settings.live_calibration_mode} mode; {len(stored)} calibrator(s) active"
    if missing:
        return "warn", "missing live calibrator: " + ", ".join(missing[:4])
    return "ok", f"{len(stored)} live calibrator(s) active"


def _board_guard(conn) -> tuple[str, str]:
    merged = conn.execute(
        "SELECT COUNT(*) AS n FROM predictions p JOIN events e ON e.id = p.event_id "
        "WHERE p.status = 'published' AND e.merged_into IS NOT NULL"
    ).fetchone()["n"]
    tbd = conn.execute(
        "SELECT COUNT(*) AS n FROM predictions p JOIN events e ON e.id = p.event_id "
        "JOIN teams th ON th.id = e.home_team_id JOIN teams ta ON ta.id = e.away_team_id "
        "WHERE p.status = 'published' AND (th.name LIKE 'TBD%' OR ta.name LIKE 'TBD%')"
    ).fetchone()["n"]
    stale_cutoff = _iso(_now() - timedelta(hours=36))
    stale = conn.execute(
        "SELECT COUNT(*) AS n FROM predictions p JOIN events e ON e.id = p.event_id "
        "WHERE p.status = 'published' AND e.start_time_utc < ?",
        (stale_cutoff,),
    ).fetchone()["n"]
    if merged or tbd:
        return "fail", f"{merged} published on merged events, {tbd} published on TBD events"
    if stale:
        return "warn", f"{stale} published predictions are 36h past their start time"
    return "ok", "published board matches the visible event set"


def _schema_version(conn) -> tuple[str, str]:
    row = conn.execute("SELECT MAX(version) AS version FROM schema_migrations").fetchone()
    applied = int(row["version"] or 0)
    if applied != db.SCHEMA_VERSION:
        return "fail", f"schema at v{applied}, code expects v{db.SCHEMA_VERSION}"
    return "ok", f"schema v{applied} matches code"


def _deploy_drift(conn) -> tuple[str, str]:
    row = conn.execute(
        "SELECT value_json, updated_at FROM board_facts WHERE key = 'deploy'"
    ).fetchone()
    if not row:
        return "warn", "no deploy record; run scripts/deploy.sh"
    try:
        value = json.loads(row["value_json"])
    except (TypeError, ValueError):
        return "warn", "deploy record is unreadable"
    recorded = value.get("commit")
    if not recorded:
        return "warn", "deploy record has no commit"
    try:
        head = subprocess.check_output(
            ["git", "-c", f"safe.directory={ROOT}", "-C", str(ROOT), "rev-parse", "HEAD"],
            text=True,
        ).strip()
    except Exception:  # noqa: BLE001
        return "warn", f"deployed {recorded[:12]}; repo commit unavailable"
    if recorded != head:
        return "warn", f"deployed {recorded[:12]} vs repo {head[:12]}"
    return "ok", f"deployed commit {head[:12]} matches repo"


def _cycle_freshness(conn) -> tuple[str, str]:
    row = conn.execute(
        "SELECT MAX(finished_at) AS ts FROM run_journal WHERE kind = 'cycle' AND status = 'completed'"
    ).fetchone()
    moment = _parse(row["ts"] if row else None)
    if moment is None:
        return "warn", "no completed cycle recorded"
    age_min = (_now() - moment).total_seconds() / 60
    if age_min > CYCLE_STALE_MINUTES:
        return "warn", f"last completed cycle {age_min:.0f} min ago"
    return "ok", f"last completed cycle {age_min:.0f} min ago"


def _cycle_capacity(conn) -> tuple[str, str]:
    row = conn.execute(
        "SELECT started_at, finished_at FROM run_journal "
        "WHERE kind = 'cycle' AND status = 'completed' ORDER BY started_at DESC LIMIT 1"
    ).fetchone()
    if not row:
        return "warn", "no completed cycle to measure"
    start = _parse(row["started_at"])
    end = _parse(row["finished_at"])
    if not start or not end:
        return "warn", "last cycle has no duration"
    seconds = (end - start).total_seconds()
    if seconds >= 1500:
        return "fail", f"last cycle {seconds:.0f}s, close to the 30 min window"
    if seconds >= 600:
        return "warn", f"last cycle {seconds:.0f}s, watch capacity"
    return "ok", f"last cycle {seconds:.0f}s"


def _job_queue_lag(conn) -> tuple[str, str]:
    row = conn.execute(
        "SELECT COUNT(*) AS n, MIN(run_after) AS oldest FROM jobs WHERE status = 'pending'"
    ).fetchone()
    if not row or not row["n"]:
        return "ok", "no pending jobs"
    oldest = _parse(row["oldest"])
    if not oldest:
        return "ok", f"{row['n']} pending jobs"
    age_min = (_now() - oldest).total_seconds() / 60
    if age_min > 30:
        return "warn", f"{row['n']} pending jobs; oldest waits {age_min:.0f} min"
    return "ok", f"{row['n']} pending jobs; oldest {age_min:.0f} min"


def _storage_capacity(conn) -> tuple[str, str]:
    path = settings.database_path
    size_mb = os.path.getsize(path) / 1e6 if os.path.exists(path) else 0
    usage = shutil.disk_usage(path.parent)
    free_gb = usage.free / 1e9
    if free_gb < 1:
        return "fail", f"DB {size_mb:.0f} MB, only {free_gb:.1f} GB free"
    if free_gb < 5:
        return "warn", f"DB {size_mb:.0f} MB, {free_gb:.1f} GB free"
    return "ok", f"DB {size_mb:.0f} MB, {free_gb:.0f} GB free"


def _provider_usage(conn) -> tuple[str, str]:
    today = datetime.now(timezone.utc).date().isoformat()
    usage = {"search": (0, settings.search_daily_query_budget), "subq": (0, 0)}
    row = conn.execute(
        "SELECT value_json FROM board_facts WHERE key = 'research_budget'"
    ).fetchone()
    if row:
        try:
            value = json.loads(row["value_json"])
        except (TypeError, ValueError):
            value = {}
        if value.get("date") == today:
            usage["search"] = (int(value.get("count") or 0), settings.search_daily_query_budget)
    row = conn.execute(
        "SELECT value_json FROM board_facts WHERE key = 'subq_context_usage'"
    ).fetchone()
    if row:
        try:
            value = json.loads(row["value_json"])
        except (TypeError, ValueError):
            value = {}
        if value.get("date") == today:
            usage["subq"] = (
                int(value.get("tokens") or 0),
                int(value.get("token_budget") or 0),
            )
    search_used, search_budget = usage["search"]
    subq_used, subq_budget = usage["subq"]
    ratios = []
    if search_budget:
        ratios.append(search_used / search_budget)
    if subq_budget:
        ratios.append(subq_used / subq_budget)
    detail = f"search {search_used}/{search_budget}"
    if subq_budget:
        detail += f" · SubQ {subq_used}/{subq_budget} tokens"
    if any(ratio > 1 for ratio in ratios):
        return "fail", detail + " · over budget"
    if any(ratio >= 1 for ratio in ratios):
        return "warn", detail + " · daily cap reached"
    if any(ratio >= 0.8 for ratio in ratios):
        return "warn", detail + " · above 80%"
    return "ok", detail


def _abandoned(conn) -> tuple[str, str]:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM predictions WHERE status = 'abandoned'"
    ).fetchone()
    count = int(row["n"] or 0)
    return ("ok" if count == 0 else "warn"), f"{count} predictions abandoned without a result"


def checks(conn) -> list[dict]:
    out: list[dict] = []

    def add(name: str, result: tuple[str, str]) -> None:
        out.append({"check": name, "status": result[0], "detail": result[1]})

    add("provider_health", _provider_health(conn))
    add("tennis_score_detail", _tennis_score_detail(conn))
    add("tbd_events", _tbd_watch(conn))
    add("ui_check", _ui_check(conn))
    add("retrain_queue", _retrain_queue(conn))
    add("live_calibration", _live_calibration(conn))
    add("board_guard", _board_guard(conn))
    add("schema_version", _schema_version(conn))
    add("deploy_drift", _deploy_drift(conn))
    add("cycle_freshness", _cycle_freshness(conn))
    add("cycle_capacity", _cycle_capacity(conn))
    add("job_queue_lag", _job_queue_lag(conn))
    add("storage_capacity", _storage_capacity(conn))
    add("provider_usage", _provider_usage(conn))
    add("abandoned_results", _abandoned(conn))
    return out


def record_checks(conn, checks_list: list[dict]) -> int:
    """Persist only changed check results so history stays readable."""
    inserted = 0
    with db.tx(conn):
        for check in checks_list:
            last = conn.execute(
                "SELECT status, detail FROM data_quality_checks WHERE check_name = ? "
                "ORDER BY id DESC LIMIT 1",
                (check["check"],),
            ).fetchone()
            if last and last["status"] == check["status"] and last["detail"] == check["detail"]:
                continue
            conn.execute(
                "INSERT INTO data_quality_checks (check_name, status, detail, recorded_at) "
                "VALUES (?,?,?,?)",
                (check["check"], check["status"], check["detail"], db.utcnow()),
            )
            inserted += 1
        cutoff = _iso(_now() - timedelta(days=CHECK_RETENTION_DAYS))
        conn.execute("DELETE FROM data_quality_checks WHERE recorded_at < ?", (cutoff,))
    return inserted


def _tables_with_event_id(conn) -> list[str]:
    names = [
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        if row["name"] != "events"
    ]
    tables = []
    for name in names:
        columns = [col["name"] for col in conn.execute(f'PRAGMA table_info("{name}")')]
        if "event_id" in columns:
            tables.append(name)
    return tables


def cleanup_merged_events(conn, days: int = CLEANUP_DAYS, limit: int = 500) -> dict:
    """Remove duplicate events that are old, hidden, and have no settled prediction."""
    cutoff = _iso(_now() - timedelta(days=days))
    rows = conn.execute(
        "SELECT e.id FROM events e WHERE e.merged_into IS NOT NULL AND e.start_time_utc < ? "
        "AND NOT EXISTS (SELECT 1 FROM predictions p JOIN settlements s ON s.prediction_id = p.id "
        "WHERE p.event_id = e.id) LIMIT ?",
        (cutoff, limit),
    ).fetchall()
    if not rows:
        return {"removed": 0}
    tables = _tables_with_event_id(conn)
    removed = 0
    with db.tx(conn):
        for row in rows:
            event_id = row["id"]
            for table in tables:
                conn.execute(f'DELETE FROM "{table}" WHERE event_id = ?', (event_id,))
            conn.execute("DELETE FROM clocks WHERE subject LIKE ?", (f"{event_id}:%",))
            conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
            removed += 1
    return {"removed": removed, "tables": len(tables)}


def cycle(conn) -> dict:
    from . import analytics

    triage = refresh_unresolved_results(conn)
    abandoned = abandon_stale_unresolved(conn)
    retraining = queue_retraining(conn)
    report = analytics.data_quality(conn)
    persisted = record_checks(conn, report["checks"])
    cleaned = cleanup_merged_events(conn)
    alerts = [
        {"check": check["check"], "status": check["status"], "detail": check["detail"]}
        for check in report["checks"]
        if check["status"] != "ok"
    ]
    summary = {
        "checks": len(report["checks"]),
        "persisted": persisted,
        "alerts": alerts,
        "abandoned": abandoned["abandoned"],
        "retraining_queued": retraining["queued"],
        "merged_cleanup": cleaned["removed"],
        "triage_sources": triage.get("sources", []),
        "checked_at": db.utcnow(),
    }
    game.set_fact(conn, "runpod", summary)
    log.info("runpod_cycle", extra={"status": "ok", "event_id": str(len(alerts))})
    return summary
