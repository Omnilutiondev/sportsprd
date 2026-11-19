from __future__ import annotations

import json
import math
import re

LEAGUE_GOALS_PER_TEAM = 2.85
SHRINK = 0.7
POISSON_LIMIT = 20


def _poisson_at_least(k: int, lam: float) -> float:
    if lam <= 0:
        return 0.0
    cdf = sum(math.exp(-lam) * lam**i / math.factorial(i) for i in range(k))
    return max(0.0, min(1.0, 1 - cdf))


def _poisson_pmf(k: int, lam: float) -> float:
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-lam) * lam**k / math.factorial(k)


def _poisson_draw(lam_home: float, lam_away: float) -> float:
    total = sum(
        _poisson_pmf(k, lam_home) * _poisson_pmf(k, lam_away) for k in range(POISSON_LIMIT)
    )
    return max(0.0, min(1.0, total))


def _poisson_total_over(threshold: float, lam_home: float, lam_away: float) -> float:
    """P(home + away > threshold) for a half-integer threshold such as 5.5."""
    limit = math.floor(threshold)
    cdf = 0.0
    for home_goals in range(limit + 1):
        for away_goals in range(limit + 1 - home_goals):
            cdf += _poisson_pmf(home_goals, lam_home) * _poisson_pmf(away_goals, lam_away)
    return max(0.0, min(1.0, 1 - cdf))


def _poisson_margin_at_least(margin: int, lam_for: float, lam_against: float) -> float:
    total = sum(
        _poisson_pmf(against_goals, lam_against) * _poisson_at_least(against_goals + margin, lam_for)
        for against_goals in range(POISSON_LIMIT)
    )
    return max(0.0, min(1.0, total))


def _clip(probability: float) -> float:
    return round(min(0.98, max(0.02, probability)), 4)


def _clip_total(probability: float) -> float:
    return round(min(1.0, max(0.0, probability)), 4)


def _normal_at_least(threshold: float, mean: float, sigma: float) -> float:
    if sigma <= 0:
        return 1.0 if mean >= threshold else 0.0
    z = (threshold - 0.5 - mean) / (sigma * math.sqrt(2))
    return max(0.0, min(1.0, 0.5 * math.erfc(z)))


def _shot_rates(conn, event) -> dict | None:
    rows = conn.execute(
        "SELECT e.home_team_id, e.away_team_id, s.home_shots, s.away_shots "
        "FROM hockey_game_stats s JOIN events e ON e.id = s.event_id "
        "WHERE e.sport = 'hockey' AND e.start_time_utc < ? "
        "AND (e.home_team_id = ? OR e.away_team_id = ?) "
        "AND s.home_shots IS NOT NULL AND s.away_shots IS NOT NULL "
        "ORDER BY e.start_time_utc DESC LIMIT 20",
        (event["start_time_utc"], event["home_team_id"], event["away_team_id"]),
    ).fetchall()
    if not rows:
        return None
    totals: dict[str, list[int]] = {}
    against: dict[str, list[int]] = {}
    for row in rows:
        home_id = row["home_team_id"]
        away_id = row["away_team_id"]
        home_shots = int(row["home_shots"])
        away_shots = int(row["away_shots"])
        totals.setdefault(home_id, []).append(home_shots)
        against.setdefault(home_id, []).append(away_shots)
        totals.setdefault(away_id, []).append(away_shots)
        against.setdefault(away_id, []).append(home_shots)

    def average(values: list[int], fallback: float) -> float:
        return sum(values) / len(values) if values else fallback

    home_for = average(totals.get(event["home_team_id"], []), 30.5)
    away_for = average(totals.get(event["away_team_id"], []), 30.5)
    home_against = average(against.get(event["home_team_id"], []), 30.5)
    away_against = average(against.get(event["away_team_id"], []), 30.5)
    return {
        "home": 0.5 * (home_for + away_against),
        "away": 0.5 * (away_for + home_against),
        "sigma": 8.5,
    }


def _actual_result(score, opp_score, wanted: str) -> bool | None:
    result = _result(score, opp_score)
    return None if result is None else result == wanted


def _latest_moneyline(conn, event_id: str):
    return conn.execute(
        "SELECT probability, selection, feature_snapshot_id FROM predictions "
        "WHERE event_id = ? AND market = 'moneyline' ORDER BY created_at DESC LIMIT 1",
        (event_id,),
    ).fetchone()


def _home_probability(row) -> float:
    probability = float(row["probability"])
    return probability if row["selection"] == "home" else 1.0 - probability


def _tennis_set_counts(score_detail) -> tuple[int, int] | None:
    """Set wins for (home, away) parsed from a score string such as '6-2 7-6(4)'."""
    if not score_detail or not isinstance(score_detail, str):
        return None
    if re.search(r"\b(RET|ABD|W/O|WO|DEF|WALKOVER)\b", score_detail, re.IGNORECASE):
        return None
    set_summary = re.match(r"^\s*(\d+)-(\d+)\s+sets?\s*$", score_detail, re.IGNORECASE)
    if set_summary:
        return int(set_summary.group(1)), int(set_summary.group(2))
    home_sets = away_sets = 0
    found = False
    for token in score_detail.split():
        match = re.match(r"(\d+)-(\d+)", token)
        if not match:
            continue
        home_games, away_games = int(match.group(1)), int(match.group(2))
        if max(home_games, away_games) < 6:
            continue
        found = True
        if home_games > away_games:
            home_sets += 1
        elif away_games > home_games:
            away_sets += 1
    if not found or max(home_sets, away_sets) < 2:
        return None
    return (home_sets, away_sets)


def _volleyball_set_counts(event) -> tuple[int, int] | None:
    detail = event.get("score_detail")
    if detail:
        try:
            parsed = json.loads(detail)
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, dict):
            sets = parsed.get("sets")
            if isinstance(sets, (list, tuple)) and len(sets) >= 2:
                try:
                    return int(sets[0]), int(sets[1])
                except (TypeError, ValueError):
                    pass
    home_sets = event.get("home_score")
    away_sets = event.get("away_score")
    if home_sets is None or away_sets is None:
        return None
    return int(home_sets), int(away_sets)


def _volleyball_linescores(event) -> tuple[list[int], list[int]] | None:
    detail = event.get("score_detail")
    if not detail:
        return None
    try:
        parsed = json.loads(detail)
    except (TypeError, ValueError):
        return None
    if not isinstance(parsed, dict):
        return None
    lines = parsed.get("linescores")
    if not isinstance(lines, dict):
        return None
    home_raw = lines.get("home") or []
    away_raw = lines.get("away") or []
    try:
        home = [int(float(value)) for value in home_raw]
        away = [int(float(value)) for value in away_raw]
    except (TypeError, ValueError):
        return None
    if not home or len(home) != len(away):
        return None
    return home, away


def _volleyball_point_profile(conn, event) -> dict[int, dict] | None:
    rows = conn.execute(
        "SELECT score_detail FROM events WHERE sport = 'volleyball' AND is_final = 1 "
        "AND start_time_utc < ? AND score_detail LIKE '%linescores%' "
        "ORDER BY start_time_utc DESC LIMIT 800",
        (event["start_time_utc"],),
    ).fetchall()
    buckets: dict[int, list[int]] = {3: [], 4: [], 5: []}
    for row in rows:
        try:
            parsed = json.loads(row["score_detail"])
            lines = parsed["linescores"]
            home = [int(float(value)) for value in lines["home"]]
            away = [int(float(value)) for value in lines["away"]]
        except (TypeError, ValueError, KeyError):
            continue
        if len(home) != len(away) or len(home) not in buckets:
            continue
        buckets[len(home)].append(sum(home) + sum(away))
    profile = {}
    for sets, values in buckets.items():
        if values:
            profile[sets] = {
                "n": len(values),
                "mean": sum(values) / len(values),
                "over": sum(value > 139.5 for value in values) / len(values),
            }
    return profile or None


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
    row = _latest_moneyline(conn, event["id"])
    if not row:
        return None
    home_probability = _home_probability(row)
    away_probability = 1.0 - home_probability
    home = event["home_name"] or "Home"
    away = event["away_name"] or "Away"
    home_goals = event.get("home_score")
    away_goals = event.get("away_score")
    total_goals = (
        None
        if home_goals is None or away_goals is None
        else int(home_goals) + int(away_goals)
    )
    stats = conn.execute(
        "SELECT * FROM hockey_game_stats WHERE event_id = ?", (event["id"],)
    ).fetchone()
    period_scores: list[dict] = []
    if stats and stats["period_scores"]:
        try:
            parsed = json.loads(stats["period_scores"])
            if isinstance(parsed, list):
                period_scores = parsed
        except (TypeError, ValueError):
            period_scores = []
    first_period = next(
        (p for p in period_scores if int(p.get("period") or 0) == 1),
        {"home": 0, "away": 0},
    )
    first_goal = stats["first_goal_team_id"] if stats else None
    regulation_home = stats["regulation_home_score"] if stats else None
    regulation_away = stats["regulation_away_score"] if stats else None
    items = [
        {
            "label": f"{home} wins",
            "probability": _clip(home_probability),
            "actual": _actual_result(home_goals, away_goals, "W"),
            "subject": home,
            "scope": "team",
        },
        {
            "label": f"{away} wins",
            "probability": _clip(away_probability),
            "actual": _actual_result(away_goals, home_goals, "W"),
            "subject": away,
            "scope": "team",
        },
    ]
    payload = {
        "kind": "team_goals",
        "note": (
            "Home and away wins use the published estimate; period, first-goal and shot "
            "outcomes are derived from recent scoring and shot rates."
        ),
        "items": items,
    }
    snapshot = None
    if row["feature_snapshot_id"]:
        snapshot = conn.execute(
            "SELECT features_json FROM feature_snapshots WHERE id = ?",
            (row["feature_snapshot_id"],),
        ).fetchone()
    if not snapshot:
        return payload
    features = json.loads(snapshot["features_json"])
    home_rate = 0.5 * (features["home_gf_avg"] + features["away_ga_avg"])
    away_rate = 0.5 * (features["away_gf_avg"] + features["home_ga_avg"])
    lam_home = SHRINK * home_rate + (1 - SHRINK) * LEAGUE_GOALS_PER_TEAM
    lam_away = SHRINK * away_rate + (1 - SHRINK) * LEAGUE_GOALS_PER_TEAM
    both_score = (
        None
        if home_goals is None or away_goals is None
        else int(home_goals) >= 1 and int(away_goals) >= 1
    )
    over_actual = None if total_goals is None else total_goals > 5.5
    under_actual = None if total_goals is None else total_goals < 5.5
    home_margin_actual = (
        None
        if home_goals is None or away_goals is None
        else int(home_goals) - int(away_goals) >= 2
    )
    away_margin_actual = (
        None
        if home_goals is None or away_goals is None
        else int(away_goals) - int(home_goals) >= 2
    )
    draw_actual = (
        None
        if regulation_home is None or regulation_away is None
        else int(regulation_home) == int(regulation_away)
    )
    over_probability = _poisson_total_over(5.5, lam_home, lam_away)
    period_home = lam_home / 3.0
    period_away = lam_away / 3.0
    first_period_home = sum(
        _poisson_pmf(h, period_home) * _poisson_pmf(a, period_away)
        for h in range(POISSON_LIMIT)
        for a in range(h + 1)
        if h > a
    )
    first_period_away = sum(
        _poisson_pmf(a, period_away) * _poisson_pmf(h, period_home)
        for a in range(POISSON_LIMIT)
        for h in range(a + 1)
        if a > h
    )
    first_period_draw = _poisson_draw(period_home, period_away)
    first_goal_home = (
        lam_home / (lam_home + lam_away) if lam_home + lam_away > 0 else 0.5
    )
    shots = _shot_rates(conn, event)
    shot_items = []
    if shots:
        shot_items = [
            {
                "label": f"{home} 30+ shots",
                "probability": _clip(_normal_at_least(30, shots["home"], shots["sigma"])),
                "actual": None if not stats or stats["home_shots"] is None else int(stats["home_shots"]) >= 30,
                "subject": home,
                "scope": "team",
            },
            {
                "label": f"{away} 30+ shots",
                "probability": _clip(_normal_at_least(30, shots["away"], shots["sigma"])),
                "actual": None if not stats or stats["away_shots"] is None else int(stats["away_shots"]) >= 30,
                "subject": away,
                "scope": "team",
            },
            {
                "label": "Total shots over 60.5",
                "probability": _clip_total(
                    _normal_at_least(60.5, shots["home"] + shots["away"], shots["sigma"] * math.sqrt(2))
                ),
                "actual": (
                    None
                    if not stats or stats["home_shots"] is None or stats["away_shots"] is None
                    else int(stats["home_shots"]) + int(stats["away_shots"]) > 60.5
                ),
                "subject": None,
                "scope": "match",
            },
            {
                "label": "Total shots under 60.5",
                "probability": _clip_total(
                    1 - _normal_at_least(60.5, shots["home"] + shots["away"], shots["sigma"] * math.sqrt(2))
                ),
                "actual": (
                    None
                    if not stats or stats["home_shots"] is None or stats["away_shots"] is None
                    else int(stats["home_shots"]) + int(stats["away_shots"]) < 60.5
                ),
                "subject": None,
                "scope": "match",
            },
        ]
    items.extend(
        [
            {
                "label": "Draw after 60 minutes",
                "probability": _clip(_poisson_draw(lam_home, lam_away)),
                "actual": draw_actual,
                "subject": None,
                "scope": "match",
            },
            {
                "label": "Both teams score",
                "probability": _clip(
                    _poisson_at_least(1, lam_home) * _poisson_at_least(1, lam_away)
                ),
                "actual": both_score,
                "subject": None,
                "scope": "match",
            },
            {
                "label": "Total goals over 5.5",
                "probability": _clip_total(over_probability),
                "actual": over_actual,
                "subject": None,
                "scope": "match",
            },
            {
                "label": "Total goals under 5.5",
                "probability": _clip_total(1 - over_probability),
                "actual": under_actual,
                "subject": None,
                "scope": "match",
            },
            {
                "label": f"{home} scores 1+",
                "probability": _clip(_poisson_at_least(1, lam_home)),
                "actual": _actual_at_least(home_goals, 1),
                "subject": home,
                "scope": "team",
            },
            {
                "label": f"{home} scores 2+",
                "probability": _clip(_poisson_at_least(2, lam_home)),
                "actual": _actual_at_least(home_goals, 2),
                "subject": home,
                "scope": "team",
            },
            {
                "label": f"{away} scores 1+",
                "probability": _clip(_poisson_at_least(1, lam_away)),
                "actual": _actual_at_least(away_goals, 1),
                "subject": away,
                "scope": "team",
            },
            {
                "label": f"{away} scores 2+",
                "probability": _clip(_poisson_at_least(2, lam_away)),
                "actual": _actual_at_least(away_goals, 2),
                "subject": away,
                "scope": "team",
            },
            {
                "label": f"{home} wins by 2+",
                "probability": _clip(_poisson_margin_at_least(2, lam_home, lam_away)),
                "actual": home_margin_actual,
                "subject": home,
                "scope": "team",
            },
            {
                "label": f"{away} wins by 2+",
                "probability": _clip(_poisson_margin_at_least(2, lam_away, lam_home)),
                "actual": away_margin_actual,
                "subject": away,
                "scope": "team",
            },
            {
                "label": f"First period: {home}",
                "probability": _clip(first_period_home),
                "actual": None if not period_scores else int(first_period["home"]) > int(first_period["away"]),
                "subject": home,
                "scope": "team",
            },
            {
                "label": f"First period: {away}",
                "probability": _clip(first_period_away),
                "actual": None if not period_scores else int(first_period["away"]) > int(first_period["home"]),
                "subject": away,
                "scope": "team",
            },
            {
                "label": "First period draw",
                "probability": _clip(first_period_draw),
                "actual": None if not period_scores else int(first_period["home"]) == int(first_period["away"]),
                "subject": None,
                "scope": "match",
            },
            {
                "label": "First period total over 1.5",
                "probability": _clip_total(
                    _poisson_total_over(1.5, period_home, period_away)
                ),
                "actual": (
                    None
                    if not period_scores
                    else int(first_period["home"]) + int(first_period["away"]) > 1.5
                ),
                "subject": None,
                "scope": "match",
            },
            {
                "label": "First period total under 1.5",
                "probability": _clip_total(
                    1 - _poisson_total_over(1.5, period_home, period_away)
                ),
                "actual": (
                    None
                    if not period_scores
                    else int(first_period["home"]) + int(first_period["away"]) < 1.5
                ),
                "subject": None,
                "scope": "match",
            },
            {
                "label": f"First goal: {home}",
                "probability": _clip(first_goal_home),
                "actual": None if first_goal is None else first_goal == event["home_team_id"],
                "subject": home,
                "scope": "team",
            },
            {
                "label": f"First goal: {away}",
                "probability": _clip(1 - first_goal_home),
                "actual": None if first_goal is None else first_goal == event["away_team_id"],
                "subject": away,
                "scope": "team",
            },
            *shot_items,
        ]
    )
    payload["expected_goals"] = {"home": round(lam_home, 2), "away": round(lam_away, 2)}
    if period_scores:
        payload["period_scores"] = period_scores
    if shots:
        payload["expected_shots"] = {"home": round(shots["home"], 1), "away": round(shots["away"], 1)}
    return payload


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
    row = _latest_moneyline(conn, event["id"])
    if not row:
        return None
    match_prob = _home_probability(row)
    s = _set_probability(match_prob)
    home = event["home_name"] or "Player A"
    away = event["away_name"] or "Player B"
    winner_home = None
    if event.get("home_score") is not None and event.get("away_score") is not None:
        if int(event["home_score"]) != int(event["away_score"]):
            winner_home = int(event["home_score"]) > int(event["away_score"])
    counts = _tennis_set_counts(event.get("score_detail"))
    if counts is None and event.get("home_score") is not None and event.get("away_score") is not None:
        candidate = (int(event["home_score"]), int(event["away_score"]))
        if max(candidate) >= 2:
            counts = candidate
    if counts is not None:
        if winner_home is not None and (counts[0] > counts[1]) != winner_home:
            counts = None
        elif winner_home is None:
            winner_home = counts[0] > counts[1]
    home_sets, away_sets = counts if counts is not None else (None, None)
    return {
        "kind": "sets",
        "note": "Derived from the match probability assuming independent sets.",
        "items": [
            {
                "label": f"{home} wins",
                "probability": _clip(match_prob),
                "actual": winner_home,
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins",
                "probability": _clip(1 - match_prob),
                "actual": None if winner_home is None else not winner_home,
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": f"{home} wins 2-0",
                "probability": _clip(s * s),
                "actual": _actual_between(home_sets, away_sets, 2, 0),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{home} wins 2-1",
                "probability": _clip(2 * s * s * (1 - s)),
                "actual": _actual_between(home_sets, away_sets, 2, 1),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins 2-0",
                "probability": _clip((1 - s) ** 2),
                "actual": _actual_between(away_sets, home_sets, 2, 0),
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins 2-1",
                "probability": _clip(2 * (1 - s) ** 2 * s),
                "actual": _actual_between(away_sets, home_sets, 2, 1),
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": f"{home} wins at least 1 set",
                "probability": _clip(1 - (1 - s) ** 2),
                "actual": winner_home,
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins at least 1 set",
                "probability": _clip(1 - s * s),
                "actual": None if winner_home is None else not winner_home,
                "subject": away,
                "scope": "competitor",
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
    row = _latest_moneyline(conn, event["id"])
    if not row:
        return None
    match_prob = _home_probability(row)
    target = min(0.98, max(0.02, match_prob))
    # Best of five: first to three sets, independent sets.
    s = _solve(target, lambda m: m**3 * (1 + 3 * (1 - m) + 6 * (1 - m) ** 2))
    home = event["home_name"] or "Home"
    away = event["away_name"] or "Away"
    counts = _volleyball_set_counts(event)
    home_sets, away_sets = counts if counts is not None else (None, None)
    total_sets = (
        None if home_sets is None or away_sets is None else home_sets + away_sets
    )
    lines = _volleyball_linescores(event)
    total_points = None if lines is None else sum(lines[0]) + sum(lines[1])
    first_set_home = None if lines is None else lines[0][0] > lines[1][0]
    first_set_away = None if lines is None else lines[1][0] > lines[0][0]
    p4 = 3 * s**3 * (1 - s) + 3 * (1 - s) ** 3 * s
    p5 = 6 * s**2 * (1 - s) ** 2
    p3 = max(0.0, 1 - p4 - p5)
    profile = _volleyball_point_profile(conn, event)
    expected_sets = 3 + p4 + 2 * p5
    expected_points = expected_sets * 45.5
    points_over = (
        p3 * _normal_at_least(139.5, 3 * 45.5, 10.0)
        + p4 * _normal_at_least(139.5, 4 * 45.5, 11.0)
        + p5 * _normal_at_least(139.5, 5 * 45.5, 12.0)
    )
    if profile:
        total_n = sum(row["n"] for row in profile.values())
        if total_n:
            points_over = sum(
                row["n"] / total_n * row["over"] for row in profile.values()
            )
            expected_points = sum(
                row["n"] / total_n * row["mean"] for row in profile.values()
            )
    return {
        "kind": "sets",
        "note": (
            "Derived from the match probability assuming independent sets, best of five; "
            "point totals use historical set-count and point distributions."
        ),
        "items": [
            {
                "label": f"{home} wins",
                "probability": _clip(match_prob),
                "actual": None if counts is None else home_sets > away_sets,
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins",
                "probability": _clip(1 - match_prob),
                "actual": None if counts is None else away_sets > home_sets,
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": f"{home} wins 3-0",
                "probability": _clip(s**3),
                "actual": _actual_between(home_sets, away_sets, 3, 0),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{home} wins 3-1",
                "probability": _clip(3 * s**3 * (1 - s)),
                "actual": _actual_between(home_sets, away_sets, 3, 1),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{home} wins 3-2",
                "probability": _clip(6 * s**3 * (1 - s) ** 2),
                "actual": _actual_between(home_sets, away_sets, 3, 2),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins 3-0",
                "probability": _clip((1 - s) ** 3),
                "actual": _actual_between(away_sets, home_sets, 3, 0),
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins 3-1",
                "probability": _clip(3 * (1 - s) ** 3 * s),
                "actual": _actual_between(away_sets, home_sets, 3, 1),
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins 3-2",
                "probability": _clip(6 * (1 - s) ** 3 * s**2),
                "actual": _actual_between(away_sets, home_sets, 3, 2),
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": "Match goes 4 sets",
                "probability": _clip(p4),
                "actual": None if total_sets is None else total_sets == 4,
                "subject": None,
                "scope": "match",
            },
            {
                "label": "Match goes 5 sets",
                "probability": _clip(p5),
                "actual": None if total_sets is None else total_sets == 5,
                "subject": None,
                "scope": "match",
            },
            {
                "label": "Both teams win at least 1 set",
                "probability": _clip(1 - s**3 - (1 - s) ** 3),
                "actual": (
                    None
                    if home_sets is None or away_sets is None
                    else home_sets >= 1 and away_sets >= 1
                ),
                "subject": None,
                "scope": "match",
            },
            {
                "label": f"First set: {home}",
                "probability": _clip(s),
                "actual": first_set_home,
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"First set: {away}",
                "probability": _clip(1 - s),
                "actual": first_set_away,
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": "Total points over 139.5",
                "probability": _clip_total(points_over),
                "actual": None if total_points is None else total_points > 139.5,
                "subject": None,
                "scope": "match",
            },
            {
                "label": "Total points under 139.5",
                "probability": _clip_total(1 - points_over),
                "actual": None if total_points is None else total_points < 139.5,
                "subject": None,
                "scope": "match",
            },
        ],
        "set_probability": {"home": round(s, 4), "away": round(1 - s, 4)},
        "expected_points": round(expected_points, 1),
    }


def _esports_maps(conn, event) -> dict | None:
    row = _latest_moneyline(conn, event["id"])
    if not row:
        return None
    detail = conn.execute("SELECT score_detail FROM events WHERE id = ?", (event["id"],)).fetchone()
    best_of = (_best_of(detail["score_detail"] if detail else None) or "Bo3").lower()
    if best_of not in ("bo3", "bo5"):
        return None
    match_prob = _home_probability(row)
    target = min(0.98, max(0.02, match_prob))
    home = event["home_name"] or "Home"
    away = event["away_name"] or "Away"
    home_maps = event.get("home_score")
    away_maps = event.get("away_score")
    total_maps = None if home_maps is None or away_maps is None else int(home_maps) + int(away_maps)
    both_win_actual = (
        None
        if home_maps is None or away_maps is None
        else int(home_maps) >= 1 and int(away_maps) >= 1
    )
    if best_of == "bo3":
        m = _solve(target, lambda x: x**2 * (3 - 2 * x))
        items = [
            {
                "label": f"{home} wins",
                "probability": _clip(match_prob),
                "actual": None if total_maps is None else home_maps > away_maps,
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins",
                "probability": _clip(1 - match_prob),
                "actual": None if total_maps is None else away_maps > home_maps,
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": f"{home} wins 2-0",
                "probability": _clip(m**2),
                "actual": _actual_between(home_maps, away_maps, 2, 0),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{home} wins 2-1",
                "probability": _clip(2 * m**2 * (1 - m)),
                "actual": _actual_between(home_maps, away_maps, 2, 1),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins 2-0",
                "probability": _clip((1 - m) ** 2),
                "actual": _actual_between(away_maps, home_maps, 2, 0),
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins 2-1",
                "probability": _clip(2 * (1 - m) ** 2 * m),
                "actual": _actual_between(away_maps, home_maps, 2, 1),
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": "Series goes 3 maps",
                "probability": _clip(2 * m * (1 - m)),
                "actual": None if total_maps is None else total_maps == 3,
                "subject": None,
                "scope": "match",
            },
            {
                "label": "Both teams win at least 1 map",
                "probability": _clip(1 - m**2 - (1 - m) ** 2),
                "actual": both_win_actual,
                "subject": None,
                "scope": "match",
            },
        ]
    else:
        m = _solve(target, lambda x: x**3 * (1 + 3 * (1 - x) + 6 * (1 - x) ** 2))
        items = [
            {
                "label": f"{home} wins",
                "probability": _clip(match_prob),
                "actual": None if total_maps is None else home_maps > away_maps,
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins",
                "probability": _clip(1 - match_prob),
                "actual": None if total_maps is None else away_maps > home_maps,
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": f"{home} wins 3-0",
                "probability": _clip(m**3),
                "actual": _actual_between(home_maps, away_maps, 3, 0),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{home} wins 3-1",
                "probability": _clip(3 * m**3 * (1 - m)),
                "actual": _actual_between(home_maps, away_maps, 3, 1),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{home} wins 3-2",
                "probability": _clip(6 * m**3 * (1 - m) ** 2),
                "actual": _actual_between(home_maps, away_maps, 3, 2),
                "subject": home,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins 3-0",
                "probability": _clip((1 - m) ** 3),
                "actual": _actual_between(away_maps, home_maps, 3, 0),
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins 3-1",
                "probability": _clip(3 * (1 - m) ** 3 * m),
                "actual": _actual_between(away_maps, home_maps, 3, 1),
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": f"{away} wins 3-2",
                "probability": _clip(6 * (1 - m) ** 3 * m**2),
                "actual": _actual_between(away_maps, home_maps, 3, 2),
                "subject": away,
                "scope": "competitor",
            },
            {
                "label": "Series goes 4 maps",
                "probability": _clip(3 * m**3 * (1 - m) + 3 * (1 - m) ** 3 * m),
                "actual": None if total_maps is None else total_maps == 4,
                "subject": None,
                "scope": "match",
            },
            {
                "label": "Series goes 5 maps",
                "probability": _clip(6 * m**2 * (1 - m) ** 2),
                "actual": None if total_maps is None else total_maps == 5,
                "subject": None,
                "scope": "match",
            },
            {
                "label": "Both teams win at least 1 map",
                "probability": _clip(1 - m**3 - (1 - m) ** 3),
                "actual": both_win_actual,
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


def _event_lean(conn, event_id: str) -> tuple[str | None, float | None]:
    row = conn.execute(
        "SELECT p.lean AS prediction_lean, d.lean AS diagnostics_lean, "
        "d.lean_confidence AS lean_confidence "
        "FROM predictions p LEFT JOIN prediction_diagnostics d ON d.prediction_id = p.id "
        "WHERE p.event_id = ? AND p.market = 'moneyline' ORDER BY p.created_at DESC LIMIT 1",
        (event_id,),
    ).fetchone()
    if not row:
        return None, None
    lean = row["diagnostics_lean"] or row["prediction_lean"]
    if lean not in ("home", "away"):
        return None, None
    confidence = row["lean_confidence"]
    return lean, None if confidence is None else float(confidence)


def _apply_lean(conn, event, payload: dict) -> dict:
    lean, lean_confidence = _event_lean(conn, event["id"])
    home = event.get("home_name")
    away = event.get("away_name")
    for item in payload["items"]:
        subject = item.get("subject")
        side = None
        if subject is not None:
            if home is not None and subject == home:
                side = "home"
            elif away is not None and subject == away:
                side = "away"
        aligned = bool(lean is not None and side == lean)
        item["lean_aligned"] = aligned
        item["lean"] = lean if aligned else None
    payload["items"] = sorted(
        payload["items"], key=lambda item: item["probability"], reverse=True
    )
    payload["lean"] = lean
    payload["lean_confidence"] = lean_confidence
    return payload


def _derived(conn, event) -> dict | None:
    if event["sport"] == "hockey":
        payload = _hockey_thresholds(conn, event)
    elif event["sport"] == "tennis":
        payload = _tennis_sets(conn, event)
    elif event["sport"] == "volleyball":
        payload = _volleyball_sets(conn, event)
    elif event["sport"] == "esports":
        payload = _esports_maps(conn, event)
    else:
        payload = None
    return _apply_lean(conn, event, payload) if payload is not None else None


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
