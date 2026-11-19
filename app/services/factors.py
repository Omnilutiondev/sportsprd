from __future__ import annotations

from datetime import timedelta

from .common import court_speed as _court_speed
from .common import event as _event
from .common import fact as _fact
from .common import parse_iso as _parse
from .common import same_team as _same
from .common import slug as _slug
from .common import venue_keys as _venue_keys
from .common import venue_matches as _venue_matches

TEAM_TZ = {
    "BOS": -5, "NYR": -5, "NYI": -5, "NJD": -5, "PHI": -5, "PIT": -5, "WSH": -5,
    "CAR": -5, "CBJ": -5, "DET": -5, "TOR": -5, "MTL": -5, "OTT": -5, "TBL": -5,
    "FLA": -5, "BUF": -5, "CHI": -6, "STL": -6, "NSH": -6, "DAL": -6, "MIN": -6,
    "WPG": -6, "COL": -7, "UTA": -7, "VGK": -8, "ANA": -8, "LAK": -8, "SJS": -8,
    "SEA": -8, "VAN": -8, "EDM": -7, "CGY": -7,
}

ALTITUDE = {
    "madrid": 667, "quito": 2850, "bogota": 2640, "gstaad": 1000, "kitzbuhel": 762,
    "kitzbühel": 762, "mexico city": 2240, "mexico": 2240, "sao paulo": 760, "são paulo": 760,
}

UNAVAILABLE = {
    "market_drift": "No market feed for this sport yet.",
    "puck_line": "No margin feed for this sport.",
    "jet_lag": "Team travel and time zones are only modelled for the NHL.",
    "road_trip": "Road-trip length is only modelled for the NHL.",
    "altitude": "Altitude is not known for this venue.",
    "qualifier_fatigue": "Recent match load is not available for this sport.",
    "defending_champion": "Tournament history is only modelled for tennis.",
    "trade_deadline": "Roster and deadline data are not ingested for this sport.",
    "clinch": "Standings and clinch scenarios are not modelled for this sport.",
    "goalie_quality": "Goalie quality data is not available for this sport.",
    "sentiment": "No sentiment feed is ingested; search notes may mention it.",
}


def _odds_captures(conn, event_id: str, market: str) -> list[tuple[str, list[dict]]]:
    rows = conn.execute(
        "SELECT captured_at, side, line, decimal_odds FROM odds_normalized "
        "WHERE event_id = ? AND market = ? ORDER BY captured_at, id",
        (event_id, market),
    ).fetchall()
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        grouped.setdefault(row["captured_at"], []).append(dict(row))
    return sorted(grouped.items())


def _implied(rows: list[dict]) -> dict[str, float]:
    totals: dict[str, list[float]] = {}
    for row in rows:
        price = row.get("decimal_odds")
        if not price or price <= 1:
            continue
        totals.setdefault(row["side"], []).append(1.0 / price)
    averages = {side: sum(values) / len(values) for side, values in totals.items() if values}
    overround = sum(averages.values())
    if overround <= 0:
        return {}
    return {side: value / overround for side, value in averages.items()}


def _side_for(event, name: str) -> str | None:
    if _same(name, event["home_name"] or ""):
        return "home"
    if _same(name, event["away_name"] or ""):
        return "away"
    return None


def _market_drift(conn, event, selection):
    captures = _odds_captures(conn, event["id"], "h2h")
    if not captures:
        return None
    if len(captures) < 2:
        return "neutral", "Only one market snapshot so far; no movement to measure.", None
    first_at, first_rows = captures[0]
    last_at, last_rows = captures[-1]
    first = _implied(first_rows)
    last = _implied(last_rows)
    drifts = {}
    for name in set(first) & set(last):
        side = _side_for(event, name)
        if side:
            drifts[side] = last[name] - first[name]
    if not drifts:
        return "neutral", "Market snapshots could not be matched to the two teams.", None
    side = max(drifts, key=lambda key: drifts[key])
    move = drifts[side]
    label = event["home_name"] if side == "home" else event["away_name"]
    if abs(move) >= 0.04:
        return (
            "favours_home" if side == "home" else "favours_away",
            f"Market moved materially toward {label} since the first snapshot.",
            side,
        )
    if abs(move) >= 0.02:
        return "neutral", f"Slight market move toward {label}; below the material threshold.", None
    return "neutral", "No material market move since the first snapshot.", None


def _implied_by_line(rows: list[dict]) -> dict[str, float]:
    lines = [abs(float(row["line"])) for row in rows if row.get("line") is not None]
    if not lines:
        return {}
    counts: dict[float, int] = {}
    for line in lines:
        counts[line] = counts.get(line, 0) + 1
    target = max(counts, key=lambda value: counts[value])
    selected = [row for row in rows if row.get("line") is not None and abs(float(row["line"])) == target]
    return _implied(selected)


def _puck_line(conn, event, selection):
    captures = _odds_captures(conn, event["id"], "spreads")
    if not captures:
        return None
    rows = captures[-1][1]
    implied = _implied_by_line(rows)
    if not implied:
        return None
    favourite = selection if selection in ("home", "away") else None
    if not favourite:
        return "neutral", "No model favourite to compare against the margin.", None
    fav_name = event["home_name"] if favourite == "home" else event["away_name"]
    dog_name = event["away_name"] if favourite == "home" else event["home_name"]
    fav_prob = next((prob for name, prob in implied.items() if _same(name, fav_name)), None)
    dog_prob = next((prob for name, prob in implied.items() if _same(name, dog_name)), None)
    if fav_prob is None or dog_prob is None:
        return None
    fav_line = next((row["line"] for row in rows if _same(row["side"], fav_name) and row.get("line") is not None), None)
    dog_line = next((row["line"] for row in rows if _same(row["side"], dog_name) and row.get("line") is not None), None)
    if fav_prob >= 0.55 and fav_line is not None and fav_line < 0:
        return "favours_home" if favourite == "home" else "favours_away", "Market positioning supports the favourite by a small margin.", favourite
    if dog_prob >= 0.55 and dog_line is not None and dog_line > 0:
        return "favours_away" if favourite == "home" else "favours_home", "Market positioning implies a tight, low-margin game.", "away" if favourite == "home" else "home"
    return "neutral", "Market positioning is close to a coin flip.", None


def _conditions(conn, event):
    if event["sport"] != "tennis":
        return None
    speed = _court_speed(conn, event["venue"])
    if not speed or speed.get("speed") is None:
        return None
    value = float(speed["speed"])
    surface = speed.get("surface") or "unknown"
    label = "fast" if value >= 1.4 else "slow" if value <= 1.2 else "medium-paced"
    return "neutral", f"Court speed index {value:g} on {surface} ({label}); no side-specific conditions edge.", None


def _bus_travel(conn, event):
    if event["sport"] != "volleyball" or not event["venue"]:
        return None
    start = _parse(event["start_time_utc"])
    assessed = 0
    travelled = []
    for side, team_id, name in (
        ("home", event["home_team_id"], event["home_name"]),
        ("away", event["away_team_id"], event["away_name"]),
    ):
        previous = conn.execute(
            "SELECT start_time_utc, venue FROM events WHERE sport = 'volleyball' AND is_final = 1 "
            "AND start_time_utc < ? AND (home_team_id = ? OR away_team_id = ?) "
            "ORDER BY start_time_utc DESC LIMIT 1",
            (event["start_time_utc"], team_id, team_id),
        ).fetchone()
        if not previous or not previous["venue"]:
            continue
        assessed += 1
        gap = (start - _parse(previous["start_time_utc"])).days
        if gap <= 2 and _slug(previous["venue"]) != _slug(event["venue"]):
            travelled.append((side, f"{name} played at {previous['venue']} {gap} day(s) ago"))
    if not assessed:
        return None
    if len(travelled) == 1:
        side, detail = travelled[0]
        detail += f" and travels to {event['venue']} on a short turnaround."
        return ("favours_away" if side == "home" else "favours_home"), detail, ("away" if side == "home" else "home")
    if len(travelled) == 2:
        return "neutral", "Both teams changed venue on a short turnaround; travel cancels out.", None
    return "neutral", "No short-turnaround venue change for either side.", None


def _volleyball_previous(conn, event, team_id: str):
    return conn.execute(
        "SELECT start_time_utc, venue FROM events WHERE sport = 'volleyball' AND is_final = 1 "
        "AND start_time_utc < ? AND (home_team_id = ? OR away_team_id = ?) "
        "ORDER BY start_time_utc DESC LIMIT 1",
        (event["start_time_utc"], team_id, team_id),
    ).fetchone()


def _rest_edge(conn, event):
    if event["sport"] != "volleyball":
        return None
    start = _parse(event["start_time_utc"])
    gaps = {}
    for side, team_id in (("home", event["home_team_id"]), ("away", event["away_team_id"])):
        previous = _volleyball_previous(conn, event, team_id)
        if previous:
            gaps[side] = (start - _parse(previous["start_time_utc"])).days
    if not gaps:
        return None
    if len(gaps) == 1:
        return "neutral", "Rest data is available for one side only; no clear edge.", None
    diff = gaps["home"] - gaps["away"]
    detail = (
        f"Rest days: {event['home_name']} {gaps['home']}, "
        f"{event['away_name']} {gaps['away']}."
    )
    if diff >= 3:
        return "favours_home", detail + " The home side is materially fresher.", "home"
    if diff <= -3:
        return "favours_away", detail + " The away side is materially fresher.", "away"
    return "neutral", detail + " Rest is comparable.", None


def _late_season_load(conn, event):
    if event["sport"] != "volleyball":
        return None
    start = _parse(event["start_time_utc"])
    if start.month not in (10, 11, 12):
        return None
    window_start = (start - timedelta(days=14)).isoformat().replace("+00:00", "Z")
    counts = {}
    for side, team_id in (("home", event["home_team_id"]), ("away", event["away_team_id"])):
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM events WHERE sport = 'volleyball' AND is_final = 1 "
            "AND start_time_utc >= ? AND start_time_utc < ? "
            "AND (home_team_id = ? OR away_team_id = ?)",
            (window_start, event["start_time_utc"], team_id, team_id),
        ).fetchone()
        counts[side] = row["n"]
    if not counts["home"] and not counts["away"]:
        return None
    diff = counts["home"] - counts["away"]
    detail = (
        f"Matches in the last 14 days: {event['home_name']} {counts['home']}, "
        f"{event['away_name']} {counts['away']}."
    )
    if diff >= 3:
        return "favours_away", detail + " The home side carries the heavier late-season load.", "away"
    if diff <= -3:
        return "favours_home", detail + " The away side carries the heavier late-season load.", "home"
    return "neutral", detail + " Late-season load is comparable.", None


def _tz(abbrev: str | None) -> int | None:
    return TEAM_TZ.get((abbrev or "").upper())


def _previous_game(conn, event, team_id: str):
    return conn.execute(
        "SELECT start_time_utc, home_team_id, away_team_id FROM events WHERE sport = 'hockey' AND is_final = 1 "
        "AND start_time_utc < ? AND (home_team_id = ? OR away_team_id = ?) ORDER BY start_time_utc DESC LIMIT 1",
        (event["start_time_utc"], team_id, team_id),
    ).fetchone()


def _abbrev(conn, team_id: str) -> str | None:
    row = conn.execute("SELECT abbreviation FROM teams WHERE id = ?", (team_id,)).fetchone()
    return row["abbreviation"] if row else None


def _jet_lag(conn, event):
    if event["sport"] != "hockey":
        return None
    start = _parse(event["start_time_utc"])
    flags = []
    assessed = 0
    for side, team_id, own_tz in (
        ("home", event["home_team_id"], _tz(event["home_abbrev"])),
        ("away", event["away_team_id"], _tz(event["away_abbrev"])),
    ):
        previous = _previous_game(conn, event, team_id)
        if not previous or own_tz is None:
            continue
        previous_location = previous["home_team_id"] if previous["home_team_id"] != team_id else previous["away_team_id"]
        previous_tz = _tz(_abbrev(conn, previous_location))
        current_tz = own_tz if side == "home" else _tz(event["home_abbrev"])
        if previous_tz is None or current_tz is None:
            continue
        assessed += 1
        local_hour = (start.hour + current_tz) % 24
        if current_tz - previous_tz >= 2 and local_hour <= 16:
            flags.append((side, event["home_name"] if side == "home" else event["away_name"], previous_tz, current_tz))
    if not flags:
        if assessed == 0:
            return None
        if assessed < 2:
            return "neutral", "Time-zone data is unavailable for one side; no clear travel edge.", None
        return "clear", "No west-to-east early-start travel pattern detected.", None
    parts = [
        f"{name} travelled {abs(prev - curr)} time zones east for a {(start.hour + curr) % 24:02d}:00 local start"
        for _, name, prev, curr in flags
    ]
    side = flags[0][0]
    lean = "away" if side == "home" else "home"
    return "flag", "; ".join(parts) + ".", lean


def _road_trip(conn, event):
    if event["sport"] != "hockey":
        return None
    rows = conn.execute(
        "SELECT home_team_id, away_team_id FROM events WHERE sport = 'hockey' AND is_final = 1 "
        "AND start_time_utc < ? AND (home_team_id = ? OR away_team_id = ?) ORDER BY start_time_utc DESC LIMIT 12",
        (event["start_time_utc"], event["away_team_id"], event["away_team_id"]),
    ).fetchall()
    if not rows:
        return None
    streak = 1  # the current game is a road game
    for row in rows:
        if row["away_team_id"] == event["away_team_id"]:
            streak += 1
        else:
            break
    if streak >= 4:
        return "flag", f"{event['away_name']} is on game {streak} of a road trip.", "home"
    return "clear", f"{event['away_name']} is on road game {streak} of the trip.", None


def _altitude(conn, event):
    if event["sport"] != "tennis":
        return None
    venue = (event["venue"] or "").lower()
    for key, meters in ALTITUDE.items():
        if key in venue and meters >= 900:
            return "neutral", f"{event['venue']} is at roughly {meters} m altitude; ball flight and bounce are faster.", None
    return "clear", "No known high-altitude venue for this match.", None


def _defending_champion(conn, event):
    if event["sport"] != "tennis":
        return None
    keys = _venue_keys(event["venue"])
    if not keys:
        return None
    start = _parse(event["start_time_utc"]).date()
    since = (start - timedelta(days=430)).isoformat()
    until = (start - timedelta(days=300)).isoformat()
    champions = []
    for team_id, label in ((event["home_team_id"], event["home_name"]), (event["away_team_id"], event["away_name"])):
        rows = conn.execute(
            "SELECT home_team_id, home_score, away_score, round, venue FROM events WHERE sport = 'tennis' AND is_final = 1 "
            "AND start_time_utc >= ? AND start_time_utc <= ? AND (home_team_id = ? OR away_team_id = ?)",
            (since, until, team_id, team_id),
        ).fetchall()
        won_title = any(
            (row["round"] or "").upper() == "F"
            and _venue_matches(row["venue"], keys)
            and row["home_score"] is not None
            and row["away_score"] is not None
            and (row["home_score"] > row["away_score"]) == (row["home_team_id"] == team_id)
            for row in rows
        )
        if won_title:
            champions.append((team_id, label))
    if len(champions) == 1:
        team_id, label = champions[0]
        return "favours_home" if team_id == event["home_team_id"] else "favours_away", f"{label} won this event last year and is defending the title.", "home" if team_id == event["home_team_id"] else "away"
    if len(champions) == 2:
        return "neutral", "Both players won this event in the last 13 months.", None
    return "neutral", "Neither player is the defending champion here.", None


def _qualifier_fatigue(conn, event):
    if event["sport"] != "tennis":
        return None
    start = _parse(event["start_time_utc"]).date()
    since = (start - timedelta(days=6)).isoformat()
    counts = {}
    for side, team_id in (("home", event["home_team_id"]), ("away", event["away_team_id"])):
        counts[side] = conn.execute(
            "SELECT COUNT(*) AS n FROM events WHERE sport = 'tennis' AND is_final = 1 "
            "AND start_time_utc >= ? AND start_time_utc < ? AND (home_team_id = ? OR away_team_id = ?)",
            (since, event["start_time_utc"], team_id, team_id),
        ).fetchone()["n"]
    home, away = counts["home"], counts["away"]
    if home >= 4 and away <= 2:
        return "flag", f"{event['home_name']} has played {home} matches in six days; {event['away_name']} has {away}.", "away"
    if away >= 4 and home <= 2:
        return "flag", f"{event['away_name']} has played {away} matches in six days; {event['home_name']} has {home}.", "home"
    if home == 0 and away == 0:
        recent = 0
        for team_id in (event["home_team_id"], event["away_team_id"]):
            row = conn.execute(
                "SELECT MAX(start_time_utc) AS ts FROM events WHERE sport = 'tennis' AND is_final = 1 "
                "AND start_time_utc < ? AND (home_team_id = ? OR away_team_id = ?)",
                (event["start_time_utc"], team_id, team_id),
            ).fetchone()
            if row and row["ts"] and (start - _parse(row["ts"]).date()).days <= 45:
                recent += 1
        if recent == 0:
            return None
    return "clear", f"Six-day match load: {event['home_name']} {home}, {event['away_name']} {away}.", None


def _trade_deadline(conn, event):
    if event["sport"] != "hockey" or (event["league"] or "").upper() != "NHL":
        return None
    day = _parse(event["start_time_utc"]).date()
    if (day.month, day.day) >= (2, 20) and (day.month, day.day) <= (3, 10):
        return "neutral", "Trade-deadline window; roster uncertainty is elevated.", None
    return "clear", "Outside the trade-deadline window.", None


def _clinch(conn, event):
    if event["sport"] != "hockey" or (event["league"] or "").upper() != "NHL":
        return None
    stats = _fact(conn, "nhl_team_stats").get("teams") or {}
    if not stats:
        return None
    day = _parse(event["start_time_utc"]).date()
    if day.month < 3 or day.month > 5:
        return "clear", "Not in the late-season clinch window.", None
    risks = []
    for side, team_id, label in (("home", event["home_team_id"], event["home_name"]), ("away", event["away_team_id"], event["away_name"])):
        row = stats.get(team_id)
        if row and row.get("point_pct_rank", 99) <= 2 and (row.get("games_played") or 0) >= 70:
            risks.append((side, label))
    if len(risks) == 1:
        side, label = risks[0]
        return "flag", f"{label} is a top-two team late in the season; possible clinch/rest risk.", "away" if side == "home" else "home"
    if len(risks) == 2:
        return "neutral", "Both teams are top-two late in the season; rest risk applies to both.", None
    return "clear", "No top-two team in the late-season clinch window.", None


def _goalie_quality(conn, event):
    if event["sport"] != "hockey":
        return None
    goalies = _fact(conn, "moneypuck_goalie_stats").get("goalies") or {}
    home = goalies.get((event["home_abbrev"] or "").upper())
    away = goalies.get((event["away_abbrev"] or "").upper())
    if not home or not away:
        return None
    detail = (
        f"Primary goalie GSAE: {event['home_name']} {home['name']} {home['gsae']:+.1f}; "
        f"{event['away_name']} {away['name']} {away['gsae']:+.1f}."
    )
    if home["gsae"] - away["gsae"] >= 4:
        return "clear", detail + " The home goalie has the stronger expected-goals profile.", "home"
    if away["gsae"] - home["gsae"] >= 4:
        return "clear", detail + " The away goalie has the stronger expected-goals profile.", "away"
    if home["gsae"] <= -3 and away["gsae"] >= 0:
        return "flag", detail + " The home goalie is underperforming his expected goals.", "away"
    if away["gsae"] <= -3 and home["gsae"] >= 0:
        return "flag", detail + " The away goalie is underperforming his expected goals.", "home"
    return "neutral", detail, None


def _item(conn, event, selection, item_id: str, label: str, weight: int, reason: str) -> dict:
    checks = {
        "market_drift": lambda: _market_drift(conn, event, selection),
        "puck_line": lambda: _puck_line(conn, event, selection),
        "conditions": lambda: _conditions(conn, event),
        "bus_travel": lambda: _bus_travel(conn, event),
        "rest_edge": lambda: _rest_edge(conn, event),
        "late_season_load": lambda: _late_season_load(conn, event),
        "jet_lag": lambda: _jet_lag(conn, event),
        "road_trip": lambda: _road_trip(conn, event),
        "altitude": lambda: _altitude(conn, event),
        "qualifier_fatigue": lambda: _qualifier_fatigue(conn, event),
        "defending_champion": lambda: _defending_champion(conn, event),
        "trade_deadline": lambda: _trade_deadline(conn, event),
        "clinch": lambda: _clinch(conn, event),
        "goalie_quality": lambda: _goalie_quality(conn, event),
    }
    if item_id not in checks:
        return {"id": item_id, "label": label, "status": "unavailable", "detail": reason, "lean": None, "weight": weight}
    result = checks[item_id]()
    if result is None:
        return {"id": item_id, "label": label, "status": "unavailable", "detail": reason, "lean": None, "weight": weight}
    status, detail, lean = result
    if status not in ("favours_home", "favours_away", "neutral"):
        status = "favours_home" if lean == "home" else "favours_away" if lean == "away" else "neutral"
    return {"id": item_id, "label": label, "status": status, "detail": detail, "lean": lean, "weight": weight}


CHECKLISTS = {
    "hockey": [
        ("Market mechanics", [
            ("market_drift", "Market movement before puck drop", 2, "No market snapshots yet."),
            ("puck_line", "Expected-margin asymmetry", 2, "No margin feed."),
        ]),
        ("Travel and environment", [
            ("jet_lag", "Time-zone jet lag", 1, "Travel data is unavailable."),
            ("road_trip", "Extended road trip", 1, "Schedule data is unavailable."),
        ]),
        ("Motivation and incentive", [
            ("clinch", "Playoff clinch trap", 1, "Standings are unavailable."),
            ("trade_deadline", "Trade-deadline distraction", 1, "Roster data is unavailable."),
        ]),
        ("Hype and regression", [
            ("goalie_quality", "Primary goalie quality gap", 1, "Goalie data is unavailable."),
        ]),
    ],
    "tennis": [
        ("Market mechanics", [
            ("market_drift", "Favourite drift against the model", 2, "No market snapshots yet."),
            ("puck_line", "Expected-margin divergence", 2, "No margin feed."),
        ]),
        ("Travel and environment", [
            ("altitude", "Altitude and ball physics", 1, "Venue altitude is unknown."),
            ("conditions", "Conditions shift (indoor/outdoor)", 1, "Court and weather conditions are not ingested."),
        ]),
        ("Motivation and incentive", [
            ("defending_champion", "Defending champion motivation", 1, "Tournament history is unavailable."),
            ("qualifier_fatigue", "Qualifier fatigue", 1, "Recent match load is unavailable."),
        ]),
        ("Hype and regression", [
            ("sentiment", "Young prodigy sentiment", 1, "No sentiment feed is ingested."),
        ]),
    ],
    "volleyball": [
        ("Market mechanics", [
            ("market_drift", "Total-points market compression", 2, "No market feed for this sport."),
            ("puck_line", "Set-margin drift", 2, "No set-margin feed."),
        ]),
        ("Travel and environment", [
            ("conditions", "Ceiling height and depth perception", 1, "Arena geometry is not ingested."),
            ("bus_travel", "Regional bus travel", 1, "Travel data is unavailable."),
        ]),
        ("Motivation and incentive", [
            ("rest_edge", "Rest and recovery edge", 1, "Recent match data is unavailable for one or both teams."),
            ("late_season_load", "Late-season schedule load", 1, "Recent match data is unavailable for one or both teams."),
        ]),
        ("Hype and regression", [
            ("sentiment", "National-team halo", 1, "No sentiment feed is ingested."),
        ]),
    ],
    "esports": [
        ("Market mechanics", [
            ("market_drift", "Scrim-rumour market collapse", 2, "No market feed for this sport."),
            ("puck_line", "Map/hero market discrepancy", 2, "No map-margin feed."),
        ]),
        ("Travel and environment", [
            ("conditions", "Server location and ping tax", 1, "Server and latency data are not ingested."),
            ("jet_lag", "LAN stage acclimation", 1, "Travel and LAN data are not ingested."),
        ]),
        ("Motivation and incentive", [
            ("hangover", "Post-championship hangover", 1, "Trophy history and motivation are not modelled."),
            ("saving", "Saving strategies before a major", 1, "Strategic intent is not observable."),
        ]),
        ("Hype and regression", [
            ("sentiment", "Clutch legacy inflation", 1, "No sentiment feed is ingested."),
        ]),
    ],
}


def build(conn, event_id: str, selection: str | None = None) -> dict | None:
    event = _event(conn, event_id)
    if not event:
        return None
    sections = []
    counts = {"favours_home": 0, "favours_away": 0, "neutral": 0, "unavailable": 0}
    score = 0
    for title, items in CHECKLISTS.get(event["sport"], []):
        rendered = []
        for item_id, label, weight, reason in items:
            item = _item(conn, event, selection, item_id, label, weight, reason)
            counts[item["status"]] = counts.get(item["status"], 0) + 1
            if item["status"] == "favours_home":
                score += weight
            elif item["status"] == "favours_away":
                score -= weight
            rendered.append(item)
        sections.append({"title": title, "items": rendered})
    lean = "home" if score > 0 else "away" if score < 0 else None
    return {
        "event": {
            "id": event["id"],
            "sport": event["sport"],
            "league": event["league"],
            "home": event["home_name"],
            "away": event["away_name"],
            "start_time_utc": event["start_time_utc"],
        },
        "sections": sections,
        "summary": counts,
        "lean": lean,
        "score": score,
        "note": "Directional signals only. No prices, no picks, no advice.",
    }


def summarize(data: dict | None) -> dict:
    if not data:
        return {"available": False}
    flags = [
        f"{item['label']}: {item['detail']}"
        for section in data["sections"]
        for item in section["items"]
        if item["status"] in ("favours_home", "favours_away")
    ]
    return {
        "available": True,
        "lean": data["lean"],
        "score": data["score"],
        "signals": flags,
        "unavailable_count": data["summary"]["unavailable"],
        "note": data["note"],
    }


def summary(conn, event_id: str, selection: str | None = None) -> dict:
    return summarize(build(conn, event_id, selection))
