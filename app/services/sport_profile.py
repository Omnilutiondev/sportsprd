from __future__ import annotations

from copy import deepcopy

from ..config import settings

PROFILE_VERSION = "2026.11.16"

PROFILES: dict[str, dict] = {
    "hockey": {
        "version": PROFILE_VERSION,
        "game_form": "invasion",
        "scoring_dependency": "time",
        "state_dynamics": {"reset": 0.35, "snowball": 0.45, "attrition": 0.85},
        "baseline_family": "skellam",
        "market_available": True,
        "context_sources": ["dailyfaceoff", "nhl", "espn"],
        "calibration": {"mode": "legacy", "method": "isotonic"},
        "model_structure": {"features": "base", "time_decay": False, "half_life_days": 365},
        "retraining": {
            "min_settled": 50,
            "min_new_settled": 30,
            "cooldown_hours": settings.retrain_cooldown_hours,
            "hard_slope": [0.8, 1.2],
            "soft_log_loss_delta": 0.01,
        },
        "training": {
            "moneyline": {"script": "train_hockey.py", "args": []},
            "totals": {"script": "train_hockey.py", "args": []},
        },
        "settlement": "final_score",
        "calibration_slices": ["league", "season_phase"],
    },
    "tennis": {
        "version": PROFILE_VERSION,
        "game_form": "net_wall",
        "scoring_dependency": "score",
        "state_dynamics": {"reset": 0.85, "snowball": 0.15, "attrition": 0.35},
        "baseline_family": "elo",
        "market_available": True,
        "context_sources": ["tennisabstract", "ultimatetennisstatistics", "flashscore", "espn"],
        "calibration": {"mode": "oof", "method": "isotonic"},
        "model_structure": {"features": "base", "time_decay": False, "half_life_days": 365},
        "retraining": {
            "min_settled": 50,
            "min_new_settled": 40,
            "cooldown_hours": settings.retrain_cooldown_hours,
            "hard_slope": [0.8, 1.2],
            "soft_log_loss_delta": 0.01,
        },
        "training": {
            "moneyline": {"script": "train_tennis.py", "args": []},
            "totals": {"script": "train_totals.py", "args": ["--sport", "tennis"]},
        },
        "settlement": "final_score",
        "calibration_slices": ["tour", "surface", "round"],
    },
    "volleyball": {
        "version": PROFILE_VERSION,
        "game_form": "net_wall",
        "scoring_dependency": "score",
        "state_dynamics": {"reset": 0.80, "snowball": 0.20, "attrition": 0.50},
        "baseline_family": "elo",
        "market_available": False,
        "context_sources": ["ncaa", "cev", "fivb", "espn"],
        "calibration": {"mode": "oof", "method": "beta"},
        "model_structure": {"features": "base", "time_decay": False, "half_life_days": 180},
        "retraining": {
            "min_settled": 50,
            "min_new_settled": 50,
            "cooldown_hours": settings.retrain_cooldown_hours,
            "hard_slope": [0.8, 1.2],
            "soft_log_loss_delta": 0.01,
        },
        "training": {
            "moneyline": {"script": "train_team.py", "args": ["--sport", "volleyball"]},
            "totals": {"script": "train_totals.py", "args": ["--sport", "volleyball"]},
        },
        "settlement": "final_score",
        "calibration_slices": ["conference", "neutral_site"],
    },
    "esports": {
        "version": PROFILE_VERSION,
        "game_form": "moba",
        "scoring_dependency": "objective",
        "state_dynamics": {"reset": 0.20, "snowball": 0.85, "attrition": 0.30},
        "baseline_family": "elo",
        "market_available": False,
        "model_titles": ["Dota 2"],
        "context_sources": ["pandascore", "opendota", "liquipedia", "hltv"],
        "calibration": {"mode": "legacy", "method": "isotonic"},
        "model_structure": {"features": "base", "time_decay": False, "half_life_days": 120},
        "retraining": {
            "min_settled": 50,
            "min_new_settled": 20,
            "cooldown_hours": settings.retrain_cooldown_hours,
            "hard_slope": [0.8, 1.2],
            "soft_log_loss_delta": 0.01,
        },
        "training": {
            "moneyline": {"script": "train_team.py", "args": ["--sport", "esports"]},
            "totals": {"script": "train_totals.py", "args": ["--sport", "esports"]},
        },
        "settlement": "final_score",
        "calibration_slices": ["patch", "best_of"],
    },
    "basketball": {
        "version": PROFILE_VERSION,
        "game_form": "invasion",
        "scoring_dependency": "time",
        "state_dynamics": {"reset": 0.25, "snowball": 0.50, "attrition": 0.80},
        "baseline_family": "elo",
        "market_available": True,
        "context_sources": ["nba", "espn", "ncaa"],
        "calibration": {"mode": "legacy", "method": "isotonic"},
        "model_structure": {"features": "base", "time_decay": False, "half_life_days": 365},
        "retraining": {
            "min_settled": 50,
            "min_new_settled": 30,
            "cooldown_hours": settings.retrain_cooldown_hours,
            "hard_slope": [0.8, 1.2],
            "soft_log_loss_delta": 0.01,
        },
        "training": {
            "moneyline": {"script": "train_team.py", "args": ["--sport", "basketball"]},
        },
        "settlement": "final_score",
        "calibration_slices": ["league", "rest_days"],
    },
}

REQUIRED_KEYS = {
    "version",
    "game_form",
    "scoring_dependency",
    "state_dynamics",
    "baseline_family",
    "market_available",
    "calibration",
    "model_structure",
    "context_sources",
    "retraining",
    "settlement",
    "calibration_slices",
}
BASELINE_FAMILIES = {"skellam", "elo", "run_distribution", "pace_efficiency", "scorecard"}


def get(sport: str) -> dict | None:
    profile = PROFILES.get(sport)
    return deepcopy(profile) if profile else None


def all_profiles() -> dict[str, dict]:
    return deepcopy(PROFILES)


def validate(profile: dict) -> dict:
    missing = REQUIRED_KEYS - set(profile)
    if missing:
        raise ValueError(f"sport profile missing keys: {sorted(missing)}")
    dynamics = profile["state_dynamics"]
    for key in ("reset", "snowball", "attrition"):
        value = dynamics.get(key)
        if not isinstance(value, (int, float)) or not 0.0 <= float(value) <= 1.0:
            raise ValueError(f"state_dynamics.{key} must be between 0 and 1")
    if profile["baseline_family"] not in BASELINE_FAMILIES:
        raise ValueError(f"unsupported baseline family: {profile['baseline_family']}")
    retraining = profile["retraining"]
    if int(retraining.get("cooldown_hours", 0)) != settings.retrain_cooldown_hours:
        raise ValueError(
            f"retraining cooldown must be {settings.retrain_cooldown_hours} hours"
        )
    if int(retraining.get("min_settled", 0)) < 1:
        raise ValueError("retraining min_settled must be positive")
    if int(retraining.get("min_new_settled", 0)) < 1:
        raise ValueError("retraining min_new_settled must be positive")
    if not isinstance(profile["market_available"], bool):
        raise ValueError("market_available must be boolean")
    calibration = profile["calibration"]
    if calibration.get("mode") not in {"legacy", "oof"}:
        raise ValueError("calibration.mode must be legacy or oof")
    if calibration.get("method") not in {"isotonic", "platt", "beta"}:
        raise ValueError("calibration.method must be isotonic, platt or beta")
    structure = profile["model_structure"]
    if structure.get("features") not in {"base", "advanced"}:
        raise ValueError("model_structure.features must be base or advanced")
    if int(structure.get("half_life_days", 0)) < 1:
        raise ValueError("model_structure.half_life_days must be positive")
    return profile


def mechanism_vector(profile: dict) -> list[float]:
    dynamics = profile["state_dynamics"]
    return [float(dynamics["reset"]), float(dynamics["snowball"]), float(dynamics["attrition"])]


def model_structure(sport: str) -> dict:
    profile = PROFILES.get(sport)
    if not profile:
        return {"features": "base", "time_decay": False, "half_life_days": 365}
    return deepcopy(profile["model_structure"])


def calibration_config(sport: str) -> dict:
    profile = PROFILES.get(sport)
    if not profile:
        return {"mode": "legacy", "method": "isotonic"}
    return deepcopy(profile["calibration"])


def baseline_family(sport: str) -> str | None:
    profile = PROFILES.get(sport)
    return profile["baseline_family"] if profile else None


def min_new_settled(sport: str) -> int:
    profile = PROFILES.get(sport)
    if not profile:
        return settings.retrain_min_new_settled
    return int(
        profile["retraining"].get(
            "min_new_settled", settings.retrain_min_new_settled
        )
    )


def training_command(sport: str, market: str) -> dict | None:
    profile = PROFILES.get(sport)
    entry = ((profile or {}).get("training") or {}).get(market)
    if entry:
        return {"script": entry["script"], "args": list(entry.get("args", []))}
    if market == "moneyline":
        return {"script": "train_team.py", "args": ["--sport", sport]}
    if market == "totals":
        return {"script": "train_totals.py", "args": ["--sport", sport]}
    return None


def model_titles(sport: str) -> list[str]:
    profile = PROFILES.get(sport)
    return list((profile or {}).get("model_titles") or [])


def cooldown_hours(sport: str) -> int:
    profile = PROFILES.get(sport)
    return (
        int(profile["retraining"]["cooldown_hours"])
        if profile
        else settings.retrain_cooldown_hours
    )


for _name, _profile in PROFILES.items():
    validate(_profile)
