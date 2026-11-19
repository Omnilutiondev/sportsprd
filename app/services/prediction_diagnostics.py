from __future__ import annotations

import json
import math

from .. import db
from . import outlier_shield

LEAN_ITEM_WEIGHTS = {
    "b2b": 2.0,
    "road_3in4": 1.5,
    "look_ahead": 1.0,
    "xg": 2.0,
    "pp_pk": 1.5,
    "pace_sog": 1.0,
    "server_returner": 2.0,
    "handedness": 1.5,
    "surface_elo": 1.5,
    "setter": 2.0,
    "transition": 1.5,
    "height_block": 1.0,
    "economy": 2.0,
    "patch_fit": 1.5,
    "early_objectives": 1.0,
    "map_winrate": 1.5,
    "side_selection": 1.0,
    "lineup_stability": 1.5,
}



def _binary_entropy(probability: float) -> float:
    p = min(1.0, max(0.0, float(probability)))
    if p in (0.0, 1.0):
        return 0.0
    return -(p * math.log2(p) + (1 - p) * math.log2(1 - p))


def _coverage(sections: list[dict]) -> tuple[float, float]:
    total = 0.0
    available = 0.0
    for section in sections:
        for item in section.get("items", []):
            weight = float(item.get("weight", 1) or 1)
            total += weight
            if item.get("status") != "unavailable":
                available += weight
    return (available / total if total else 0.0), total


def _confidence(probability: float, features: dict, checklist: dict | None, factors: dict | None, outlier: dict) -> dict:
    margin = abs(float(probability) - 0.5) * 2
    entropy_confidence = 1.0 - _binary_entropy(probability)
    sections = []
    if checklist:
        sections.extend(checklist.get("sections") or [])
    if factors:
        sections.extend(factors.get("sections") or [])
    coverage, _ = _coverage(sections)
    disagreement = outlier.get("disagreement")
    ensemble_agreement = 1.0 - min(1.0, float(disagreement) / 0.25) if disagreement is not None else 1.0
    lower, upper = outlier.get("conformal_lower"), outlier.get("conformal_upper")
    width = (upper - lower) if lower is not None and upper is not None else None
    uncertainty_score = 1.0 - min(1.0, width / 0.5) if width is not None else 0.5
    cold = bool(features.get("home_cold") or features.get("away_cold"))
    sample_support = 0.5 if cold else 1.0
    base = (
        0.25 * margin
        + 0.15 * entropy_confidence
        + 0.25 * coverage
        + 0.20 * ensemble_agreement
        + 0.15 * uncertainty_score
    )
    confidence_score = max(0.0, min(1.0, base * (0.5 + 0.5 * sample_support)))
    return {
        "confidence_score": round(confidence_score, 4),
        "data_quality": round(coverage * sample_support, 4),
        "uncertainty": round(1.0 - uncertainty_score, 4) if width is not None else None,
        "components": {
            "margin": round(margin, 4),
            "entropy_confidence": round(entropy_confidence, 4),
            "data_coverage": round(coverage, 4),
            "ensemble_agreement": round(ensemble_agreement, 4),
            "uncertainty_score": round(uncertainty_score, 4),
            "sample_support": sample_support,
        },
    }


def _lean_sections(checklist: dict | None, factors: dict | None) -> list[dict]:
    sections = []
    for source, data in (("reasoning", checklist), ("factors", factors)):
        if not data:
            continue
        for section in data.get("sections") or []:
            sections.append({"source": source, "title": section.get("title"), "items": section.get("items") or []})
    return sections


def _lean(checklist: dict | None, factors: dict | None) -> dict:
    sections = _lean_sections(checklist, factors)
    total_weight = 0.0
    available_weight = 0.0
    available_items = 0
    weighted_sections = []
    contributions = []
    for section in sections:
        section_total = 0.0
        section_available = 0.0
        section_score = 0.0
        for item in section["items"]:
            weight = float(LEAN_ITEM_WEIGHTS.get(item.get("id"), item.get("weight", 1) or 1))
            section_total += weight
            total_weight += weight
            lean = item.get("lean")
            if item.get("status") == "unavailable" or lean not in ("home", "away"):
                continue
            section_available += weight
            available_weight += weight
            available_items += 1
            direction = 1.0 if lean == "home" else -1.0
            section_score += weight * direction
            contributions.append(
                {
                    "id": item.get("id"),
                    "label": item.get("label"),
                    "section": section["title"],
                    "source": section["source"],
                    "lean": lean,
                    "weight": weight,
                    "contribution": round(weight * direction, 4),
                }
            )
        if section_available:
            section_lean = section_score / section_available
            coverage = section_available / section_total if section_total else 0.0
            weighted_sections.append((section_lean, coverage))
    if not weighted_sections:
        return {
            "lean": None,
            "lean_score": None,
            "lean_confidence": None,
            "lean_coverage": 0.0,
            "lean_available": 0,
            "contributions": [],
        }
    coverage_sum = sum(coverage for _, coverage in weighted_sections)
    lean_score = (
        sum(score * coverage for score, coverage in weighted_sections) / coverage_sum
        if coverage_sum
        else 0.0
    )
    lean_coverage = available_weight / total_weight if total_weight else 0.0
    lean_strength = abs(lean_score)
    shrinkage = available_weight / (available_weight + 4.0) if available_weight else 0.0
    lean_confidence = lean_strength * shrinkage
    direction = "home" if lean_score > 0 else "away" if lean_score < 0 else None
    if abs(lean_score) < 0.15 or available_items < 2:
        direction = None
    return {
        "lean": direction,
        "lean_score": round(lean_score, 4),
        "lean_confidence": round(lean_confidence, 4),
        "lean_strength": round(lean_strength, 4),
        "lean_coverage": round(lean_coverage, 4),
        "lean_available": available_items,
        "contributions": contributions,
    }


def record(
    conn,
    prediction_id: str,
    event_id: str,
    sport: str,
    market: str,
    probability: float,
    model_version: str | None,
    features: dict,
    checklist: dict | None = None,
    factors: dict | None = None,
    selection: str = "home",
) -> dict:
    home_probability = float(probability) if selection == "home" else 1 - float(probability)
    outlier = outlier_shield.evaluate(conn, sport, market, home_probability, features)
    confidence = _confidence(probability, features, checklist, factors, outlier)
    lean = _lean(checklist, factors)
    now = db.utcnow()
    payload = {
        "selection": selection,
        "baseline_family": outlier.get("baseline_family"),
        "baseline_probability": outlier.get("baseline_probability"),
        "champion_probability": round(home_probability, 4),
        "disagreement": outlier.get("disagreement"),
        "conformal_lower": outlier.get("conformal_lower"),
        "conformal_upper": outlier.get("conformal_upper"),
        "flag": outlier.get("flag") or "normal",
        "confidence_score": confidence["confidence_score"],
        "data_quality": confidence["data_quality"],
        "uncertainty": confidence["uncertainty"],
        "lean": lean["lean"],
        "lean_score": lean["lean_score"],
        "lean_confidence": lean["lean_confidence"],
        "lean_coverage": lean["lean_coverage"],
        "lean_contributions": lean["contributions"],
        "components": {
            **confidence["components"],
            "outlier": outlier.get("components") or {},
            "lean": {
                "strength": lean.get("lean_strength"),
                "coverage": lean.get("lean_coverage"),
                "available": lean.get("lean_available"),
            },
        },
    }
    conn.execute(
        "INSERT OR REPLACE INTO prediction_diagnostics "
        "(prediction_id, event_id, sport, market, selection, model_version, baseline_family, baseline_probability, "
        "champion_probability, disagreement, conformal_lower, conformal_upper, flag, lean, confidence_score, "
        "data_quality, uncertainty, lean_score, lean_confidence, lean_coverage, lean_contributions_json, "
        "components_json, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            prediction_id,
            event_id,
            sport,
            market,
            payload["selection"],
            model_version,
            payload["baseline_family"],
            payload["baseline_probability"],
            payload["champion_probability"],
            payload["disagreement"],
            payload["conformal_lower"],
            payload["conformal_upper"],
            payload["flag"],
            payload["lean"],
            payload["confidence_score"],
            payload["data_quality"],
            payload["uncertainty"],
            payload["lean_score"],
            payload["lean_confidence"],
            payload["lean_coverage"],
            json.dumps(payload["lean_contributions"], sort_keys=True),
            json.dumps(payload["components"], sort_keys=True),
            now,
            now,
        ),
    )
    return payload
