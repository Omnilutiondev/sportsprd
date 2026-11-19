from __future__ import annotations

import json
import re
from datetime import timedelta

from . import redact
from .common import court_speed as _court_speed
from .common import event as _event
from .common import fact as _fact
from .common import parse_iso as _parse
from .common import venue_keys as _venue_keys
from .common import venue_matches as _venue_matches

CHECKLISTS = {
    "hockey": [
        {
            "title": "Goaltender & roster integrity",
            "items": [
                ("goalie_starter", "Starting goalie confirmation"),
                ("goalie_history", "Starting goalie vs this opponent"),
                ("top_line", "Top line and power-play quarterback active"),
            ],
        },
        {
            "title": "Situational & schedule fatigue",
            "items": [
                ("b2b", "Back-to-back filter"),
                ("road_3in4", "Third road game in four nights"),
                ("look_ahead", "Look-ahead spot before a high-stakes game"),
            ],
        },
        {
            "title": "Stylistic & special teams matchup",
            "items": [
                ("pp_pk", "Power play vs penalty kill asymmetry"),
                ("pace_sog", "Corsi and shots-on-goal compatibility"),
                ("xg", "Five-on-five expected-goals margin"),
            ],
        },
    ],
    "tennis": [
        {
            "title": "Surface & environmental specialization",
            "items": [
                ("surface_winrate", "Surface win-rate differential"),
                ("surface_elo", "Surface-specific Elo gap"),
                ("court_speed", "Court-speed adaptability"),
            ],
        },
        {
            "title": "Tactical & technical matchup mechanics",
            "items": [
                ("server_returner", "Dominant server vs elite returner"),
                ("handedness", "Left-hander / right-hander variance"),
                ("unforced_errors", "Unforced-error and rally-length stability"),
            ],
        },
        {
            "title": "Physical & psychological anchoring",
            "items": [
                ("defending_points", "Defending ranking points at this tournament"),
                ("match_fatigue", "Match duration and fatigue carryover"),
                ("h2h", "Historic head-to-head mental block"),
            ],
        },
    ],
    "volleyball": [
        {
            "title": "Roster mechanics & core distribution",
            "items": [
                ("setter", "Starting setter availability"),
                ("libero", "Libero and back-row digs"),
                ("height_block", "Block and height profile at the net"),
            ],
        },
        {
            "title": "Team metrics & rotational trends",
            "items": [
                ("serve_error", "Serve pressure (aces per set)"),
                ("transition", "Attack and opponent-hitting efficiency"),
                ("home_away", "Home and away performance splits"),
            ],
        },
    ],
    "esports": [
        {
            "title": "Draft & veto phase advantage",
            "items": [
                ("perma_ban", "Hero ban tendencies"),
                ("map_winrate", "Recent series win-rate symmetry"),
                ("side_selection", "Radiant/Dire side win disparity"),
            ],
        },
        {
            "title": "Tactical & meta synergy",
            "items": [
                ("patch_fit", "Current patch fit"),
                ("early_objectives", "Early-game objective priority"),
                ("economy", "Economy round management"),
            ],
        },
        {
            "title": "Operational environment",
            "items": [
                ("lineup_stability", "Roster continuity"),
                ("ping", "Ping and network stability"),
                ("lan_online", "LAN vs online historic profile"),
            ],
        },
    ],
}

UNAVAILABLE = {
    "goalie_starter": "No starting-lineup source for this league; DailyFaceoff covers the NHL only.",
    "goalie_history": "Goalie split statistics are not ingested.",
    "top_line": "Line combinations are not ingested for this league.",
    "look_ahead": "Future schedule stakes are modelled for the NHL only.",
    "pp_pk": "NHL team statistics are unavailable for this event.",
    "pace_sog": "NHL shot-volume statistics are unavailable for this event.",
    "xg": "Expected-goals data is unavailable for this event.",
    "surface_winrate": "Surface is not known for this fixture.",
    "surface_elo": "Surface is not known for this fixture.",
    "court_speed": "The Tennis Abstract court-speed report does not list this venue.",
    "server_returner": "Serve and return statistics are unavailable for one or both players.",
    "handedness": "Player handedness is not available for one or both players.",
    "unforced_errors": "Rally and error statistics are not ingested.",
    "defending_points": "Tournament points defended are not modelled.",
    "setter": "NCAA individual setter statistics are missing for one or both teams.",
    "libero": "NCAA individual dig statistics are missing for one or both teams.",
    "height_block": "Block and height data are missing for one or both teams.",
    "serve_error": "Serve statistics are missing for one or both teams.",
    "transition": "Kills and opponent-hitting statistics are missing for one or both teams.",
    "perma_ban": "OpenDota draft data is missing for one or both teams.",
    "map_winrate": "OpenDota recent-match data is missing for one or both teams.",
    "side_selection": "OpenDota side data is missing for one or both teams.",
    "patch_fit": "OpenDota patch data is missing for one or both teams.",
    "early_objectives": "OpenDota objective data is missing for one or both teams.",
    "economy": "OpenDota economy data is missing for one or both teams.",
    "lineup_stability": "OpenDota roster data is missing for one or both teams.",
    "ping": "Server location and player latency are not ingested.",
    "lan_online": "LAN and online results are not distinguished.",
}


def _last_played(conn, event) -> dict[str, int | None]:
    out = {}
    for side in ("home_team_id", "away_team_id"):
        row = conn.execute(
            "SELECT MAX(start_time_utc) AS ts FROM events WHERE sport = ? AND is_final = 1 "
            "AND start_time_utc < ? AND (home_team_id = ? OR away_team_id = ?)",
            (event["sport"], event["start_time_utc"], event[side], event[side]),
        ).fetchone()
        if not row or not row["ts"]:
            out[side] = None
        else:
            out[side] = (_parse(event["start_time_utc"]).date() - _parse(row["ts"]).date()).days
    return out


def _h2h(conn, event) -> tuple[int, int]:
    rows = conn.execute(
        "SELECT home_team_id, home_score, away_score FROM events WHERE sport = ? AND is_final = 1 "
        "AND start_time_utc < ? AND ((home_team_id = ? AND away_team_id = ?) OR (home_team_id = ? AND away_team_id = ?))",
        (
            event["sport"],
            event["start_time_utc"],
            event["home_team_id"],
            event["away_team_id"],
            event["away_team_id"],
            event["home_team_id"],
        ),
    ).fetchall()
    home_wins = away_wins = 0
    for row in rows:
        if row["home_score"] is None or row["away_score"] is None:
            continue
        home_team_won = row["home_score"] > row["away_score"]
        if row["home_team_id"] == event["home_team_id"]:
            home_wins += 1 if home_team_won else 0
            away_wins += 0 if home_team_won else 1
        else:
            home_wins += 0 if home_team_won else 1
            away_wins += 1 if home_team_won else 0
    return home_wins, away_wins


def _home_away_splits(conn, event) -> dict[str, dict]:
    out = {}
    for side, team_id, venue in (
        ("home", event["home_team_id"], "home"),
        ("away", event["away_team_id"], "away"),
    ):
        column = "home_team_id" if venue == "home" else "away_team_id"
        rows = conn.execute(
            f"SELECT home_score, away_score FROM events WHERE sport = ? AND is_final = 1 "
            f"AND start_time_utc < ? AND {column} = ?",
            (event["sport"], event["start_time_utc"], team_id),
        ).fetchall()
        wins = 0
        scored = 0
        for row in rows:
            if row["home_score"] is None or row["away_score"] is None:
                continue
            scored += 1
            won = row["home_score"] > row["away_score"]
            wins += 1 if (won == (venue == "home")) else 0
        out[side] = {"games": scored, "wins": wins, "rate": round(wins / scored, 3) if scored else None}
    return out


def _surface_for(conn, event) -> str | None:
    if event["surface"]:
        return event["surface"]
    keys = _venue_keys(event["venue"])
    if not keys:
        return None
    rows = conn.execute(
        "SELECT DISTINCT venue, surface FROM events WHERE sport = 'tennis' AND surface IS NOT NULL AND venue IS NOT NULL"
    ).fetchall()
    for row in rows:
        if _venue_matches(row["venue"], keys):
            return row["surface"]
    return None




def _surface_record(conn, team_id: str, surface: str, before: str) -> dict:
    since = (_parse(before).date() - timedelta(days=730)).isoformat()
    rows = conn.execute(
        "SELECT home_team_id, home_score, away_score FROM events WHERE sport = 'tennis' AND is_final = 1 "
        "AND surface = ? AND start_time_utc < ? AND start_time_utc >= ? AND (home_team_id = ? OR away_team_id = ?)",
        (surface, before, since, team_id, team_id),
    ).fetchall()
    wins = 0
    scored = 0
    for row in rows:
        if row["home_score"] is None or row["away_score"] is None:
            continue
        scored += 1
        home_won = row["home_score"] > row["away_score"]
        wins += 1 if (home_won == (row["home_team_id"] == team_id)) else 0
    return {"games": scored, "wins": wins, "rate": round(wins / scored, 3) if scored else None}


def _surface_elo(conn, surface: str, before: str) -> dict[str, float]:
    rows = conn.execute(
        "SELECT home_team_id, away_team_id, home_score, away_score FROM events WHERE sport = 'tennis' "
        "AND is_final = 1 AND surface = ? AND start_time_utc < ? AND home_score IS NOT NULL AND away_score IS NOT NULL "
        "ORDER BY start_time_utc",
        (surface, before),
    ).fetchall()
    ratings: dict[str, float] = {}
    k = 32.0
    for row in rows:
        home = row["home_team_id"]
        away = row["away_team_id"]
        rh = ratings.get(home, 1500.0)
        ra = ratings.get(away, 1500.0)
        expected = 1.0 / (1.0 + 10 ** (-((rh - ra) / 400.0)))
        home_won = 1.0 if row["home_score"] > row["away_score"] else 0.0
        ratings[home] = rh + k * (home_won - expected)
        ratings[away] = ra - k * (home_won - expected)
    return ratings


def _hands(conn, event) -> dict[str, str | None]:
    rows = conn.execute(
        "SELECT id, hand FROM teams WHERE id IN (?, ?)",
        (event["home_team_id"], event["away_team_id"]),
    ).fetchall()
    out = {event["home_team_id"]: None, event["away_team_id"]: None}
    for row in rows:
        out[row["id"]] = row["hand"]
    return out


def _record_vs_lefties(conn, team_id: str, before: str) -> dict:
    rows = conn.execute(
        "SELECT e.home_team_id, e.home_score, e.away_score, th.hand AS home_hand, ta.hand AS away_hand "
        "FROM events e LEFT JOIN teams th ON th.id = e.home_team_id LEFT JOIN teams ta ON ta.id = e.away_team_id "
        "WHERE e.sport = 'tennis' AND e.is_final = 1 AND e.start_time_utc < ? "
        "AND (e.home_team_id = ? OR e.away_team_id = ?)",
        (before, team_id, team_id),
    ).fetchall()
    wins = games = 0
    for row in rows:
        is_home = row["home_team_id"] == team_id
        opp_hand = row["away_hand"] if is_home else row["home_hand"]
        if opp_hand != "L" or row["home_score"] is None or row["away_score"] is None:
            continue
        games += 1
        home_won = row["home_score"] > row["away_score"]
        wins += 1 if (home_won == is_home) else 0
    return {"games": games, "wins": wins, "rate": round(wins / games, 3) if games else None}


def _tennis_serve_stats(conn, team_id: str, before: str) -> dict | None:
    rows = conn.execute(
        "SELECT s.aces, s.double_faults, s.serve_points, s.first_won, s.second_won, s.bp_saved, s.bp_faced "
        "FROM tennis_match_stats s JOIN events e ON e.id = s.event_id "
        "WHERE s.player_id = ? AND e.is_final = 1 AND e.start_time_utc < ? "
        "ORDER BY e.start_time_utc DESC LIMIT 10",
        (team_id, before),
    ).fetchall()
    if not rows:
        return None
    serve_points = sum(r["serve_points"] or 0 for r in rows)
    if serve_points <= 0:
        return None
    serve_won = sum((r["first_won"] or 0) + (r["second_won"] or 0) for r in rows)
    aces = sum(r["aces"] or 0 for r in rows)
    double_faults = sum(r["double_faults"] or 0 for r in rows)
    bp_saved = sum(r["bp_saved"] or 0 for r in rows)
    bp_faced = sum(r["bp_faced"] or 0 for r in rows)
    return {
        "matches": len(rows),
        "serve_won": serve_won / serve_points,
        "ace_rate": aces / serve_points,
        "df_rate": double_faults / serve_points,
        "bp_save": (bp_saved / bp_faced) if bp_faced else None,
    }


def _tennis_return_stats(conn, team_id: str, before: str) -> dict | None:
    rows = conn.execute(
        "SELECT opp.serve_points, opp.first_won, opp.second_won "
        "FROM tennis_match_stats own JOIN events e ON e.id = own.event_id "
        "JOIN tennis_match_stats opp ON opp.event_id = own.event_id AND opp.player_id != own.player_id "
        "WHERE own.player_id = ? AND e.is_final = 1 AND e.start_time_utc < ? "
        "ORDER BY e.start_time_utc DESC LIMIT 10",
        (team_id, before),
    ).fetchall()
    if not rows:
        return None
    points = sum(r["serve_points"] or 0 for r in rows)
    if points <= 0:
        return None
    won_by_opponent = sum((r["first_won"] or 0) + (r["second_won"] or 0) for r in rows)
    return {"matches": len(rows), "return_won": (points - won_by_opponent) / points}


def _last_match(conn, event, team_id: str) -> dict | None:
    row = conn.execute(
        "SELECT start_time_utc, duration_minutes FROM events WHERE sport = ? AND is_final = 1 "
        "AND start_time_utc < ? AND (home_team_id = ? OR away_team_id = ?) ORDER BY start_time_utc DESC LIMIT 1",
        (event["sport"], event["start_time_utc"], team_id, team_id),
    ).fetchone()
    if not row:
        return None
    days = (_parse(event["start_time_utc"]).date() - _parse(row["start_time_utc"]).date()).days
    return {"days": days, "duration": row["duration_minutes"]}


def _nhl_stats(conn) -> dict:
    row = conn.execute("SELECT value_json FROM board_facts WHERE key = 'nhl_team_stats'").fetchone()
    if not row:
        return {}
    try:
        return (json.loads(row["value_json"]) or {}).get("teams") or {}
    except (TypeError, ValueError):
        return {}


def _mp_team(conn, event, side: str) -> dict | None:
    teams = _fact(conn, "moneypuck_team_stats").get("teams") or {}
    team_id = event[f"{side}_team_id"]
    row = conn.execute("SELECT abbreviation FROM teams WHERE id = ?", (team_id,)).fetchone()
    if not row or not row["abbreviation"]:
        return None
    return teams.get(row["abbreviation"])


def _mp_goalie(conn, event, side: str) -> dict | None:
    goalies = _fact(conn, "moneypuck_goalie_stats").get("goalies") or {}
    team_id = event[f"{side}_team_id"]
    row = conn.execute("SELECT abbreviation FROM teams WHERE id = ?", (team_id,)).fetchone()
    if not row or not row["abbreviation"]:
        return None
    return goalies.get(row["abbreviation"])


def _df_goalies(conn, event) -> dict | None:
    games = _fact(conn, "dailyfaceoff_goalies").get("games") or []
    day = _parse(event["start_time_utc"]).date().isoformat()
    for game in games:
        if (game.get("date_gmt") or "")[:10] != day:
            continue
        if game.get("home") == event["home_abbrev"] and game.get("away") == event["away_abbrev"]:
            return game
    return None


def _df_lines(conn, event) -> tuple[dict, dict] | None:
    teams = _fact(conn, "dailyfaceoff_lines").get("teams") or {}
    home = teams.get(event["home_abbrev"])
    away = teams.get(event["away_abbrev"])
    if not home or not away:
        return None
    return home, away


def _goalie_line(goalie: dict) -> str:
    record = None
    if all(goalie.get(key) is not None for key in ("wins", "losses", "ot_losses")):
        record = f"{goalie['wins']}-{goalie['losses']}-{goalie['ot_losses']}"
    stats = [
        part
        for part in (
            record,
            f"{goalie['save_pct']} SV%" if goalie.get("save_pct") else None,
            f"{goalie['gaa']} GAA" if goalie.get("gaa") else None,
        )
        if part
    ]
    return f"{goalie['name']} ({', '.join(stats)})" if stats else (goalie.get("name") or "")


def _ncaa_team(conn, event, side: str) -> dict | None:
    teams = _fact(conn, "ncaa_volleyball_stats").get("teams") or {}
    name = event[f"{side}_name"] or ""
    key = re.sub(r"[^a-z0-9]", "", name.lower())
    if key in teams:
        return teams[key]
    matches = [
        (candidate, row)
        for candidate, row in teams.items()
        if len(candidate) > 3 and (candidate in key or key in candidate)
    ]
    if matches:
        return max(matches, key=lambda pair: len(pair[0]))[1]
    return None


def _ncaa_player(conn, event, side: str, slot: str) -> dict | None:
    teams = _fact(conn, "ncaa_volleyball_players").get("teams") or {}
    name = event[f"{side}_name"] or ""
    key = re.sub(r"[^a-z0-9]", "", name.lower())
    row = teams.get(key)
    if row is None:
        matches = [
            (candidate, value)
            for candidate, value in teams.items()
            if len(candidate) > 3 and (candidate in key or key in candidate)
        ]
        if matches:
            row = max(matches, key=lambda pair: len(pair[0]))[1]
    return (row or {}).get(slot)


def _height_label(player: dict | None) -> str | None:
    inches = (player or {}).get("height_in")
    if not inches:
        return None
    return f"{inches // 12}-{inches % 12}"


def _opendota(conn, event, side: str) -> dict | None:
    profiles = _fact(conn, "opendota_profiles").get("profiles") or {}
    return profiles.get(event[f"{side}_team_id"])


def _check(conn, event, item_id: str, selection: str | None) -> tuple[str, str, str | None] | None:
    sport = event["sport"]
    favourite = selection if selection in ("home", "away") else "home"

    if item_id in ("b2b", "road_3in4"):
        rest = _last_played(conn, event)
        home_days, away_days = rest["home_team_id"], rest["away_team_id"]
        if item_id == "b2b":
            home_b2b = home_days == 1
            away_b2b = away_days == 1
            flags = []
            if home_b2b:
                flags.append(f"{event['home_name']} played yesterday")
            if away_b2b:
                flags.append(f"{event['away_name']} played yesterday")
            if flags:
                lean = "away" if home_b2b and not away_b2b else "home" if away_b2b and not home_b2b else None
                return "flag", "; ".join(flags), lean
            if home_days is None or away_days is None:
                return "unavailable", "No prior game in the dataset for at least one side.", None
            return "clear", f"Rest: {event['home_name']} {home_days}d, {event['away_name']} {away_days}d.", None
        start = _parse(event["start_time_utc"]).date()
        away_rows = conn.execute(
            "SELECT start_time_utc FROM events WHERE sport = ? AND is_final = 1 AND start_time_utc < ? "
            "AND away_team_id = ? AND start_time_utc >= ?",
            (sport, event["start_time_utc"], event["away_team_id"], (start - timedelta(days=4)).isoformat()),
        ).fetchall()
        recent = [r for r in away_rows if 0 <= (start - _parse(r["start_time_utc"]).date()).days <= 3]
        if len(recent) >= 2:
            return "flag", f"{event['away_name']} is on the third road game in four nights.", "home"
        return "clear", f"{event['away_name']} has {len(recent)} road game(s) in the previous three days.", None

    if item_id in ("pp_pk", "pace_sog"):
        stats = _nhl_stats(conn)
        home_stats = stats.get(event["home_team_id"])
        away_stats = stats.get(event["away_team_id"])
        if not home_stats or not away_stats:
            return None
        fav_stats, dog_stats = (home_stats, away_stats) if favourite == "home" else (away_stats, home_stats)
        fav_name = event["home_name"] if favourite == "home" else event["away_name"]
        dog_name = event["away_name"] if favourite == "home" else event["home_name"]
        if item_id == "pp_pk":
            detail = (
                f"{fav_name} power play {fav_stats['power_play_pct']:.1%} "
                f"(rank {fav_stats['power_play_rank']}) vs {dog_name} penalty kill "
                f"{dog_stats['penalty_kill_pct']:.1%} (rank {dog_stats['penalty_kill_rank']})."
            )
            if fav_stats["power_play_rank"] <= 5 and dog_stats["penalty_kill_rank"] >= 28:
                return "flag", detail + " Top-five power play against a bottom-five penalty kill.", favourite
            return "clear", detail, None
        detail = (
            f"{fav_name} {fav_stats['shots_for_pg']:.1f} shots per game "
            f"(rank {fav_stats['shots_for_rank']}) vs {dog_name} allowing "
            f"{dog_stats['shots_against_pg']:.1f} (rank {dog_stats['shots_against_rank']})."
        )
        if fav_stats["shots_for_pg"] >= 30 and dog_stats["shots_against_pg"] >= 32:
            return "flag", detail + " High shot volume against a team that concedes a lot of shots.", favourite
        return "clear", detail, None

    if item_id == "xg":
        home = _mp_team(conn, event, "home")
        away = _mp_team(conn, event, "away")
        if not home or not away or home.get("xgoals_pct") is None or away.get("xgoals_pct") is None:
            return None
        home_pct, away_pct = home["xgoals_pct"], away["xgoals_pct"]
        detail = f"Five-on-five xG%: {event['home_name']} {home_pct:.1%}, {event['away_name']} {away_pct:.1%}."
        fav_pct = home_pct if favourite == "home" else away_pct
        dog_pct = away_pct if favourite == "home" else home_pct
        lean = favourite if fav_pct - dog_pct >= 0.06 else ("away" if favourite == "home" else "home") if dog_pct - fav_pct >= 0.06 else None
        if fav_pct >= 0.55 and dog_pct <= 0.45:
            return "flag", detail + " The favourite controls even-strength expected goals.", favourite
        return "clear", detail, lean

    if item_id == "goalie_starter":
        starters = _df_goalies(conn, event)
        if starters:
            home_goalie = starters.get("home_goalie") or {}
            away_goalie = starters.get("away_goalie") or {}
            if home_goalie.get("name") and away_goalie.get("name"):
                return (
                    "clear",
                    f"Projected starters: {event['home_name']} {_goalie_line(home_goalie)}; "
                    f"{event['away_name']} {_goalie_line(away_goalie)}.",
                    None,
                )
        lines = _df_lines(conn, event)
        if lines:
            home_line, away_line = lines
            home_name = ((home_line.get("goalies") or [{}])[0] or {}).get("name")
            away_name = ((away_line.get("goalies") or [{}])[0] or {}).get("name")
            if home_name and away_name:
                updated = home_line.get("updated_at") or away_line.get("updated_at") or ""
                suffix = f" (team line pages updated {updated[:10]})" if updated else ""
                return (
                    "clear",
                    f"Projected starters: {event['home_name']} {home_name}; "
                    f"{event['away_name']} {away_name}{suffix}.",
                    None,
                )
        home = _mp_goalie(conn, event, "home")
        away = _mp_goalie(conn, event, "away")
        if not home or not away:
            return None
        return (
            "unavailable",
            "No confirmed starter. Primary goalies: "
            f"{event['home_name']} {home['name']} (GSAE {home['gsae']:+.1f}, {home['games_played']:.0f} appearances); "
            f"{event['away_name']} {away['name']} (GSAE {away['gsae']:+.1f}, {away['games_played']:.0f} appearances).",
            None,
        )

    if item_id == "top_line":
        lines = _df_lines(conn, event)
        if not lines:
            return None
        home_line, away_line = lines
        if not home_line.get("forward1") or not away_line.get("forward1"):
            return None
        parts = []
        concerns = []
        for side, lineup in (("home", home_line), ("away", away_line)):
            names = [player["name"] for player in lineup["forward1"] if player.get("name")]
            parts.append(f"{event[f'{side}_name']} {'-'.join(names)}")
            seen = set()
            for player in (lineup.get("forward1") or []) + (lineup.get("pp1") or []):
                name = player.get("name")
                if not name or name in seen:
                    continue
                seen.add(name)
                if player.get("injury") or player.get("gtd"):
                    state = player.get("injury") or "game-time decision"
                    concerns.append((side, f"{name} ({state})"))
        detail = "Top lines: " + "; ".join(parts) + "."
        if concerns:
            detail += " Availability concern: " + "; ".join(text for _, text in concerns)
            detail += "."
            sides = {side for side, _ in concerns}
            lean = None if len(sides) == 2 else ("away" if "home" in sides else "home")
            return "flag", detail, lean
        return "clear", detail, None

    if item_id == "look_ahead":
        stats = _nhl_stats(conn)
        parts = []
        flagged_home = flagged_away = False
        for side, team_id, label in (
            ("home", event["home_team_id"], event["home_name"]),
            ("away", event["away_team_id"], event["away_name"]),
        ):
            nxt = conn.execute(
                "SELECT start_time_utc, home_team_id, away_team_id FROM events WHERE sport = ? AND start_time_utc > ? "
                "AND (home_team_id = ? OR away_team_id = ?) ORDER BY start_time_utc LIMIT 1",
                (event["sport"], event["start_time_utc"], team_id, team_id),
            ).fetchone()
            if not nxt:
                parts.append(f"{label} has no further game in the dataset")
                continue
            days = (_parse(nxt["start_time_utc"]).date() - _parse(event["start_time_utc"]).date()).days
            opponent = nxt["away_team_id"] if nxt["home_team_id"] == team_id else nxt["home_team_id"]
            opponent_stats = stats.get(opponent)
            if days <= 3 and opponent_stats and opponent_stats.get("point_pct_rank", 99) <= 5:
                if side == "home":
                    flagged_home = True
                else:
                    flagged_away = True
                parts.append(f"{label} plays a top-five team in {days}d")
            else:
                parts.append(f"{label} next plays in {days}d")
        if len(parts) < 2:
            return "unavailable", "The next game is missing for one or both teams.", None
        detail = "; ".join(parts) + "."
        lean = "away" if flagged_home and not flagged_away else "home" if flagged_away and not flagged_home else None
        if flagged_home or flagged_away:
            return "flag", detail + " Possible look-ahead spot.", lean
        if not (stats.get(event["home_team_id"]) or stats.get(event["away_team_id"])):
            return "unavailable", detail + " Standings are unavailable for these teams, so stakes cannot be assessed.", None
        return "clear", detail, None

    if item_id == "match_fatigue":
        last = {
            "home": _last_match(conn, event, event["home_team_id"]),
            "away": _last_match(conn, event, event["away_team_id"]),
        }
        stale = [
            (event[f"{side}_name"], last[side]["days"])
            for side in ("home", "away")
            if last[side] and last[side]["days"] > 45
        ]
        if stale:
            detail = "; ".join(f"{name} last match {days}d before this fixture" for name, days in stale)
            return "unavailable", f"No recent match in the dataset ({detail}); fatigue cannot be assessed.", None
        parts = []
        tired_home = tired_away = False
        for side, label in (("home", event["home_name"]), ("away", event["away_name"])):
            info = last[side]
            if not info:
                continue
            duration = info["duration"]
            parts.append(f"{label} {info['days']}d rest" + (f" after {duration} min" if duration is not None else ""))
            if info["days"] < 2 or (info["days"] <= 3 and duration is not None and duration >= 150):
                if side == "home":
                    tired_home = True
                else:
                    tired_away = True
        if not parts:
            return "unavailable", "No prior match in the dataset for either side.", None
        if len(parts) < 2:
            return "unavailable", "A prior match is missing for one side.", None
        detail = "Last match: " + ", ".join(parts) + "."
        lean = "away" if tired_home and not tired_away else "home" if tired_away and not tired_home else None
        if tired_home or tired_away:
            return "flag", detail + " Short turnaround or a long previous match.", lean
        return "clear", detail, None

    if item_id == "court_speed":
        speed = _court_speed(conn, event["venue"])
        if not speed:
            return None
        label = "fast" if speed["speed"] >= 1.1 else "slow" if speed["speed"] <= 0.9 else "average"
        return (
            "clear",
            f"{speed['tournament']} rates {speed['speed']:.2f} on the ace-based court-speed scale "
            f"({label}; 1.00 is tour average).",
            None,
        )

    if item_id in ("surface_winrate", "surface_elo"):
        surface = _surface_for(conn, event)
        if not surface:
            return None
        home = _surface_record(conn, event["home_team_id"], surface, event["start_time_utc"])
        away = _surface_record(conn, event["away_team_id"], surface, event["start_time_utc"])
        fav = home if favourite == "home" else away
        dog = away if favourite == "home" else home
        fav_name = event["home_name"] if favourite == "home" else event["away_name"]
        dog_name = event["away_name"] if favourite == "home" else event["home_name"]
        if item_id == "surface_winrate":
            def fmt(row):
                return f"{row['wins']}-{row['games'] - row['wins']}" + (f" ({row['rate']:.0%})" if row["rate"] is not None else "")
            detail = f"{surface} (last 24 months): {fav_name} {fmt(fav)}, {dog_name} {fmt(dog)}."
            lean = None
            if fav["games"] >= 10 and dog["games"] >= 10 and fav["rate"] is not None and dog["rate"] is not None:
                if fav["rate"] - dog["rate"] >= 0.08:
                    lean = favourite
                elif dog["rate"] - fav["rate"] >= 0.08:
                    lean = "away" if favourite == "home" else "home"
            if fav["games"] >= 10 and fav["rate"] is not None and fav["rate"] < 0.45:
                return "flag", detail + " The favourite has a losing record on this surface.", lean
            return "clear", detail, lean
        ratings = _surface_elo(conn, surface, event["start_time_utc"])
        fav_id = event["home_team_id"] if favourite == "home" else event["away_team_id"]
        dog_id = event["away_team_id"] if favourite == "home" else event["home_team_id"]
        if fav_id not in ratings and dog_id not in ratings:
            return "unavailable", f"No {surface} Elo history for either player.", None
        fav_elo = ratings.get(fav_id, 1500.0)
        dog_elo = ratings.get(dog_id, 1500.0)
        detail = f"{surface} Elo: {fav_name} {fav_elo:.0f}, {dog_name} {dog_elo:.0f}."
        if dog_elo > fav_elo + 50:
            return "flag", detail + " The underdog rates higher on this surface.", "away" if favourite == "home" else "home"
        if fav_elo > dog_elo + 50:
            return "clear", detail, favourite
        return "clear", detail, None

    if item_id == "server_returner":
        serve = {
            "home": _tennis_serve_stats(conn, event["home_team_id"], event["start_time_utc"]),
            "away": _tennis_serve_stats(conn, event["away_team_id"], event["start_time_utc"]),
        }
        returns = {
            "home": _tennis_return_stats(conn, event["home_team_id"], event["start_time_utc"]),
            "away": _tennis_return_stats(conn, event["away_team_id"], event["start_time_utc"]),
        }
        if not all(serve.values()) or not all(returns.values()):
            return None
        home = f"{event['home_name']}: serve {serve['home']['serve_won']:.1%}, return {returns['home']['return_won']:.1%}"
        away = f"{event['away_name']}: serve {serve['away']['serve_won']:.1%}, return {returns['away']['return_won']:.1%}"
        detail = f"Last 10 matches — {home}; {away}."
        home_score = serve["home"]["serve_won"] + returns["home"]["return_won"]
        away_score = serve["away"]["serve_won"] + returns["away"]["return_won"]
        if home_score - away_score >= 0.06:
            return "clear", detail, "home"
        if away_score - home_score >= 0.06:
            return "clear", detail, "away"
        return "clear", detail, None

    if item_id == "handedness":
        hands = _hands(conn, event)
        home_hand = hands.get(event["home_team_id"])
        away_hand = hands.get(event["away_team_id"])
        if not home_hand or not away_hand:
            return None
        if home_hand == away_hand:
            label = "left-handed" if home_hand == "L" else "right-handed"
            return "clear", f"Both players are {label}.", None
        left_side = "home" if home_hand == "L" else "away"
        left_name = event["home_name"] if left_side == "home" else event["away_name"]
        right_name = event["away_name"] if left_side == "home" else event["home_name"]
        right_id = event["away_team_id"] if left_side == "home" else event["home_team_id"]
        record = _record_vs_lefties(conn, right_id, event["start_time_utc"])
        detail = f"{left_name} is left-handed. {right_name} vs left-handers: {record['wins']}-{record['games'] - record['wins']}"
        if record["rate"] is not None:
            detail += f" ({record['rate']:.0%})"
        detail += "."
        if record["games"] >= 10 and record["rate"] is not None and record["rate"] < 0.45:
            return "flag", detail + " The right-hander has a poor record against left-handers.", left_side
        return "clear", detail, None

    if item_id == "defending_points":
        keys = _venue_keys(event["venue"])
        if not keys:
            return None
        start = _parse(event["start_time_utc"]).date()
        since = (start - timedelta(days=430)).isoformat()
        until = (start - timedelta(days=300)).isoformat()
        parts = []
        for team_id, label in ((event["home_team_id"], event["home_name"]), (event["away_team_id"], event["away_name"])):
            rows = conn.execute(
                "SELECT home_team_id, home_score, away_score, round, venue FROM events WHERE sport = 'tennis' AND is_final = 1 "
                "AND start_time_utc >= ? AND start_time_utc <= ? AND (home_team_id = ? OR away_team_id = ?)",
                (since, until, team_id, team_id),
            ).fetchall()
            rows = [row for row in rows if _venue_matches(row["venue"], keys)]
            if not rows:
                parts.append(f"{label} did not play this event last year")
                continue
            wins = 0
            champion = False
            for row in rows:
                if row["home_score"] is None or row["away_score"] is None:
                    continue
                home_won = row["home_score"] > row["away_score"]
                won = home_won == (row["home_team_id"] == team_id)
                wins += 1 if won else 0
                if won and (row["round"] or "").upper() == "F":
                    champion = True
            parts.append(f"{label} went {wins}-{len(rows) - wins} here last year" + (" and won the title" if champion else ""))
        return "clear", "; ".join(parts) + ".", None

    if item_id == "h2h":
        home_wins, away_wins = _h2h(conn, event)
        if home_wins + away_wins == 0:
            return "clear", "No previous meetings in the dataset.", None
        leader_side = "home" if home_wins > away_wins else "away" if away_wins > home_wins else None
        leader = event["home_name"] if leader_side == "home" else event["away_name"] if leader_side == "away" else None
        detail = f"{event['home_name']} {home_wins}–{away_wins} {event['away_name']} in prior meetings."
        if leader and selection:
            fav_name = event["home_name"] if selection == "home" else event["away_name"]
            if leader != fav_name and max(home_wins, away_wins) >= 3:
                return "flag", detail + f" {leader} leads despite being the model underdog.", leader_side
        lean = leader_side if max(home_wins, away_wins) >= 3 else None
        return "clear", detail, lean

    if item_id == "lineup_stability":
        home = _opendota(conn, event, "home")
        away = _opendota(conn, event, "away")
        if not home or not away:
            return None
        home_stability = home.get("lineup_stability")
        away_stability = away.get("lineup_stability")
        if home_stability is None or away_stability is None:
            return None
        detail = (
            f"Roster continuity over the last {home.get('lineup_matches', 0)}/"
            f"{away.get('lineup_matches', 0)} maps: {event['home_name']} {home_stability:.0%}, "
            f"{event['away_name']} {away_stability:.0%}."
        )
        if home_stability >= 0.8 and away_stability >= 0.8:
            return "clear", detail + " Both sides have settled lineups.", None
        if abs(home_stability - away_stability) >= 0.3:
            lean = "home" if home_stability > away_stability else "away"
            return "flag", detail + " One side has changed its lineups materially more often.", lean
        return "neutral", detail, None

    if item_id == "perma_ban":
        home = _opendota(conn, event, "home")
        away = _opendota(conn, event, "away")
        if not home or not away or not home.get("top_bans") or not away.get("top_bans"):
            return None
        def bans(profile):
            return ", ".join(f"{item['name']} ({item['count']})" for item in profile["top_bans"][:3])
        return (
            "clear",
            f"Most-banned heroes: {event['home_name']} {bans(home)}; {event['away_name']} {bans(away)}.",
            None,
        )

    if item_id == "map_winrate":
        home = _opendota(conn, event, "home")
        away = _opendota(conn, event, "away")
        if not home or not away or home.get("win_rate") is None or away.get("win_rate") is None:
            return None
        detail = (
            f"Recent match win rate: {event['home_name']} {home['win_rate']:.0%} "
            f"({home['wins']}-{home['games'] - home['wins']}), {event['away_name']} "
            f"{away['win_rate']:.0%} ({away['wins']}-{away['games'] - away['wins']})."
        )
        if abs(home["win_rate"] - away["win_rate"]) >= 0.2:
            lean = "home" if home["win_rate"] > away["win_rate"] else "away"
            return "flag", detail + " One side is in clearly better recent form.", lean
        return "clear", detail, None

    if item_id == "side_selection":
        home = _opendota(conn, event, "home")
        away = _opendota(conn, event, "away")
        if not home or not away:
            return None
        if home.get("games", 0) < 2 or away.get("games", 0) < 2:
            return None

        def side_rate(profile, side):
            row = profile[side]
            return f"{row['wins']}-{row['games'] - row['wins']}" if row["games"] else "no sample"

        detail = (
            f"Radiant/Dire records: {event['home_name']} R {side_rate(home, 'radiant')}, "
            f"D {side_rate(home, 'dire')}; {event['away_name']} R {side_rate(away, 'radiant')}, "
            f"D {side_rate(away, 'dire')}."
        )
        return "clear", detail, None

    if item_id == "patch_fit":
        home = _opendota(conn, event, "home")
        away = _opendota(conn, event, "away")
        if not home or not away or not home.get("patch_games") or not away.get("patch_games"):
            return None
        detail = (
            f"Patch {home['patch']} win rate: {event['home_name']} {home['patch_win_rate']:.0%} "
            f"({home['patch_wins']}-{home['patch_games'] - home['patch_wins']}), "
            f"{event['away_name']} {away['patch_win_rate']:.0%} "
            f"({away['patch_wins']}-{away['patch_games'] - away['patch_wins']})."
        )
        delta = home["patch_win_rate"] - away["patch_win_rate"]
        if abs(delta) >= 0.3:
            lean = "home" if delta > 0 else "away"
            return "flag", detail + " One side has adapted to the current patch much better.", lean
        return "clear", detail, None

    if item_id == "early_objectives":
        home = _opendota(conn, event, "home")
        away = _opendota(conn, event, "away")
        if not home or not away:
            return None
        if (
            home.get("first_blood_rate") is None
            or away.get("first_blood_rate") is None
            or home.get("first_tower_rate") is None
            or away.get("first_tower_rate") is None
        ):
            return None
        detail = (
            f"First blood / first tower: {event['home_name']} "
            f"{home['first_blood_rate']:.0%}/{home['first_tower_rate']:.0%}, "
            f"{event['away_name']} {away['first_blood_rate']:.0%}/{away['first_tower_rate']:.0%}."
        )
        home_score = (home["first_blood_rate"] + home["first_tower_rate"]) / 2
        away_score = (away["first_blood_rate"] + away["first_tower_rate"]) / 2
        if abs(home_score - away_score) >= 0.2:
            lean = "home" if home_score > away_score else "away"
            return "flag", detail + " One side controls the opening objectives more often.", lean
        return "clear", detail, None

    if item_id == "economy":
        home = _opendota(conn, event, "home")
        away = _opendota(conn, event, "away")
        if not home or not away or home.get("avg_gold_lead_10") is None or away.get("avg_gold_lead_10") is None:
            return None
        detail = (
            f"Average 10-minute gold lead: {event['home_name']} "
            f"{home['avg_gold_lead_10']:+.0f}, {event['away_name']} {away['avg_gold_lead_10']:+.0f}."
        )
        delta = home["avg_gold_lead_10"] - away["avg_gold_lead_10"]
        if abs(delta) >= 1500:
            lean = "home" if delta > 0 else "away"
            return "flag", detail + " One side builds a much larger early economy.", lean
        return "clear", detail, None

    if item_id in ("setter", "libero"):
        slot = "setter" if item_id == "setter" else "libero"
        home = _ncaa_player(conn, event, "home", slot)
        away = _ncaa_player(conn, event, "away", slot)
        if home and away:
            home_rate, away_rate = home["value"], away["value"]
            label = "Assists per set" if slot == "setter" else "Digs per set"
            detail = (
                f"{label}: {event['home_name']} {home['name']} {home_rate:.2f}, "
                f"{event['away_name']} {away['name']} {away_rate:.2f}."
            )
        else:
            home_team = _ncaa_team(conn, event, "home")
            away_team = _ncaa_team(conn, event, "away")
            field = "assists_per_set" if slot == "setter" else "digs_per_set"
            if not home_team or not away_team:
                return None
            home_rate = home_team.get(field)
            away_rate = away_team.get(field)
            if home_rate is None or away_rate is None:
                return None
            detail = (
                f"Team {field.replace('_', ' ')}: {event['home_name']} {home_rate:.2f}, "
                f"{event['away_name']} {away_rate:.2f}. Individual leader not in the published top 30."
            )
            if slot == "libero":
                detail = f"Team digs per set (libero proxy): {event['home_name']} {home_rate:.2f}, "
                detail += f"{event['away_name']} {away_rate:.2f}. Individual leader not in the published top 30."
        floor = 8.0 if slot == "setter" else 3.0
        gap = 2.0 if slot == "setter" else 1.0
        if min(home_rate, away_rate) < floor or abs(home_rate - away_rate) >= gap:
            lean = "home" if home_rate > away_rate else "away"
            return "flag", detail + " One side is clearly stronger at this role.", lean
        return "clear", detail, None

    if item_id == "transition":
        home = _ncaa_team(conn, event, "home")
        away = _ncaa_team(conn, event, "away")
        if not home or not away:
            return None
        home_kills = home.get("kills_per_set")
        away_kills = away.get("kills_per_set")
        home_opp = home.get("opp_hitting_pct")
        away_opp = away.get("opp_hitting_pct")
        if home_kills is None or away_kills is None or home_opp is None or away_opp is None:
            return None
        detail = (
            f"Kills per set: {event['home_name']} {home_kills:.2f}, {event['away_name']} {away_kills:.2f}. "
            f"Opponent hitting: {event['home_name']} {home_opp:.3f}, {event['away_name']} {away_opp:.3f}."
        )
        home_score = home_kills - home_opp * 20
        away_score = away_kills - away_opp * 20
        if abs(home_score - away_score) >= 1.0:
            lean = "home" if home_score > away_score else "away"
            return "flag", detail + " One side converts and defends at a clearly better rate.", lean
        return "clear", detail, None

    if item_id in ("serve_error", "height_block"):
        home = _ncaa_team(conn, event, "home")
        away = _ncaa_team(conn, event, "away")
        if not home or not away:
            return None
        if item_id == "serve_error":
            home_rate = home.get("aces_per_set")
            away_rate = away.get("aces_per_set")
            if home_rate is None or away_rate is None:
                return None
            detail = (
                f"Aces per set: {event['home_name']} {home_rate:.2f}, "
                f"{event['away_name']} {away_rate:.2f}. Service errors are not in this feed."
            )
            if abs(home_rate - away_rate) >= 0.4:
                lean = "home" if home_rate > away_rate else "away"
                return "flag", detail + " One side serves at a clearly higher ace rate.", lean
            return "clear", detail, None
        home_rate = home.get("blocks_per_set")
        away_rate = away.get("blocks_per_set")
        if home_rate is None or away_rate is None:
            return None
        home_height = _height_label(_ncaa_player(conn, event, "home", "blocker"))
        away_height = _height_label(_ncaa_player(conn, event, "away", "blocker"))
        height_detail = " Heights are not published for both lead blockers."
        if home_height and away_height:
            height_detail = f" Lead blockers listed at {home_height} and {away_height}."
        detail = (
            f"Blocks per set: {event['home_name']} {home_rate:.2f}, "
            f"{event['away_name']} {away_rate:.2f}.{height_detail}"
        )
        if abs(home_rate - away_rate) >= 0.5:
            lean = "home" if home_rate > away_rate else "away"
            return "flag", detail + " Clear block disparity at the net.", lean
        return "clear", detail, None

    if item_id == "home_away":
        splits = _home_away_splits(conn, event)
        away_rate = splits["away"]["rate"]
        home_rate = splits["home"]["rate"]
        detail = (
            f"{event['home_name']} home {splits['home']['wins']}-{splits['home']['games'] - splits['home']['wins']}; "
            f"{event['away_name']} away {splits['away']['wins']}-{splits['away']['games'] - splits['away']['wins']}."
        )
        if splits["home"]["games"] == 0 or splits["away"]["games"] == 0:
            return "unavailable", "Home or away split history is missing for one side.", None
        if away_rate is not None and splits["away"]["games"] >= 5 and away_rate < 0.35:
            return "flag", detail + " The away side has a poor road record.", "home"
        if home_rate is not None and splits["home"]["games"] >= 5 and home_rate < 0.35:
            return "flag", detail + " The home side has a poor home record.", "away"
        return "clear", detail, None

    return None


def _sources(conn, event_id: str, limit: int = 6) -> list[dict]:
    rows = conn.execute(
        "SELECT source, title, url, snippet, published_at, retrieved_at FROM evidence WHERE event_id = ? "
        "AND COALESCE(flags, '') NOT LIKE '%internal%' ORDER BY retrieved_at DESC LIMIT ?",
        (event_id, limit),
    ).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        item["snippet"] = redact.snippet(item.get("snippet"))
        out.append(item)
    return out


def build(conn, event_id: str, selection: str | None = None) -> dict | None:
    event = _event(conn, event_id)
    if not event:
        return None
    checklist = CHECKLISTS.get(event["sport"])
    if not checklist:
        return None
    sections = []
    counts = {"clear": 0, "flag": 0, "unavailable": 0}
    lean_counts = {"home": 0, "away": 0}
    for section in checklist:
        items = []
        for item_id, label in section["items"]:
            checked = _check(conn, event, item_id, selection)
            lean = None
            if checked:
                status, detail, lean = checked
            else:
                status, detail = "unavailable", UNAVAILABLE.get(item_id, "No data source for this check.")
            counts[status] += 1
            if lean in lean_counts:
                lean_counts[lean] += 1
            items.append({"id": item_id, "label": label, "status": status, "detail": detail, "lean": lean})
        sections.append({"title": section["title"], "items": items})
    score = lean_counts["home"] - lean_counts["away"]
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
        "sources": _sources(conn, event_id),
        "summary": counts,
        "lean": lean,
        "score": score,
        "note": (
            "Checks marked unavailable were not performed: the current sources do not carry that data. "
            "They are treated as unknown, never as satisfied."
        ),
    }


def summarize(data: dict | None) -> dict:
    if not data:
        return {"available": False}
    flags = [
        f"{item['label']}: {item['detail']}"
        for section in data["sections"]
        for item in section["items"]
        if item["status"] == "flag"
    ]
    cleared = [
        item["label"]
        for section in data["sections"]
        for item in section["items"]
        if item["status"] == "clear"
    ]
    return {
        "available": True,
        "flags": flags,
        "cleared": cleared,
        "unavailable_count": data["summary"]["unavailable"],
        "lean": data["lean"],
        "score": data["score"],
        "note": "Unavailable checks were not performed and must not be assumed satisfied.",
    }


def summary(conn, event_id: str, selection: str | None = None) -> dict:
    return summarize(build(conn, event_id, selection))
