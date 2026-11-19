from __future__ import annotations

from app.adapters import dailyfaceoff, ncaa_volleyball, opendota, tennis_surface


def test_ncaa_height_parser():
    assert ncaa_volleyball._height_inches("6-1") == 73
    assert ncaa_volleyball._height_inches("5-11") == 71
    assert ncaa_volleyball._height_inches(None) is None


def test_ncaa_players_keep_best_player_per_role(monkeypatch):
    rows = {
        "individual/3": [
            {"Team": "Nebraska", "Name": "Setter A", "Position": "S", "Height": "6-0", "Per Set": "11.0"},
            {"Team": "Nebraska", "Name": "Setter B", "Position": "S", "Height": "5-9", "Per Set": "12.0"},
        ],
        "individual/44": [
            {"Team": "Nebraska", "Name": "Libero", "Position": "L/DS", "Height": "5-7", "Per Set": "4.1"},
        ],
    }
    monkeypatch.setattr(ncaa_volleyball, "_pages", lambda path: rows.get(path, []))
    players = ncaa_volleyball.fetch_players()
    assert players["nebraska"]["setter"]["name"] == "Setter B"
    assert players["nebraska"]["setter"]["value"] == 12.0
    assert players["nebraska"]["libero"]["name"] == "Libero"


def test_ncaa_team_stats_read_new_fields(monkeypatch):
    rows = {
        "team/46": [{"Team": "Nebraska", "Per Set": "14.6"}],
        "team/50": [{"Team": "Nebraska", "Per Set": "12.8"}],
        "team/911": [{"Team": "Nebraska", "Opp Pct": ".119"}],
    }
    monkeypatch.setattr(ncaa_volleyball, "_pages", lambda path: rows.get(path, []))
    teams = ncaa_volleyball.fetch_stats()
    assert teams["nebraska"]["kills_per_set"] == 14.6
    assert teams["nebraska"]["digs_per_set"] == 12.8
    assert teams["nebraska"]["opp_hitting_pct"] == 0.119


def test_opendota_first_objective_detection():
    objectives = [
        {"time": 1, "type": "CHAT_MESSAGE_FIRSTBLOOD", "player_slot": 2},
        {"time": 500, "type": "building_kill", "key": "npc_badguys_tower1_mid"},
    ]
    assert opendota._first_blood(objectives, "radiant") is True
    assert opendota._first_blood(objectives, "dire") is False
    assert opendota._first_tower(objectives, "radiant") is True
    assert opendota._first_tower(objectives, "dire") is False


def test_opendota_profile_aggregates_sides_patch_and_economy():
    matches = [
        {"match_id": 1, "radiant": True, "radiant_win": True},
        {"match_id": 2, "radiant": False, "radiant_win": False},
    ]
    details = {
        1: {
            "patch": 60,
            "objectives": [
                {"time": 1, "type": "CHAT_MESSAGE_FIRSTBLOOD", "player_slot": 1},
                {"time": 400, "type": "building_kill", "key": "npc_badguys_tower1_top"},
            ],
            "radiant_gold_adv": [0] * 10 + [1200],
            "picks_bans": [{"is_pick": False, "team": 0, "hero_id": 1}],
            "players": [{"account_id": 100 + index, "player_slot": index} for index in range(5)],
        },
        2: {
            "patch": 60,
            "objectives": [
                {"time": 1, "type": "CHAT_MESSAGE_FIRSTBLOOD", "player_slot": 130},
            ],
            "radiant_gold_adv": [0] * 10 + [800],
            "picks_bans": [{"is_pick": False, "team": 1, "hero_id": 2}],
            "players": [{"account_id": 100 + index, "player_slot": 128 + index} for index in range(5)],
        },
    }
    profile = opendota._profile("dota-1", "Team", matches, details, {1: "Anti-Mage", 2: "Axe"})
    assert profile["wins"] == 2
    assert profile["radiant"] == {"games": 1, "wins": 1}
    assert profile["dire"] == {"games": 1, "wins": 1}
    assert profile["patch"] == 60
    assert profile["patch_win_rate"] == 1.0
    assert profile["first_blood_rate"] == 1.0
    assert profile["first_tower_rate"] == 1.0
    assert profile["avg_gold_lead_10"] == 200.0
    assert {item["name"] for item in profile["top_bans"]} == {"Anti-Mage", "Axe"}
    assert profile["lineup_stability"] == 1.0
    assert profile["lineup_matches"] == 2
    assert len(profile["lineup_id"]) == 12


def test_dailyfaceoff_goalies_and_lines_are_parsed():
    goalie_data = {
        "props": {
            "pageProps": {
                "data": [
                    {
                        "date": "2026-11-16",
                        "dateGmt": "2026-11-17T00:30:00.000Z",
                        "homeTeamAbbreviation": "NYR",
                        "awayTeamAbbreviation": "MTL",
                        "homeGoalieName": "Dylan Garand",
                        "homeGoalieSavePercentage": "0.910",
                        "homeGoalieGoalsAgainstAvg": "2.37",
                        "homeGoalieWins": 7,
                        "homeGoalieLosses": 7,
                        "homeGoalieOvertimeLosses": 1,
                        "awayGoalieName": "Jacob Fowler",
                        "awayGoalieSavePercentage": "0.924",
                        "awayGoalieGoalsAgainstAvg": "2.26",
                    }
                ]
            }
        }
    }
    parsed = dailyfaceoff.parse_goalies(goalie_data)
    assert parsed["games"][0]["home_goalie"]["name"] == "Dylan Garand"
    assert parsed["games"][0]["away_goalie"]["save_pct"] == "0.924"

    line_data = {
        "props": {
            "pageProps": {
                "combinations": {
                    "teamAbbreviation": "NYR",
                    "teamName": "New York Rangers",
                    "players": [
                        {"name": "Gabriel Perreault", "categoryIdentifier": "ev", "groupIdentifier": "f1", "positionIdentifier": "lw"},
                        {"name": "Mika Zibanejad", "categoryIdentifier": "ev", "groupIdentifier": "f1", "positionIdentifier": "c"},
                        {"name": "Adam Fox", "categoryIdentifier": "pp", "groupIdentifier": "pp1", "positionIdentifier": "sk5"},
                        {"name": "Igor Shesterkin", "categoryIdentifier": "oi", "groupIdentifier": "ir", "injuryStatus": "ir"},
                    ],
                }
            }
        }
    }
    lines = dailyfaceoff.parse_lines(line_data)
    assert lines["team"] == "NYR"
    assert [player["name"] for player in lines["forward1"]] == ["Gabriel Perreault", "Mika Zibanejad"]
    assert lines["pp1"][0]["name"] == "Adam Fox"
    assert lines["injuries"][0]["injury"] == "ir"
    assert dailyfaceoff.team_slug("Montréal Canadiens") == "montreal-canadiens"


def test_tennis_surface_rows_are_parsed_and_normalized():
    rows = [
        ["Date", "Tournament", "Surface", "Ace%", "Surface Speed"],
        ["2026-11-02", "Paris", "Hard", "13.5%", "1.48"],
        ["2026-06-08", "Stuttgart", "Grass", "17.7%", "1.31"],
        ["bad", "Ignore", "Hard", "1%", "9.0"],
    ]
    events = tennis_surface._parse_rows(rows)
    assert events["paris"]["speed"] == 1.48
    assert events["stuttgart"]["surface"] == "Grass"
    assert len(events) == 2
