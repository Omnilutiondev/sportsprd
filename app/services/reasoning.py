from __future__ import annotations

import json
from datetime import datetime, timedelta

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
                ("libero", "Libero reception rating"),
                ("height_block", "Height and block disparity at the net"),
            ],
        },
        {
            "title": "Team metrics & rotational trends",
            "items": [
                ("serve_error", "Serve-to-error efficiency"),
                ("transition", "Transition scoring efficiency"),
                ("home_away", "Home and away performance splits"),
            ],
        },
    ],
    "esports": [
        {
            "title": "Map pool & veto phase advantage",
            "items": [
                ("perma_ban", "Perma-ban neutralisation"),
                ("map_winrate", "Map win-rate symmetry"),
                ("side_selection", "Side-selection win disparity"),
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
                ("ping", "Ping and network stability"),
                ("lan_online", "LAN vs online historic profile"),
            ],
        },
    ],
}

UNAVAILABLE = {
    "goalie_starter": "Starting lineups are not ingested.",
    "goalie_history": "Goalie split statistics are not ingested.",
    "top_line": "Line combinations and injury reports are not ingested.",
    "look_ahead": "Future schedule stakes are not modelled.",
    "pp_pk": "Special-teams percentages are not ingested.",
    "pace_sog": "Corsi and shot-volume statistics are not ingested.",
    "xg": "Expected-goals data is not ingested.",
    "surface_winrate": "Surface is not stored on the match record.",
    "surface_elo": "Surface-specific Elo is not modelled.",
    "court_speed": "Court speed is not modelled.",
    "server_returner": "Serve and return statistics are not ingested.",
    "handedness": "Player handedness is not ingested.",
    "unforced_errors": "Rally and error statistics are not ingested.",
    "defending_points": "Tournament points defended are not modelled.",
    "setter": "Lineups are not ingested.",
    "libero": "Reception statistics are not ingested.",
    "height_block": "Roster height data is not ingested.",
    "serve_error": "Serve statistics are not ingested.",
    "transition": "Transition statistics are not ingested.",
    "perma_ban": "Map veto and ban data is not ingested.",
    "map_winrate": "Per-map results are not ingested.",
    "side_selection": "Side selection and side-split results are not ingested.",
    "patch_fit": "Patch history is not ingested.",
    "early_objectives": "First-blood and first-objective rates are not ingested.",
    "economy": "Round-economy statistics are not ingested.",
    "ping": "Server location and player latency are not ingested.",
    "lan_online": "LAN and online results are not distinguished.",
}


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _event(conn, event_id: str):
    return conn.execute(
        "SELECT e.*, th.name AS home_name, ta.name AS away_name FROM events e "
        "LEFT JOIN teams th ON th.id = e.home_team_id LEFT JOIN teams ta ON ta.id = e.away_team_id "
        "WHERE e.id = ?",
        (event_id,),
    ).fetchone()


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
        for row in rows:
            if row["home_score"] is None or row["away_score"] is None:
                continue
            won = row["home_score"] > row["away_score"]
            wins += 1 if (won == (venue == "home")) else 0
        out[side] = {"games": len(rows), "wins": wins, "rate": round(wins / len(rows), 3) if rows else None}
    return out


def _check(conn, event, item_id: str, selection: str | None) -> tuple[str, str] | None:
    sport = event["sport"]
    if item_id in ("b2b", "road_3in4"):
        rest = _last_played(conn, event)
        home_days, away_days = rest["home_team_id"], rest["away_team_id"]
        if item_id == "b2b":
            flags = []
            if home_days == 1:
                flags.append(f"{event['home_name']} played yesterday")
            if away_days == 1:
                flags.append(f"{event['away_name']} played yesterday")
            if flags:
                return "flag", "; ".join(flags)
            if home_days is None or away_days is None:
                return "clear", "No prior game in the dataset for at least one side."
            return "clear", f"Rest: {event['home_name']} {home_days}d, {event['away_name']} {away_days}d."
        start = _parse(event["start_time_utc"]).date()
        away_rows = conn.execute(
            "SELECT start_time_utc FROM events WHERE sport = ? AND is_final = 1 AND start_time_utc < ? "
            "AND away_team_id = ? AND start_time_utc >= ?",
            (
                sport,
                event["start_time_utc"],
                event["away_team_id"],
                (start - timedelta(days=4)).isoformat(),
            ),
        ).fetchall()
        recent = [r for r in away_rows if 0 <= (start - _parse(r["start_time_utc"]).date()).days <= 3]
        if len(recent) >= 2:
            return "flag", f"{event['away_name']} is on the third road game in four nights."
        return "clear", f"{event['away_name']} has {len(recent)} road game(s) in the previous three days."
    if item_id == "match_fatigue":
        rest = _last_played(conn, event)
        home_days, away_days = rest["home_team_id"], rest["away_team_id"]
        parts = []
        if home_days is not None:
            parts.append(f"{event['home_name']} {home_days}d")
        if away_days is not None:
            parts.append(f"{event['away_name']} {away_days}d")
        if (home_days is not None and home_days < 2) or (away_days is not None and away_days < 2):
            return "flag", "Less than two days since the previous match (" + ", ".join(parts) + "); match duration is not ingested."
        return "clear", "Rest since previous match: " + (", ".join(parts) or "no prior match in the dataset") + "; match duration is not ingested."
    if item_id == "h2h":
        home_wins, away_wins = _h2h(conn, event)
        if home_wins + away_wins == 0:
            return "clear", "No previous meetings in the dataset."
        leader = event["home_name"] if home_wins > away_wins else event["away_name"] if away_wins > home_wins else None
        detail = f"{event['home_name']} {home_wins}–{away_wins} {event['away_name']} in prior meetings."
        if leader and selection:
            favourite = event["home_name"] if selection == "home" else event["away_name"]
            if leader != favourite and max(home_wins, away_wins) >= 3:
                return "flag", detail + f" {leader} leads despite being the model underdog."
        return "clear", detail
    if item_id == "home_away":
        splits = _home_away_splits(conn, event)
        away_rate = splits["away"]["rate"]
        detail = (
            f"{event['home_name']} home {splits['home']['wins']}-{splits['home']['games'] - splits['home']['wins']}; "
            f"{event['away_name']} away {splits['away']['wins']}-{splits['away']['games'] - splits['away']['wins']}."
        )
        if away_rate is not None and splits["away"]["games"] >= 5 and away_rate < 0.35:
            return "flag", detail + " The away side has a poor road record."
        return "clear", detail
    return None


def build(conn, event_id: str, selection: str | None = None) -> dict | None:
    event = _event(conn, event_id)
    if not event:
        return None
    checklist = CHECKLISTS.get(event["sport"])
    if not checklist:
        return None
    sections = []
    counts = {"clear": 0, "flag": 0, "unavailable": 0}
    for section in checklist:
        items = []
        for item_id, label in section["items"]:
            checked = _check(conn, event, item_id, selection)
            if checked:
                status, detail = checked
            else:
                status, detail = "unavailable", UNAVAILABLE.get(item_id, "No data source for this check.")
            counts[status] += 1
            items.append({"id": item_id, "label": label, "status": status, "detail": detail})
        sections.append({"title": section["title"], "items": items})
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
        "note": (
            "Checks marked unavailable were not performed: the current sources do not carry that data. "
            "They are treated as unknown, never as satisfied."
        ),
    }


def summary(conn, event_id: str, selection: str | None = None) -> dict:
    data = build(conn, event_id, selection)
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
        "note": "Unavailable checks were not performed and must not be assumed satisfied.",
    }
