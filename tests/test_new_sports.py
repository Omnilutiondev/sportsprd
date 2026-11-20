from datetime import datetime, timedelta, timezone

from app import db
from app.adapters import dota, espn_volleyball


def _volleyball_event(eid="401", home=("1", "Nebraska", "NEB"), away=("2", "Iowa", "IOWA"), final=True):
    start = "2026-11-15T01:00Z"
    return {
        "id": eid,
        "date": start,
        "season": {"year": 2026},
        "competitions": [
            {
                "date": start,
                "status": {"type": {"completed": final, "state": "post" if final else "pre", "name": "STATUS_FINAL" if final else "STATUS_SCHEDULED"}},
                "venue": {"fullName": "Bob Devaney Center"},
                "neutralSite": False,
                "competitors": [
                    {"homeAway": "home", "team": {"id": home[0], "displayName": home[1], "abbreviation": home[2]}, "score": "3" if final else None},
                    {"homeAway": "away", "team": {"id": away[0], "displayName": away[1], "abbreviation": away[2]}, "score": "0" if final else None},
                ],
            }
        ],
    }


def test_volleyball_ingest_inserts_and_updates(conn, monkeypatch):
    monkeypatch.setattr(espn_volleyball, "_get", lambda day: {"events": [_volleyball_event()]})
    result = espn_volleyball.ingest_day(conn, "20261115")
    assert result["inserted"] == 1
    row = conn.execute("SELECT * FROM events WHERE id = 'espn-vb-401'").fetchone()
    assert row["sport"] == "volleyball"
    assert row["league"] == "NCAA"
    assert (row["home_score"], row["away_score"]) == (3, 0)
    assert row["is_final"] == 1

    monkeypatch.setattr(espn_volleyball, "_get", lambda day: {"events": [_volleyball_event(final=False)]})
    result = espn_volleyball.ingest_day(conn, "20261115")
    assert result["updated"] == 1
    assert conn.execute("SELECT COUNT(*) AS n FROM events WHERE sport = 'volleyball'").fetchone()["n"] == 1


def test_volleyball_tbd_event_is_skipped_and_repaired(conn, monkeypatch):
    tbd = _volleyball_event(
        eid="402",
        home=("900", "TBD TBD", "TBD"),
        away=("901", "TBD TBD", "TBD"),
        final=False,
    )
    monkeypatch.setattr(espn_volleyball, "_get", lambda day: {"events": [tbd]})
    result = espn_volleyball.ingest_day(conn, "20261115")
    assert result["inserted"] == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM events WHERE id = 'espn-vb-402'").fetchone()["n"] == 0

    now = db.utcnow()
    with db.tx(conn):
        for team_id in ("espn-900", "espn-901"):
            conn.execute(
                "INSERT INTO teams (id, sport, league, name, source, updated_at) "
                "VALUES (?, 'volleyball', 'NCAA', 'TBD TBD', 'espn', ?)",
                (team_id, now),
            )
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, "
            "status, is_final, source, ingested_at, updated_at) "
            "VALUES ('espn-vb-402','volleyball','NCAA','2026-11-15T01:00:00Z',"
            "'espn-900','espn-901','scheduled',0,'espn',?,?)",
            (now, now),
        )

    real = _volleyball_event(eid="402", final=False)
    monkeypatch.setattr(espn_volleyball, "_get", lambda day: {"events": [real]})
    result = espn_volleyball.ingest_day(conn, "20261115")
    assert result["updated"] == 1
    row = conn.execute(
        "SELECT home_team_id, away_team_id FROM events WHERE id = 'espn-vb-402'"
    ).fetchone()
    assert (row["home_team_id"], row["away_team_id"]) == ("espn-1", "espn-2")


def _game(match_id, series_id, start, radiant, dire, radiant_win):
    return {
        "match_id": match_id,
        "series_id": series_id,
        "start_time": start,
        "radiant_team_id": radiant[0],
        "radiant_name": radiant[1],
        "dire_team_id": dire[0],
        "dire_name": dire[1],
        "radiant_win": radiant_win,
        "league_name": "Test League",
    }


def test_dota_history_groups_series_and_settles_pending(conn, monkeypatch):
    now = int(datetime.now(timezone.utc).timestamp())
    page = [
        _game(2, 77, now - 3600, (15, "LGD Gaming"), (7119388, "Team Spirit"), False),
        _game(1, 77, now - 7200, (7119388, "Team Spirit"), (15, "LGD Gaming"), True),
    ]
    calls = []

    def fake(url, params=None, timeout=25):
        calls.append(params or {})
        return page if len(calls) == 1 else []

    monkeypatch.setattr(dota, "_get_json", fake)
    monkeypatch.setattr(dota.time, "sleep", lambda *_: None)

    # A scheduled fixture from Liquipedia should be settled in place.
    now_s = db.utcnow()
    with db.tx(conn):
        for tid, name in (("dota-15", "LGD Gaming"), ("dota-7119388", "Team Spirit")):
            conn.execute(
                "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES (?,?,?,?,NULL,?,?)",
                (tid, "esports", "Dota 2", name, "opendota", now_s),
            )
        start = datetime.fromtimestamp(now - 7200, tz=timezone.utc).isoformat().replace("+00:00", "Z")
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) "
            "VALUES ('dota-lp-x','esports','Test League',?,'dota-7119388','dota-15','scheduled',0,'liquipedia',?,?)",
            (start, now_s, now_s),
        )

    result = dota.history(conn, pages=2, pause=0)

    assert result["updated"] == 1
    assert result["inserted"] == 0
    row = conn.execute("SELECT * FROM events WHERE id = 'dota-lp-x'").fetchone()
    assert row["is_final"] == 1
    assert (row["home_score"], row["away_score"]) == (2, 0)


def test_dota_parse_upcoming_extracts_teams_time_and_tournament():
    ts = int((datetime.now(timezone.utc) + timedelta(days=1)).timestamp())
    html = (
        '<div class="match-info">'
        f'<span class="timer-object" data-timestamp="{ts}"></span>'
        '<div class="block-team flipped"><a href="/dota2/Team_Spirit" title="Team Spirit">TS</a></div>'
        '<div class="block-team"><a href="/dota2/LGD_Gaming" title="LGD Gaming">LGD</a></div>'
        '<span class="match-info-header-scoreholder-lower">(Bo3)</span>'
        '<span class="match-info-tournament-name"><a href="/dota2/Test"><span>Test Cup</span></a></span>'
        '<a href="/dota2/index.php?title=Match:ID_ABC_0001">+</a>'
        "</div>"
    )
    matches = dota.parse_upcoming(html, datetime.now(timezone.utc))
    assert len(matches) == 1
    assert matches[0]["home"] == "Team Spirit"
    assert matches[0]["away"] == "LGD Gaming"
    assert matches[0]["tournament"] == "Test Cup"
    assert matches[0]["best_of"] == "Bo3"
    assert matches[0]["match_id"] == "ABC"
