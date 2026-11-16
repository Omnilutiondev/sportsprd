from __future__ import annotations

import json
import math

LEAGUE_GOALS_PER_TEAM = 2.85
SHRINK = 0.7


def _poisson_at_least(k: int, lam: float) -> float:
    if lam <= 0:
        return 0.0
    cdf = sum(math.exp(-lam) * lam**i / math.factorial(i) for i in range(k))
    return max(0.0, min(1.0, 1 - cdf))


def _display_detail(value):
    """Keep human-readable score strings, drop the JSON blobs used for provenance."""
    if not value:
        return None
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return value
    return None if isinstance(parsed, dict) else value


def _best_of(value):
    try:
        parsed = json.loads(value or "{}")
    except (TypeError, ValueError):
        return None
    return (parsed or {}).get("best_of")


def _result(team_score: int | None, opp_score: int | None) -> str | None:
    if team_score is None or opp_score is None:
        return None
    if team_score > opp_score:
        return "W"
    if team_score < opp_score:
        return "L"
    return "D"


def _h2h(conn, event, limit: int = 6) -> list[dict]:
    rows = conn.execute(
        """
        SELECT e.id, e.start_time_utc, e.home_team_id, e.away_team_id,
               e.home_score, e.away_score, e.score_detail,
               th.name AS home_name, ta.name AS away_name
        FROM events e
        LEFT JOIN teams th ON th.id = e.home_team_id
        LEFT JOIN teams ta ON ta.id = e.away_team_id
        WHERE e.sport = ? AND e.is_final = 1 AND e.start_time_utc < ?
          AND ((e.home_team_id = ? AND e.away_team_id = ?) OR (e.home_team_id = ? AND e.away_team_id = ?))
        ORDER BY e.start_time_utc DESC LIMIT ?
        """,
        (
            event["sport"],
            event["start_time_utc"],
            event["home_team_id"],
            event["away_team_id"],
            event["away_team_id"],
            event["home_team_id"],
            limit,
        ),
    ).fetchall()
    out = []
    for row in rows:
        team_is_home = row["home_team_id"] == event["home_team_id"]
        team_score = row["home_score"] if team_is_home else row["away_score"]
        opp_score = row["away_score"] if team_is_home else row["home_score"]
        out.append(
            {
                "date": row["start_time_utc"][:10],
                "home": row["home_name"],
                "away": row["away_name"],
                "home_score": row["home_score"],
                "away_score": row["away_score"],
                "score_detail": _display_detail(row["score_detail"]),
                "result_for_home": _result(team_score, opp_score),
            }
        )
    return out


def _form(conn, team_id: str, sport: str, before: str, limit: int = 5) -> list[dict]:
    rows = conn.execute(
        """
        SELECT e.id, e.start_time_utc, e.home_team_id, e.away_team_id,
               e.home_score, e.away_score, e.score_detail,
               th.name AS home_name, ta.name AS away_name
        FROM events e
        LEFT JOIN teams th ON th.id = e.home_team_id
        LEFT JOIN teams ta ON ta.id = e.away_team_id
        WHERE e.sport = ? AND e.is_final = 1 AND e.start_time_utc < ?
          AND (e.home_team_id = ? OR e.away_team_id = ?)
        ORDER BY e.start_time_utc DESC LIMIT ?
        """,
        (sport, before, team_id, team_id, limit),
    ).fetchall()
    out = []
    for row in rows:
        is_home = row["home_team_id"] == team_id
        team_score = row["home_score"] if is_home else row["away_score"]
        opp_score = row["away_score"] if is_home else row["home_score"]
        opponent = row["away_name"] if is_home else row["home_name"]
        out.append(
            {
                "date": row["start_time_utc"][:10],
                "opponent": opponent,
                "venue": "home" if is_home else "away",
                "team_score": team_score,
                "opponent_score": opp_score,
                "score_detail": _display_detail(row["score_detail"]),
                "result": _result(team_score, opp_score),
            }
        )
    return out


def _actual_at_least(score, threshold: int) -> bool | None:
    return None if score is None else int(score) >= threshold


def _actual_between(score, opp_score, team: int, opp: int) -> bool | None:
    if score is None or opp_score is None:
        return None
    return int(score) == team and int(opp_score) == opp


def _hockey_thresholds(conn, event) -> dict | None:
    snapshot = conn.execute(
        "SELECT fs.features_json FROM predictions p JOIN feature_snapshots fs ON fs.id = p.feature_snapshot_id "
        "WHERE p.event_id = ? AND p.market = 'moneyline' ORDER BY p.created_at DESC LIMIT 1",
        (event["id"],),
    ).fetchone()
    if not snapshot:
        return None
    features = json.loads(snapshot["features_json"])
    home_rate = 0.5 * (features["home_gf_avg"] + features["away_ga_avg"])
    away_rate = 0.5 * (features["away_gf_avg"] + features["home_ga_avg"])
    lam_home = SHRINK * home_rate + (1 - SHRINK) * LEAGUE_GOALS_PER_TEAM
    lam_away = SHRINK * away_rate + (1 - SHRINK) * LEAGUE_GOALS_PER_TEAM
    home = event["home_name"] or "Home"
    away = event["away_name"] or "Away"
    home_goals = event.get("home_score")
    away_goals = event.get("away_score")
    return {
        "kind": "team_goals",
        "note": "Derived from recent scoring rates (Poisson), not a published estimate.",
        "items": [
            {
                "label": f"{home} scores 1+",
                "probability": round(_poisson_at_least(1, lam_home), 4),
                "actual": _actual_at_least(home_goals, 1),
                "subject": home,
                "scope": "team",
            },
            {
                "label": f"{home} scores 2+",
                "probability": round(_poisson_at_least(2, lam_home), 4),
                "actual": _actual_at_least(home_goals, 2),
                "subject": home,
                "scope": "team",
            },
            {
                "label": f"{away} scores 1+",
                "probability": round(_poisson_at_least(1, lam_away), 4),
                "actual": _actual_at_least(away_goals, 1),
                "subject": away,
                "scope": "team",
            },
            {
                "label": f"{away} scores 2+",
                "probability": round(_poisson_at_least(2, lam_away), 4),
                "actual": _actual_at_least(away_goals, 2),
                "subject": away,
                "scope": "team",
            },
        ],
        "expected_goals": {"home": round(lam_home, 2), "away": round(lam_away, 2)},
    }


def _set_probability(match_probability: float) -> float:
    """Per-set win probability s such that s^2(3-2s) equals a best-of-three match probability."""
    target = min(0.98, max(0.02, match_probability))
    low, high = 0.0, 1.0
    for _ in range(60):
        mid = (low + high) / 2
        value = mid * mid * (3 - 2 * mid)
        if value < target:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def _tennis_sets(conn, event) -> dict | None:
    row = conn.execute(
        "SELECT probability, selection FROM predictions WHERE event_id = ? AND market = 'moneyline' "
        "ORDER BY created_at DESC LIMIT 1",
        (event["id"],),
    ).fetchone()
    if not row:
        return None
    match_prob = float(row["probability"]) if row["selection"] == "home" else 1 - float(row["probability"])
    s = _set_probability(match_prob)
    home = event["home_name"] or "Player A"
    away = event["away_name"] or "Player B"
    home_sets = event.get("home_score")
    away_sets = event.get("away_score")
    total_sets = None if home_sets is None or away_sets is None else int(home_sets) + int(away_sets)
    return {
        "kind": "sets",
        "note": "Derived from the match probability assuming independent sets.",
        "items": [
            {
                "label": f"{home} wins at least 1 set",
                "probability": round(1 - (1 - s) ** 2, 4),
                "actual": _actual_at_least(home_sets, 1),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{home} wins 2 sets",
                "probability": round(s * s, 4),
                "actual": _actual_at_least(home_sets, 2),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins at least 1 set",
                "probability": round(1 - s * s, 4),
                "actual": _actual_at_least(away_sets, 1),
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": "Match goes to 3 sets",
                "probability": round(2 * s * (1 - s), 4),
                "actual": None if total_sets is None else total_sets >= 3,
                "subject": None,
                "scope": "match",
            },
        ],
        "set_probability": {"home": round(s, 4), "away": round(1 - s, 4)},
    }


def _solve(target: float, fn) -> float:
    low, high = 0.0, 1.0
    for _ in range(60):
        mid = (low + high) / 2
        if fn(mid) < target:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def _volleyball_sets(conn, event) -> dict | None:
    row = conn.execute(
        "SELECT probability, selection FROM predictions WHERE event_id = ? AND market = 'moneyline' "
        "ORDER BY created_at DESC LIMIT 1",
        (event["id"],),
    ).fetchone()
    if not row:
        return None
    match_prob = float(row["probability"]) if row["selection"] == "home" else 1 - float(row["probability"])
    target = min(0.98, max(0.02, match_prob))
    # Best of five: first to three sets, independent sets.
    s = _solve(target, lambda m: m**3 * (1 + 3 * (1 - m) + 6 * (1 - m) ** 2))
    home = event["home_name"] or "Home"
    away = event["away_name"] or "Away"
    home_sets = event.get("home_score")
    away_sets = event.get("away_score")
    total_sets = None if home_sets is None or away_sets is None else int(home_sets) + int(away_sets)
    return {
        "kind": "sets",
        "note": "Derived from the match probability assuming independent sets, best of five.",
        "items": [
            {
                "label": f"{home} wins 3-0",
                "probability": round(s**3, 4),
                "actual": _actual_between(home_sets, away_sets, 3, 0),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{home} wins 3-1",
                "probability": round(3 * s**3 * (1 - s), 4),
                "actual": _actual_between(home_sets, away_sets, 3, 1),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{home} wins 3-2",
                "probability": round(6 * s**3 * (1 - s) ** 2, 4),
                "actual": _actual_between(home_sets, away_sets, 3, 2),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins at least 1 set",
                "probability": round(1 - s**3, 4),
                "actual": _actual_at_least(away_sets, 1),
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": "Match goes to 5 sets",
                "probability": round(6 * s**2 * (1 - s) ** 2, 4),
                "actual": None if total_sets is None else total_sets >= 5,
                "subject": None,
                "scope": "match",
            },
        ],
        "set_probability": {"home": round(s, 4), "away": round(1 - s, 4)},
    }


def _esports_maps(conn, event) -> dict | None:
    row = conn.execute(
        "SELECT probability, selection FROM predictions WHERE event_id = ? AND market = 'moneyline' "
        "ORDER BY created_at DESC LIMIT 1",
        (event["id"],),
    ).fetchone()
    if not row:
        return None
    detail = conn.execute("SELECT score_detail FROM events WHERE id = ?", (event["id"],)).fetchone()
    best_of = (_best_of(detail["score_detail"] if detail else None) or "Bo3").lower()
    if best_of not in ("bo3", "bo5"):
        return None
    match_prob = float(row["probability"]) if row["selection"] == "home" else 1 - float(row["probability"])
    target = min(0.98, max(0.02, match_prob))
    home = event["home_name"] or "Home"
    away = event["away_name"] or "Away"
    home_maps = event.get("home_score")
    away_maps = event.get("away_score")
    total_maps = None if home_maps is None or away_maps is None else int(home_maps) + int(away_maps)
    if best_of == "bo3":
        m = _solve(target, lambda x: x**2 * (3 - 2 * x))
        items = [
            {
                "label": f"{home} wins 2-0",
                "probability": round(m**2, 4),
                "actual": _actual_between(home_maps, away_maps, 2, 0),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{home} wins 2-1",
                "probability": round(2 * m**2 * (1 - m), 4),
                "actual": _actual_between(home_maps, away_maps, 2, 1),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins at least 1 map",
                "probability": round(1 - m**2, 4),
                "actual": _actual_at_least(away_maps, 1),
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": "Series goes to 3 maps",
                "probability": round(2 * m * (1 - m), 4),
                "actual": None if total_maps is None else total_maps >= 3,
                "subject": None,
                "scope": "match",
            },
        ]
    else:
        m = _solve(target, lambda x: x**3 * (1 + 3 * (1 - x) + 6 * (1 - x) ** 2))
        items = [
            {
                "label": f"{home} wins 3-0",
                "probability": round(m**3, 4),
                "actual": _actual_between(home_maps, away_maps, 3, 0),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{home} wins 3-1",
                "probability": round(3 * m**3 * (1 - m), 4),
                "actual": _actual_between(home_maps, away_maps, 3, 1),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{home} wins 3-2",
                "probability": round(6 * m**3 * (1 - m) ** 2, 4),
                "actual": _actual_between(home_maps, away_maps, 3, 2),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins at least 1 map",
                "probability": round(1 - m**3, 4),
                "actual": _actual_at_least(away_maps, 1),
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": "Series goes to 5 maps",
                "probability": round(6 * m**2 * (1 - m) ** 2, 4),
                "actual": None if total_maps is None else total_maps >= 5,
                "subject": None,
                "scope": "match",
            },
        ]
    return {
        "kind": "maps",
        "note": f"Derived from the series probability assuming independent maps, best of {best_of[-1]}.",
        "items": items,
        "map_probability": {"home": round(m, 4), "away": round(1 - m, 4)},
    }


def _derived(conn, event) -> dict | None:
    if event["sport"] == "hockey":
        return _hockey_thresholds(conn, event)
    if event["sport"] == "tennis":
        return _tennis_sets(conn, event)
    if event["sport"] == "volleyball":
        return _volleyball_sets(conn, event)
    if event["sport"] == "esports":
        return _esports_maps(conn, event)
    return None


def _event(conn, event_id: str):
    row = conn.execute(
        "SELECT e.*, th.name AS home_name, ta.name AS away_name FROM events e "
        "LEFT JOIN teams th ON th.id = e.home_team_id LEFT JOIN teams ta ON ta.id = e.away_team_id "
        "WHERE e.id = ?",
        (event_id,),
    ).fetchone()
    return dict(row) if row else None


def derived_insights(conn, event_id: str) -> dict | None:
    event = _event(conn, event_id)
    return _derived(conn, event) if event else None


def event_insights(conn, event_id: str) -> dict | None:
    event = _event(conn, event_id)
    if not event:
        return None
    return {
        "event": {
            "id": event["id"],
            "sport": event["sport"],
            "league": event["league"],
            "start_time_utc": event["start_time_utc"],
            "home": event["home_name"],
            "away": event["away_name"],
        },
        "h2h": _h2h(conn, event),
        "form": {
            "home": _form(conn, event["home_team_id"], event["sport"], event["start_time_utc"]),
            "away": _form(conn, event["away_team_id"], event["sport"], event["start_time_utc"]),
        },
        "derived": _derived(conn, event),
    }
