from __future__ import annotations

import fcntl
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.adapters import aihl, dailyfaceoff, dota, espn_volleyball, evidence, hockey_europe, livetennis, moneypuck, ncaa_volleyball, nhl, odds, opendota, pandascore, search, subq_context, tennis_surface, therundown, volleyball_australia  # noqa: E402
from app.services import context_signals, event_merge, game, journal, live_calibration, market_consensus, model_monitor, predictions, queue, reconciliation, runpod, settlement  # noqa: E402


def _due(conn, key: str, hours: float) -> bool:
    row = conn.execute("SELECT updated_at FROM board_facts WHERE key = ?", (key,)).fetchone()
    if not row or not row["updated_at"]:
        return True
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(row["updated_at"].replace("Z", "+00:00"))).total_seconds()
    return age >= hours * 3600


def _odds_job(conn, payload):
    if not _due(conn, "odds_hockey_fetch", 12):
        return {"skipped": True}
    try:
        result = odds.ingest(conn, "hockey")
    except Exception as exc:  # noqa: BLE001
        game.set_fact(conn, "odds_hockey_fetch", {"error": str(exc)[:200]})
        return {"error": str(exc)[:200]}
    game.set_fact(conn, "odds_hockey_fetch", result)
    return result


def _search_job(conn, payload):
    if not _due(conn, "search_fetch", 12):
        return {"skipped": True}
    try:
        result = search.refresh(conn, max_events=15)
    except Exception as exc:  # noqa: BLE001
        game.set_fact(conn, "search_fetch", {"error": str(exc)[:200]})
        return {"error": str(exc)[:200]}
    game.set_fact(conn, "search_fetch", result)
    return result


def _tennis_fixtures_job(conn, payload):
    if not _due(conn, "tennis_fixtures_fetch", 24):
        return {"skipped": True}
    try:
        result = odds.tennis_fixtures(conn)
    except Exception as exc:  # noqa: BLE001
        game.set_fact(conn, "tennis_fixtures_fetch", {"error": str(exc)[:200]})
        return {"error": str(exc)[:200]}
    game.set_fact(conn, "tennis_fixtures_fetch", result)
    return result


def _tennis_odds_job(conn, payload):
    if not _due(conn, "tennis_odds_fetch", 12):
        return {"skipped": True}
    try:
        result = odds.ingest_tennis(conn, max_tournaments=4)
    except Exception as exc:  # noqa: BLE001
        game.set_fact(conn, "tennis_odds_fetch", {"error": str(exc)[:200]})
        return {"error": str(exc)[:200]}
    game.set_fact(conn, "tennis_odds_fetch", result)
    return result


def _rundown_job(conn, payload):
    if not therundown.configured():
        return {"skipped": "no api key"}
    if not _due(conn, "therundown_fetch", 6):
        return {"skipped": True}
    try:
        result = therundown.refresh(conn)
    except Exception as exc:  # noqa: BLE001
        game.set_fact(conn, "therundown_fetch", {"error": str(exc)[:200]})
        return {"error": str(exc)[:200]}
    game.set_fact(conn, "therundown_fetch", result)
    return result


def _nhl_stats_job(conn, payload):
    if not _due(conn, "nhl_team_stats", 12):
        return {"skipped": True}
    try:
        result = nhl.refresh_team_stats(conn)
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)[:200]}
    return result


def _nhl_game_stats_job(conn, payload):
    if not _due(conn, "nhl_game_stats", 6):
        return {"skipped": True}
    try:
        result = nhl.refresh_game_stats(conn, days_back=10, limit=300)
    except Exception as exc:  # noqa: BLE001
        game.set_fact(conn, "nhl_game_stats", {"error": str(exc)[:200]})
        return {"error": str(exc)[:200]}
    game.set_fact(conn, "nhl_game_stats", result)
    return result


def _ncaa_volleyball_job(conn, payload):
    if not _due(conn, "ncaa_volleyball_stats", 24):
        return {"skipped": True}
    try:
        result = ncaa_volleyball.refresh(conn)
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)[:200]}
    return result


def _opendota_job(conn, payload):
    if not _due(conn, "opendota_profiles", 24):
        return {"skipped": True}
    try:
        result = opendota.refresh(conn)
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)[:200]}
    return result


def _context_signals_job(conn, payload):
    game.set_fact(conn, "subq_context_budget", subq_context.budget(conn))
    if not _due(conn, "context_signals", 2):
        return {"skipped": True}
    try:
        result = context_signals.refresh(conn)
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)[:200]}
    game.set_fact(conn, "context_signals", result)
    return result


def _closing_snapshot_job(conn, payload):
    if not _due(conn, "closing_snapshots", 5 / 60):
        return {"skipped": True}
    results = {}
    for sport in ("hockey", "tennis"):
        try:
            results[sport] = market_consensus.capture(conn, sport)
        except Exception as exc:  # noqa: BLE001
            results[sport] = {"error": str(exc)[:200]}
    game.set_fact(conn, "closing_snapshots", results)
    return results


def _classify_job(conn, payload):
    with db.tx(conn):
        db._backfill_competitions(conn)
    return {"classified": True}


def _reconcile_job(conn, payload):
    if not _due(conn, "reconcile_results", 1):
        return {"skipped": True}
    try:
        result = reconciliation.expire_unresolved(conn)
        result["clocks"] = reconciliation.close_orphan_clocks(conn)
    except Exception as exc:  # noqa: BLE001
        game.set_fact(conn, "reconcile_results", {"error": str(exc)[:200]})
        return {"error": str(exc)[:200]}
    game.set_fact(conn, "reconcile_results", result)
    return result


def _merge_job(conn, payload):
    if not _due(conn, "merge_events", 1):
        return {"skipped": True}
    try:
        result = event_merge.merge_repeated_events(conn)
    except Exception as exc:  # noqa: BLE001
        game.set_fact(conn, "merge_events", {"error": str(exc)[:200]})
        return {"error": str(exc)[:200]}
    game.set_fact(conn, "merge_events", result)
    return result


def _monitor_job(conn, payload):
    if not _due(conn, "model_monitor", 1):
        return {"skipped": True}
    try:
        result = model_monitor.evaluate(conn)
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)[:200]}
    game.set_fact(
        conn,
        "model_monitor",
        {
            "windows": len(result["windows"]),
            "triggers": len(result["triggers"]),
            "triggered": result["triggers"],
        },
    )
    return {"windows": len(result["windows"]), "triggers": len(result["triggers"])}


def _live_calibration_job(conn, payload):
    if not _due(conn, "live_calibration", 24):
        return {"skipped": True}
    try:
        result = live_calibration.refresh(conn)
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)[:200]}
    game.set_fact(conn, "live_calibration", result)
    return {"stored": len(result.get("stored", [])), "skipped": len(result.get("skipped", []))}


def _dailyfaceoff_job(conn, payload):
    if not _due(conn, "dailyfaceoff_goalies", 6):
        return {"skipped": True}
    try:
        result = dailyfaceoff.refresh(conn)
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)[:200]}
    return result


def _tennis_surface_job(conn, payload):
    if not _due(conn, "tennis_surface_speed", 24):
        return {"skipped": True}
    try:
        result = tennis_surface.refresh(conn)
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)[:200]}
    return result


def _livetennis_job(conn, payload):
    if not _due(conn, "livetennis_refresh", 24):
        return {"skipped": True}
    try:
        result = livetennis.refresh(conn)
    except Exception as exc:  # noqa: BLE001
        game.set_fact(conn, "livetennis_refresh", {"error": str(exc)[:200]})
        return {"error": str(exc)[:200]}
    game.set_fact(conn, "livetennis_refresh", result)
    return result


def _europe_hockey_job(conn, payload):
    if not _due(conn, "europe_hockey", 24):
        return {"skipped": True}
    try:
        result = hockey_europe.refresh(conn)
    except Exception as exc:  # noqa: BLE001
        game.set_fact(conn, "europe_hockey", {"error": str(exc)[:200]})
        return {"error": str(exc)[:200]}
    game.set_fact(conn, "europe_hockey", result)
    return result


def _aihl_job(conn, payload):
    if not _due(conn, "aihl_fetch", 24):
        return {"skipped": True}
    try:
        result = aihl.refresh(conn)
    except Exception as exc:  # noqa: BLE001
        game.set_fact(conn, "aihl_fetch", {"error": str(exc)[:200]})
        return {"error": str(exc)[:200]}
    game.set_fact(conn, "aihl_fetch", result)
    return result


def _moneypuck_job(conn, payload):
    if not _due(conn, "moneypuck_stats", 24):
        return {"skipped": True}
    try:
        result = moneypuck.refresh(conn)
        if _due(conn, "moneypuck_history", 168):
            result["history"] = moneypuck.refresh_history(conn)
    except Exception as exc:  # noqa: BLE001
        game.set_fact(conn, "moneypuck_stats", {"error": str(exc)[:200]})
        return {"error": str(exc)[:200]}
    return result


def _volleyball_job(conn, payload):
    if not _due(conn, "volleyball_fetch", 6):
        return {"skipped": True}
    try:
        result = espn_volleyball.refresh(conn)
    except Exception as exc:  # noqa: BLE001
        game.set_fact(conn, "volleyball_fetch", {"error": str(exc)[:200]})
        return {"error": str(exc)[:200]}
    game.set_fact(conn, "volleyball_fetch", result)
    return result


def _volleyball_australia_job(conn, payload):
    if not _due(conn, "volleyball_australia_fetch", 6):
        return {"skipped": True}
    try:
        result = volleyball_australia.refresh(conn)
    except Exception as exc:  # noqa: BLE001
        game.set_fact(conn, "volleyball_australia_fetch", {"error": str(exc)[:200]})
        return {"error": str(exc)[:200]}
    game.set_fact(conn, "volleyball_australia_fetch", result)
    return result


def _esports_job(conn, payload):
    if not _due(conn, "esports_fetch", 6):
        return {"skipped": True}
    result = {}
    try:
        result["fixtures"] = dota.upcoming(conn)
    except Exception as exc:  # noqa: BLE001
        result["fixtures"] = {"error": str(exc)[:200]}
    try:
        result["results"] = dota.history(conn, pages=5)
    except Exception as exc:  # noqa: BLE001
        result["results"] = {"error": str(exc)[:200]}
    try:
        result["pandascore"] = pandascore.refresh(conn)
        result["pandascore_stale"] = pandascore.refresh_stale(conn)
    except Exception as exc:  # noqa: BLE001
        result["pandascore"] = {"error": str(exc)[:200]}
    game.set_fact(conn, "esports_fetch", result)
    return result


def _facts(conn) -> dict:
    now = db.utcnow()
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM predictions WHERE status = 'published'"
    ).fetchone()
    unresolved = conn.execute(
        "SELECT COUNT(*) AS n FROM predictions WHERE status = 'unresolved'"
    ).fetchone()["n"]
    upcoming = conn.execute(
        "SELECT COUNT(*) AS n FROM events WHERE is_final = 0 AND start_time_utc >= ?", (now,)
    ).fetchone()["n"]
    model = conn.execute(
        "SELECT version FROM model_versions WHERE sport = 'hockey' AND market = 'moneyline' AND status = 'active'"
    ).fetchone()
    ingested = conn.execute("SELECT MAX(updated_at) AS ts FROM events").fetchone()["ts"]
    freshness = None
    if ingested:
        freshness = int(
            (datetime.now(timezone.utc) - datetime.fromisoformat(ingested.replace("Z", "+00:00"))).total_seconds()
        )
    linked = conn.execute("SELECT COUNT(*) AS n FROM evidence").fetchone()["n"]
    facts = {
        "open_predictions": row["n"],
        "unresolved_predictions": unresolved,
        "upcoming_events": upcoming,
        "active_model": model["version"] if model else None,
        "data_freshness_seconds": freshness,
        "evidence_linked": linked,
        "last_cycle_at": now,
    }
    for key, value in facts.items():
        game.set_fact(conn, key, value)
    return facts


LOCK_PATH = "/var/lib/sports-prediction/sportsprd-maintenance.lock"


def _lock():
    handle = open(LOCK_PATH, "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    return handle


def main() -> int:
    lock = _lock()
    if lock is None:
        print(json.dumps({"skipped": "maintenance lock held by another job"}))
        return 0
    db.init_db()
    conn = db.connect()
    drained: dict = {"failed": 0}
    try:
        with journal.run(conn, "cycle", {"worker": "systemd"}) as run:
            game.resolve_clock(conn, "ingest", "hockey")

            with run.step("enqueue"):
                for kind in (
                "ingest",
                "tennis_fixtures",
                "rundown",
                "nhl_stats",
                "nhl_game_stats",
                "moneypuck",
                "europe_hockey",
                "aihl",
                "ncaa_volleyball",
                "opendota",
                "tennis_surface",
                "livetennis",
                "dailyfaceoff",
                "monitor",
                "live_calibration",
                "closing_snapshot",
                "context_signals",
                "volleyball",
                "volleyball_australia",
                "esports",
                "odds",
                "tennis_odds",
                "search",
                "classify",
                "settle",
                "reconcile",
                "merge_events",
                "predict",
                "evidence",
            ):
                    queue.enqueue(conn, kind, {}, job_id=f"{run.run_id}:{kind}")

            def handler(kind, fn):
                def run_job(c, payload):
                    with run.step(kind):
                        return fn(c, payload)

                return run_job

            handlers = {
                "ingest": handler("ingest", lambda c, p: nhl.fetch_upcoming(c)),
                "tennis_fixtures": handler("tennis_fixtures", _tennis_fixtures_job),
                "rundown": handler("rundown", _rundown_job),
                "nhl_stats": handler("nhl_stats", _nhl_stats_job),
                "nhl_game_stats": handler("nhl_game_stats", _nhl_game_stats_job),
                "moneypuck": handler("moneypuck", _moneypuck_job),
                "europe_hockey": handler("europe_hockey", _europe_hockey_job),
                "aihl": handler("aihl", _aihl_job),
                "ncaa_volleyball": handler("ncaa_volleyball", _ncaa_volleyball_job),
                "opendota": handler("opendota", _opendota_job),
                "tennis_surface": handler("tennis_surface", _tennis_surface_job),
                "livetennis": handler("livetennis", _livetennis_job),
                "dailyfaceoff": handler("dailyfaceoff", _dailyfaceoff_job),
                "monitor": handler("monitor", _monitor_job),
                "live_calibration": handler("live_calibration", _live_calibration_job),
                "closing_snapshot": handler("closing_snapshot", _closing_snapshot_job),
                "context_signals": handler("context_signals", _context_signals_job),
                "volleyball": handler("volleyball", _volleyball_job),
                "volleyball_australia": handler("volleyball_australia", _volleyball_australia_job),
                "esports": handler("esports", _esports_job),
                "odds": handler("odds", _odds_job),
                "tennis_odds": handler("tennis_odds", _tennis_odds_job),
                "search": handler("search", _search_job),
                "classify": handler("classify", _classify_job),
                "settle": handler("settle", lambda c, p: settlement.settle(c)),
                "reconcile": handler("reconcile", _reconcile_job),
                "merge_events": handler("merge_events", _merge_job),
                "predict": handler("predict", lambda c, p: predictions.generate(c)),
                "evidence": handler("evidence", lambda c, p: evidence.refresh(c)),
            }
            drained = queue.drain(conn, handlers, worker="cycle")

            with run.step("runpod"):
                ops = runpod.cycle(conn)

            with run.step("clocks"):
                breached = game.breach_clocks(conn)
                game.open_clock(
                    conn, "ingest", "hockey", datetime.now(timezone.utc) + timedelta(minutes=90)
                )

            with run.step("facts"):
                facts = _facts(conn)

            with run.step("retention"):
                old_30 = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat().replace("+00:00", "Z")
                old_90 = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat().replace("+00:00", "Z")
                old_180 = (datetime.now(timezone.utc) - timedelta(days=180)).isoformat().replace("+00:00", "Z")
                old_365 = (datetime.now(timezone.utc) - timedelta(days=365)).isoformat().replace("+00:00", "Z")
                conn.execute("DELETE FROM jobs WHERE status IN ('done','dead') AND updated_at < ?", (old_30,))
                conn.execute("DELETE FROM run_journal WHERE status = 'completed' AND started_at < ?", (old_90,))
                conn.execute("DELETE FROM run_steps WHERE run_id NOT IN (SELECT id FROM run_journal)")
                conn.execute("DELETE FROM run_checkpoints WHERE run_id NOT IN (SELECT id FROM run_journal)")
                conn.execute("DELETE FROM evidence WHERE retrieved_at < ?", (old_180,))
                conn.execute("DELETE FROM provider_attempts WHERE attempted_at < ?", (old_180,))
                conn.execute("DELETE FROM odds_raw WHERE captured_at < ?", (old_180,))
                conn.execute("DELETE FROM odds_normalized WHERE captured_at < ?", (old_180,))
                conn.execute("DELETE FROM odds_validated WHERE captured_at < ?", (old_180,))
                conn.execute("DELETE FROM odds_quarantine WHERE captured_at < ?", (old_180,))
                conn.execute(
                    "DELETE FROM feature_snapshots WHERE created_at < ? "
                    "AND id NOT IN (SELECT feature_snapshot_id FROM predictions WHERE feature_snapshot_id IS NOT NULL)",
                    (old_365,),
                )

            if drained["failed"]:
                run.mark_failed(f"{drained['failed']} job(s) failed")

            print(
                json.dumps(
                    {
                        "run": run.run_id,
                        "queue": drained,
                        "breached_clocks": breached,
                        "runpod": ops,
                        "facts": facts,
                    }
                )
            )
    finally:
        conn.close()
        lock.close()
    return 1 if drained.get("failed") else 0


if __name__ == "__main__":
    raise SystemExit(main())
