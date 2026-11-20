from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import joblib

from .. import db
from ..adapters import subq
from . import factors, live_calibration, prediction_diagnostics, reasoning
from .common import parse_iso as _parse
from ..config import settings
from ..services import game
from ..services.features import build_hockey_features, build_team_features, build_tennis_features

log = logging.getLogger("sportsprd.predictions")

def _build_volleyball(events):
    return build_team_features(events, "volleyball", include_advanced=True)


def _build_esports(events):
    return build_team_features(events, "esports", include_advanced=True)


BUILDERS = {
    "hockey": build_hockey_features,
    "tennis": build_tennis_features,
    "volleyball": _build_volleyball,
    "esports": _build_esports,
}
TOTAL_LINES = {"hockey": 5.5, "tennis": 22.5, "volleyball": 3.5, "esports": 2.5}
TOTAL_UNITS = {"hockey": "goals", "tennis": "games", "volleyball": "sets", "esports": "maps"}
GRAND_SLAMS = ("australian open", "roland garros", "french open", "wimbledon", "us open")

_CACHE: dict[str, tuple[float, dict]] = {}


def _load_artifact(path: str) -> dict:
    p = Path(path)
    mtime = p.stat().st_mtime
    cached = _CACHE.get(path)
    if cached and cached[0] == mtime:
        return cached[1]
    payload = joblib.load(p)
    _CACHE[path] = (mtime, payload)
    return payload


def _confidence(p: float) -> float:
    return round(abs(p - 0.5) * 2, 4)


def _freshness(conn, sport: str, now: datetime) -> int:
    row = conn.execute(
        "SELECT MAX(updated_at) AS ts FROM events WHERE sport = ?", (sport,)
    ).fetchone()
    if not row or not row["ts"]:
        return 0
    return int((now - _parse(row["ts"])).total_seconds())


def _totals_eligible(event: dict, sport: str) -> bool:
    if sport == "esports":
        try:
            detail = json.loads(event.get("score_detail") or "{}")
        except (TypeError, ValueError):
            detail = {}
        return str(detail.get("best_of") or "bo3").lower() != "bo5"
    if sport == "tennis":
        league = (event.get("league") or "").upper()
        venue = (event.get("venue") or "").lower()
        return not (league == "ATP" and any(name in venue for name in GRAND_SLAMS))
    return True


def subq_context(
    conn,
    *,
    event_id,
    sport,
    market,
    selection,
    probability,
    confidence,
    freshness,
    model_row,
    line=None,
    checklist=None,
    factor_summary=None,
) -> dict:
    try:
        metrics = json.loads(model_row["metrics_json"])
    except (TypeError, ValueError):
        metrics = {}
    test = metrics.get("test_calibrated") or {}
    base = ((metrics.get("baselines") or {}).get("base_rate") or {})
    event = conn.execute(
        "SELECT e.league, e.start_time_utc, th.name AS home_name, ta.name AS away_name FROM events e "
        "LEFT JOIN teams th ON th.id = e.home_team_id LEFT JOIN teams ta ON ta.id = e.away_team_id "
        "WHERE e.id = ?",
        (event_id,),
    ).fetchone()
    evidence = conn.execute(
        "SELECT COUNT(*) AS n FROM evidence WHERE event_id = ? AND COALESCE(flags, '') NOT LIKE '%internal%'",
        (event_id,),
    ).fetchone()["n"]
    check_selection = selection
    if market == "totals":
        row = conn.execute(
            "SELECT selection FROM predictions WHERE event_id = ? AND market = 'moneyline' "
            "ORDER BY created_at DESC LIMIT 1",
            (event_id,),
        ).fetchone()
        if row:
            check_selection = row["selection"]
    selection_team = None
    if event:
        selection_team = event["home_name"] if selection == "home" else event["away_name"]
    if market == "moneyline":
        claim = f"{selection_team or selection} wins with probability {probability * 100:.1f}%"
    else:
        unit = TOTAL_UNITS.get(sport, "points")
        claim = f"the total {unit} will be {selection}"
        if line is not None:
            claim += f" {line}"
        claim += f" with probability {probability * 100:.1f}%"
    return {
        "sport": sport,
        "league": event["league"] if event else None,
        "market": market,
        "selection": selection,
        "selection_team": selection_team,
        "probability": probability,
        "probability_meaning": "the probability that the stated selection wins",
        "claim": claim,
        "confidence": confidence,
        "data_freshness_seconds": freshness,
        "event_start_utc": event["start_time_utc"] if event else None,
        "evidence_items": evidence,
        "model_version": model_row["version"],
        "model_trained_through": model_row["train_end"],
        "model_test_log_loss": test.get("log_loss"),
        "model_test_accuracy": test.get("accuracy"),
        "model_test_n": test.get("n"),
        "base_rate_log_loss": base.get("log_loss"),
        "review_checklist": checklist if checklist is not None else reasoning.summary(conn, event_id, check_selection),
        "review_factors": factor_summary if factor_summary is not None else factors.summary(conn, event_id, check_selection),
    }


def generate(conn, horizon_days: int = 10) -> dict:
    now = datetime.now(timezone.utc)
    cutoff = (now + timedelta(days=horizon_days)).isoformat().replace("+00:00", "Z")
    now_s = db.utcnow()

    model_rows = conn.execute(
        "SELECT * FROM model_versions WHERE status = 'active' ORDER BY sport, market"
    ).fetchall()
    if not model_rows:
        return {"created": 0, "reason": "no active models"}

    by_sport: dict[str, list[dict]] = {}
    for row in model_rows:
        by_sport.setdefault(row["sport"], []).append(dict(row))

    created = 0
    per_sport: dict[str, int] = {}
    if subq.configured():
        subq.reclassify(conn)
        if settings.subq_mode == "enforce":
            subq.withhold_abstains(conn)
    review_budget = settings.subq_max_per_cycle if subq.configured() and settings.subq_mode != "off" else 0
    for sport, models in by_sport.items():
        builder = BUILDERS.get(sport)
        if not builder:
            continue
        events = [
            dict(r)
            for r in conn.execute(
                "SELECT e.*, th.hand AS home_hand, ta.hand AS away_hand FROM events e "
                "LEFT JOIN teams th ON th.id = e.home_team_id "
                "LEFT JOIN teams ta ON ta.id = e.away_team_id "
                "WHERE e.sport = ? AND e.merged_into IS NULL "
                "AND (th.name IS NULL OR th.name NOT LIKE 'TBD%') "
                "AND (ta.name IS NULL OR ta.name NOT LIKE 'TBD%') "
                "ORDER BY e.start_time_utc",
                (sport,),
            ).fetchall()
        ]
        model_titles = {model.get("title") for model in models if model.get("title")}
        if model_titles:
            events = [e for e in events if (e.get("title") or "") in model_titles]
        event_by_id = {e["id"]: e for e in events}
        records = builder(events)
        upcoming = [
            r for r in records if not r["is_final"] and now_s <= r["start_time_utc"] <= cutoff
        ]
        freshness = _freshness(conn, sport, now)
        sport_created = 0
        review_candidates: list[dict] = []

        with db.tx(conn):
            for record in upcoming:
                event = event_by_id[record["event_id"]]
                event_title = event.get("title") or ""
                applicable = [
                    model
                    for model in models
                    if not model.get("title") or model.get("title") == event_title
                ]
                for model_row in applicable:
                    market = model_row["market"]
                    if market == "totals" and not _totals_eligible(event, sport):
                        continue
                    payload = _load_artifact(model_row["artifact_path"])
                    features = payload["features"]
                    x = [[record["features"][f] for f in features]]
                    raw = float(payload["model"].predict_proba(x)[0, 1])
                    prob = float(min(0.98, max(0.02, payload["calibrator"].predict([raw])[0])))
                    live_calibrator = live_calibration.load(
                        conn, sport, market, model_row["version"]
                    )
                    if live_calibrator is not None:
                        prob = float(
                            min(0.98, max(0.02, live_calibrator.predict([prob])[0]))
                        )

                    if market == "totals":
                        selection = "over" if prob >= 0.5 else "under"
                        probability = prob if selection == "over" else 1 - prob
                        raw_probability = raw if selection == "over" else 1 - raw
                    else:
                        selection = "home" if prob >= 0.5 else "away"
                        probability = prob if selection == "home" else 1 - prob
                        raw_probability = raw if selection == "home" else 1 - raw
                    line = TOTAL_LINES.get(sport) if market == "totals" else None

                    confidence = _confidence(probability)
                    status = "published"
                    reason = None
                    cold = record["features"].get("home_cold") or record["features"].get("away_cold")
                    if cold:
                        status = "abstain"
                        reason = "cold_start"
                    elif confidence < 0.04:
                        status = "abstain"
                        reason = "low_edge"

                    reasoning_lean = factor_lean = lean = None
                    checklist_summary = None
                    factor_summary = None
                    checklist_data = None
                    factor_data = None
                    if status == "published" and market == "moneyline":
                        checklist_data = reasoning.build(conn, record["event_id"], selection)
                        factor_data = factors.build(conn, record["event_id"], selection)
                        checklist_summary = reasoning.summarize(checklist_data)
                        factor_summary = factors.summarize(factor_data)
                        reasoning_lean = checklist_summary.get("lean")
                        factor_lean = factor_summary.get("lean")
                        combined = (checklist_summary.get("score") or 0) + (factor_summary.get("score") or 0)
                        lean = "home" if combined > 0 else "away" if combined < 0 else None

                    pred_id = hashlib.sha256(f"{record['event_id']}:{market}".encode()).hexdigest()[:24]
                    snapshot_id = hashlib.sha256(
                        f"{record['event_id']}:{json.dumps(record['features'], sort_keys=True)}".encode()
                    ).hexdigest()[:24]

                    conn.execute(
                        "DELETE FROM predictions WHERE event_id = ? AND market = ? AND status = 'published'",
                        (record["event_id"], market),
                    )
                    conn.execute(
                        "INSERT OR REPLACE INTO feature_snapshots (id, event_id, sport, model_version, features_json, created_at) VALUES (?,?,?,?,?,?)",
                        (snapshot_id, record["event_id"], sport, model_row["version"], json.dumps(record["features"]), now_s),
                    )
                    conn.execute(
                        "INSERT OR REPLACE INTO predictions (id, event_id, sport, market, selection, line, probability, raw_probability, confidence, model_version, feature_snapshot_id, data_freshness_seconds, status, abstain_reason, evidence_json, created_at, published_at, reasoning_lean, factor_lean, lean) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            pred_id,
                            record["event_id"],
                            sport,
                            market,
                            selection,
                            line,
                            round(probability, 4),
                            round(raw_probability, 4),
                            confidence,
                            model_row["version"],
                            snapshot_id,
                            freshness,
                            status,
                            reason,
                            None,
                            now_s,
                            now_s if status == "published" else None,
                            reasoning_lean,
                            factor_lean,
                            lean,
                        ),
                    )
                    if settings.agnos_mode != "off" and market == "moneyline":
                        prediction_diagnostics.record(
                            conn,
                            pred_id,
                            record["event_id"],
                            sport,
                            market,
                            probability,
                            model_row["version"],
                            record["features"],
                            checklist_data,
                            factor_data,
                            selection=selection,
                        )
                    if status == "published":
                        game.open_clock(
                            conn,
                            "settle",
                            f"{record['event_id']}:{market}",
                            _parse(record["start_time_utc"]) + timedelta(hours=6),
                        )
                        if confidence < 0.10:
                            game.enqueue_vetting(conn, pred_id, "low_confidence")
                        review_candidates.append(
                            {
                                "prediction_id": pred_id,
                                "event_id": record["event_id"],
                                "market": market,
                                "context": subq_context(
                                    conn,
                                    event_id=record["event_id"],
                                    sport=sport,
                                    market=market,
                                    selection=selection,
                                    probability=round(probability, 4),
                                    confidence=confidence,
                                    freshness=freshness,
                                    model_row=model_row,
                                    line=line,
                                    checklist=checklist_summary,
                                    factor_summary=factor_summary,
                                ),
                            }
                        )
                    created += 1
                    sport_created += 1

        if review_budget and review_candidates:
            for candidate in review_candidates:
                if review_budget <= 0:
                    break
                existing = subq.cached(
                    conn, candidate["prediction_id"], candidate["context"].get("model_version")
                )
                if existing:
                    if existing["decision"] in ("review", "abstain"):
                        game.enqueue_vetting(conn, candidate["prediction_id"], f"subq_{existing['decision']}")
                    continue
                review_budget -= 1
                verdict = subq.review(conn, candidate["prediction_id"], candidate["context"])
                if not verdict:
                    break
                if settings.subq_mode == "enforce" and verdict["decision"] == "abstain":
                    with db.tx(conn):
                        conn.execute(
                            "UPDATE predictions SET status = 'abstain', abstain_reason = 'subq_abstain', published_at = NULL WHERE id = ?",
                            (candidate["prediction_id"],),
                        )
                    game.resolve_clock(conn, "settle", f"{candidate['event_id']}:{candidate['market']}")
                elif verdict["decision"] in ("review", "abstain"):
                    game.enqueue_vetting(conn, candidate["prediction_id"], f"subq_{verdict['decision']}")

        per_sport[sport] = sport_created

    if subq.configured() and settings.subq_mode == "enforce":
        subq.withhold_abstains(conn)

    log.info("predictions_generated", extra={"status": "ok", "event_id": str(created)})
    return {"created": created, "by_sport": per_sport}
