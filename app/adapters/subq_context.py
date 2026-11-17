from __future__ import annotations

import json
import logging
import math
import time
from datetime import datetime, timezone

import requests

from .. import db
from ..config import settings
from ..services import game

log = logging.getLogger("sportsprd.subq_context")

IMPACT_LEVELS = [
    "strongly negative",
    "negative",
    "neutral",
    "positive",
    "strongly positive",
]
QUESTIONS = {
    "availability_impact": {
        "type": "score",
        "instructions": "How much does this text change the team's available-player strength?",
        "criteria": IMPACT_LEVELS,
    },
    "morale_impact": {
        "type": "score",
        "instructions": "How much does this text change team morale or internal stability?",
        "criteria": IMPACT_LEVELS,
    },
    "coaching_stability": {
        "type": "score",
        "instructions": "How much does this text change coaching or tactical stability?",
        "criteria": IMPACT_LEVELS,
    },
    "travel_disruption": {
        "type": "score",
        "instructions": "How much does this text indicate travel or schedule disruption?",
        "criteria": [
            "strongly helpful",
            "helpful",
            "neutral",
            "minor disruption",
            "severe disruption",
        ],
    },
    "evidence_confidence": {
        "type": "score",
        "instructions": "How well does the supplied text support these judgments?",
        "criteria": ["no evidence", "weak", "mixed", "good", "strong"],
    },
}
SCORE_SCALES = {
    "availability_impact": (-1.0, 0.5),
    "morale_impact": (-1.0, 0.5),
    "coaching_stability": (-1.0, 0.5),
    "travel_disruption": (1.0, -0.5),
    "evidence_confidence": (0.0, 0.25),
}
SIGNAL_RANGES = {
    "availability_impact": (-1.0, 1.0),
    "morale_impact": (-1.0, 1.0),
    "coaching_stability": (-1.0, 1.0),
    "travel_disruption": (-1.0, 1.0),
    "evidence_confidence": (0.0, 1.0),
}


def configured() -> bool:
    return bool(settings.subq_api_key and settings.subq_api_base and settings.subq_model)


def _post(url: str, headers: dict, payload: dict, timeout: int = 20):
    return requests.post(url, headers=headers, json=payload, timeout=timeout)


def _open_scope(conn) -> tuple[int, int]:
    row = conn.execute(
        "SELECT COUNT(*) AS events, COUNT(DISTINCT sport) AS sports FROM events "
        "WHERE is_final = 0 AND start_time_utc >= ?",
        (db.utcnow(),),
    ).fetchone()
    return int(row["sports"] or 0), int(row["events"] or 0)


def budget(conn) -> dict:
    """Daily SubQ limits scaled from open events, active sports and retrain cadence."""
    sports, events = _open_scope(conn)
    retrains_per_day = max(1, math.ceil(24 / max(1, settings.retrain_cooldown_hours)))
    projected = (
        sports * settings.subq_context_tokens_per_sport
        + events * settings.subq_context_tokens_per_event
        + sports * retrains_per_day * settings.subq_context_tokens_per_retrain
    )
    tokens = min(
        settings.subq_context_daily_token_ceiling,
        max(settings.subq_context_daily_token_budget, projected),
    )
    event_cap = min(
        settings.subq_context_max_events_ceiling,
        max(settings.subq_context_max_events_per_day, events * 2),
    )
    return {
        "tokens": tokens,
        "events": event_cap,
        "open_events": events,
        "sports": sports,
        "retrains_per_day": retrains_per_day,
        "projected_tokens": projected,
    }


def _usage(conn) -> dict:
    row = conn.execute("SELECT value_json FROM board_facts WHERE key = 'subq_context_usage'").fetchone()
    if not row:
        return {"date": "", "tokens": 0, "events": 0}
    try:
        return json.loads(row["value_json"]) or {"date": "", "tokens": 0, "events": 0}
    except (TypeError, ValueError):
        return {"date": "", "tokens": 0, "events": 0}


def _spend(conn, tokens: int) -> bool:
    today = datetime.now(timezone.utc).date().isoformat()
    usage = _usage(conn)
    if usage.get("date") != today:
        usage = {"date": today, "tokens": 0, "events": 0}
    limits = budget(conn)
    if usage["tokens"] + tokens > limits["tokens"]:
        return False
    if usage["events"] + 1 > limits["events"]:
        return False
    usage["tokens"] += tokens
    usage["events"] += 1
    usage["token_budget"] = limits["tokens"]
    usage["event_budget"] = limits["events"]
    game.set_fact(conn, "subq_context_usage", usage)
    return True


def _parse_answer(answer):
    if isinstance(answer, dict):
        for key in ("score", "value", "answer", "noul"):
            if answer.get(key) is not None:
                return answer[key]
        return None
    return answer


def extract(conn, text: str, source: str) -> dict | None:
    if settings.context_signals_mode == "off" or not configured():
        return None
    text = (text or "").strip()
    if not text:
        return None
    tokens = max(1, len(text) // 4)
    max_tokens = settings.subq_context_max_tokens_per_request
    if tokens > max_tokens:
        text = text[: max_tokens * 4]
        tokens = max_tokens
    if not _spend(conn, tokens):
        log.warning("subq_context_budget_exhausted")
        return None
    started = time.perf_counter()
    try:
        response = _post(
            f"{settings.subq_api_base.rstrip('/')}/systemone",
            {
                "Authorization": f"Bearer {settings.subq_api_key}",
                "Content-Type": "application/json",
            },
            {
                "model": settings.subq_model,
                "state": {"source": source, "text": text},
                "questions": QUESTIONS,
            },
        )
        if response.status_code in (401, 402, 403, 429):
            raise RuntimeError(f"subq context unavailable: {response.status_code}")
        response.raise_for_status()
        data = response.json()
        answers = data.get("answers") or data
        signals = {}
        for name, (low, high) in SIGNAL_RANGES.items():
            value = _parse_answer(answers.get(name))
            if value is None:
                continue
            offset, step = SCORE_SCALES[name]
            mapped = offset + step * float(value)
            signals[name] = round(max(low, min(high, mapped)), 4)
    except Exception as exc:  # noqa: BLE001
        log.warning("subq_context_failed", extra={"status": "error", "detail": str(exc)[:160]})
        return None
    log.info(
        "subq_context_extracted",
        extra={"status": "ok", "latency_ms": int((time.perf_counter() - started) * 1000)},
    )
    return signals or None
