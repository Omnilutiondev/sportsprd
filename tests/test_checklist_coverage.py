from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app import db
from app.services import game, reasoning


def _iso(days: float = 1) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat().replace("+00:00", "Z")


def _seed(conn, sport: str, home_id: str, away_id: str, home: str, away: str, venue: str | None = None):
    now = db.utcnow()
    with db.tx(conn):
        for tid, name in ((home_id, home), (away_id, away)):
            conn.execute(
                "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES (?,?,?,?,NULL,?,?)",
                (tid, sport, "Test", name, "test", now),
            )
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, venue, status, "
            "is_final, source, ingested_at, updated_at) VALUES ('e1',?,?,?,?,?,?,'scheduled',0,'test',?,?)",
            (sport, "Test", _iso(), home_id, away_id, venue, now, now),
        )


def _items(data):
    return {item["id"]: item for section in data["sections"] for item in section["items"]}


def test_given_ncaa_individual_stats_when_volleyball_reasoning_runs_then_roles_are_computed(conn):
    _seed(conn, "volleyball", "v1", "v2", "Nebraska", "Pittsburgh")
    game.set_fact(
        conn,
        "ncaa_volleyball_stats",
        {
            "teams": {
                "nebraska": {
                    "name": "Nebraska",
                    "kills_per_set": 14.6,
                    "opp_hitting_pct": 0.119,
                    "blocks_per_set": 2.8,
                    "aces_per_set": 1.63,
                },
                "pittsburgh": {
                    "name": "Pittsburgh",
                    "kills_per_set": 14.3,
                    "opp_hitting_pct": 0.150,
                    "blocks_per_set": 3.17,
                    "aces_per_set": 1.43,
                },
            }
        },
    )
    game.set_fact(
        conn,
        "ncaa_volleyball_players",
        {
            "teams": {
                "nebraska": {
                    "setter": {"name": "Bergen Reilly", "height_in": 73, "value": 11.67},
                    "libero": {"name": "Libero A", "height_in": 67, "value": 4.1},
                    "blocker": {"name": "Manaia Ogbechie", "height_in": 75, "value": 1.3},
                },
                "pittsburgh": {
                    "setter": {"name": "Setter B", "height_in": 71, "value": 10.9},
                    "libero": {"name": "Libero B", "height_in": 66, "value": 3.8},
                    "blocker": {"name": "Blocker B", "height_in": 76, "value": 1.2},
                },
            }
        },
    )
    items = _items(reasoning.build(conn, "e1", "home"))
    for item_id in ("setter", "libero", "transition", "height_block"):
        assert items[item_id]["status"] != "unavailable", item_id


def test_given_dailyfaceoff_starters_and_lines_when_hockey_reasoning_runs_then_checks_are_computed(conn):
    _seed(conn, "hockey", "h1", "h2", "New York Rangers", "Montreal Canadiens")
    with db.tx(conn):
        conn.execute("UPDATE teams SET abbreviation = 'NYR' WHERE id = 'h1'")
        conn.execute("UPDATE teams SET abbreviation = 'MTL' WHERE id = 'h2'")
    day = _iso(1)[:10]
    game.set_fact(
        conn,
        "dailyfaceoff_goalies",
        {
            "games": [
                {
                    "date_gmt": f"{day}T00:30:00.000Z",
                    "home": "NYR",
                    "away": "MTL",
                    "home_goalie": {
                        "name": "Dylan Garand",
                        "save_pct": "0.910",
                        "gaa": "2.37",
                        "wins": 7,
                        "losses": 7,
                        "ot_losses": 1,
                    },
                    "away_goalie": {
                        "name": "Jacob Fowler",
                        "save_pct": "0.924",
                        "gaa": "2.26",
                        "wins": 8,
                        "losses": 0,
                        "ot_losses": 2,
                    },
                }
            ]
        },
    )
    game.set_fact(
        conn,
        "dailyfaceoff_lines",
        {
            "teams": {
                "NYR": {
                    "forward1": [
                        {"name": "Gabriel Perreault", "injury": None, "gtd": False},
                        {"name": "Mika Zibanejad", "injury": None, "gtd": False},
                        {"name": "Alexis Lafreniere", "injury": None, "gtd": False},
                    ],
                    "pp1": [{"name": "Adam Fox", "injury": None, "gtd": False}],
                },
                "MTL": {
                    "forward1": [
                        {"name": "Cole Caufield", "injury": None, "gtd": False},
                        {"name": "Nick Suzuki", "injury": None, "gtd": False},
                        {"name": "Juraj Slafkovsky", "injury": "day-to-day", "gtd": False},
                    ],
                    "pp1": [{"name": "Lane Hutson", "injury": None, "gtd": False}],
                },
            }
        },
    )
    items = _items(reasoning.build(conn, "e1", "home"))
    assert items["goalie_starter"]["status"] == "clear"
    assert "Dylan Garand" in items["goalie_starter"]["detail"]
    assert items["top_line"]["status"] == "flag"
    assert "Juraj Slafkovsky" in items["top_line"]["detail"]
    assert items["top_line"]["lean"] == "home"


def test_given_opendota_profiles_when_esports_reasoning_runs_then_match_signals_are_computed(conn):
    _seed(conn, "esports", "dota-1", "dota-2", "Team One", "Team Two")
    base = {
        "games": 6,
        "wins": 4,
        "win_rate": 0.667,
        "radiant": {"games": 3, "wins": 2},
        "dire": {"games": 3, "wins": 2},
        "patch": 60,
        "patch_games": 4,
        "patch_wins": 3,
        "patch_win_rate": 0.75,
        "first_blood_rate": 0.6,
        "first_tower_rate": 0.7,
        "avg_gold_lead_10": 1200.0,
        "top_bans": [{"hero_id": 1, "name": "Anti-Mage", "count": 4}],
        "as_of": db.utcnow(),
    }
    game.set_fact(
        conn,
        "opendota_profiles",
        {
            "profiles": {
                "dota-1": {**base, "team_id": "dota-1", "name": "Team One"},
                "dota-2": {
                    **base,
                    "team_id": "dota-2",
                    "name": "Team Two",
                    "win_rate": 0.333,
                    "wins": 2,
                    "patch_win_rate": 0.25,
                    "patch_wins": 1,
                    "first_blood_rate": 0.3,
                    "first_tower_rate": 0.4,
                    "avg_gold_lead_10": -600.0,
                    "top_bans": [{"hero_id": 2, "name": "Axe", "count": 4}],
                },
            }
        },
    )
    items = _items(reasoning.build(conn, "e1", "home"))
    for item_id in ("perma_ban", "map_winrate", "side_selection", "patch_fit", "early_objectives", "economy"):
        assert items[item_id]["status"] != "unavailable", item_id


def test_given_surface_speed_report_when_tennis_reasoning_runs_then_court_speed_is_computed(conn):
    _seed(conn, "tennis", "p1", "p2", "Player One", "Player Two", venue="ATP Finals")
    game.set_fact(
        conn,
        "tennis_surface_speed",
        {
            "events": {
                "tourfinals": {
                    "tournament": "Tour Finals",
                    "date": "2025-11-09",
                    "surface": "Hard",
                    "ace_pct": "11.7%",
                    "speed": 1.42,
                }
            }
        },
    )
    item = _items(reasoning.build(conn, "e1", "home"))["court_speed"]
    assert item["status"] == "clear"
    assert "1.42" in item["detail"]
