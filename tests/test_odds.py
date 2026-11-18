from datetime import datetime, timedelta, timezone

from app import db
from app.adapters import odds


class StubOddsClient:
    def __init__(self, events=None, sports=None, odds_payload=None):
        self._events = events or []
        self._sports = sports or []
        self._odds = odds_payload or []

    def sports(self):
        return self._sports

    def events(self, sport_key):
        return self._events

    def odds(self, sport_key, regions=None, markets=None):
        return self._odds


def _seed_hockey_event(conn, home="Rangers", away="Bruins", start=None):
    now = db.utcnow()
    start = start or (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat().replace("+00:00", "Z")
    with db.tx(conn):
        conn.execute(
            "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES ('h','hockey','NHL',?,'NYR','nhl',?)",
            (home, now),
        )
        conn.execute(
            "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES ('a','hockey','NHL',?,'BOS','nhl',?)",
            (away, now),
        )
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) "
            "VALUES ('e1','hockey','NHL',?,'h','a','scheduled',0,'nhl',?,?)",
            (start, now, now),
        )
    return start


def test_validate_rejects_bad_price_and_line():
    assert odds._validate("h2h", None, 2.5) is None
    assert odds._validate("h2h", None, 1.0) == "price_out_of_range"
    assert odds._validate("h2h", None, 500) == "price_out_of_range"
    assert odds._validate("totals", 5.5, 1.9) is None
    assert odds._validate("totals", 55, 1.9) == "line_out_of_range"


def test_same_team_matches_partial_names():
    assert odds._same_team("New York Rangers", "Rangers")
    assert odds._same_team("Boston Bruins", "bruins")
    assert not odds._same_team("Boston Bruins", "Rangers")


def test_ingest_matches_events_and_quarantines_bad_rows(conn):
    start = _seed_hockey_event(conn)
    payload = [
        {
            "id": "abc",
            "commence_time": start,
            "home_team": "New York Rangers",
            "away_team": "Boston Bruins",
            "bookmakers": [
                {
                    "key": "book",
                    "markets": [
                        {
                            "key": "h2h",
                            "outcomes": [
                                {"name": "New York Rangers", "price": 1.8},
                                {"name": "Boston Bruins", "price": 2.1},
                            ],
                        },
                        {
                            "key": "totals",
                            "outcomes": [
                                {"name": "Over", "price": 1.95, "point": 5.5},
                                {"name": "Under", "price": 0.5, "point": 5.5},
                            ],
                        },
                    ],
                }
            ],
        }
    ]
    result = odds.ingest(conn, "hockey", client=StubOddsClient(odds_payload=payload))
    assert result["events"] == 1
    assert result["unmatched"] == 0
    assert result["validated"] == 3
    assert result["quarantined"] >= 1
    rows = conn.execute("SELECT side, decimal_odds FROM odds_validated ORDER BY side").fetchall()
    assert {r["side"] for r in rows} == {"Boston Bruins", "New York Rangers", "Over"}
    reason = conn.execute("SELECT reason FROM odds_quarantine").fetchone()["reason"]
    assert reason == "price_out_of_range"


def test_tennis_fixtures_inserts_matching_players(conn):
    now = db.utcnow()
    start = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat().replace("+00:00", "Z")
    with db.tx(conn):
        conn.execute(
            "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES ('atp-1','tennis','ATP','Alexander Zverev',NULL,'sackmann',?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES ('atp-2','tennis','ATP','Rafael Jodar',NULL,'sackmann',?)",
            (now,),
        )
    client = StubOddsClient(
        sports=[{"key": "tennis_atp_finals", "active": True, "title": "ATP Finals"}],
        events=[{"id": "t1", "commence_time": start, "home_team": "Alexander Zverev", "away_team": "Rafael Jodar", "sport_title": "ATP Finals"}],
    )
    result = odds.tennis_fixtures(conn, client=client)
    assert result["events"] == 1
    row = conn.execute("SELECT * FROM events WHERE id = 'odds-t1'").fetchone()
    assert row["sport"] == "tennis"
    assert row["home_team_id"] == "atp-1"
    assert row["is_final"] == 0


def test_tennis_keys_prioritize_australian_tournaments():
    sports = [
        {"key": "tennis_atp_250", "active": True},
        {"key": "tennis_australian_open", "active": True},
        {"key": "tennis_wta_finals", "active": True},
    ]
    keys = odds._tennis_keys(sports, 2)
    assert keys[0] == "tennis_australian_open"
    assert len(keys) == 2
