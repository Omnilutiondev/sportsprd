from app import db
from app.adapters import volleyball_australia


def _row(**overrides):
    row = {
        "Division": "Men",
        "Round": "1",
        "Date": "Sat 10 Oct",
        "Time": "2:00 PM",
        "Venue": "Radford Collage, ACT",
        "Home": "Canbera Heat",
        "Away": "Queensland Pirates",
        "Status": "Final",
        "H1": "9",
        "H2": "14",
        "H3": "15",
        "H4": "13",
        "H5": "10",
        "A1": "18",
        "A2": "18",
        "A3": "18",
        "A4": "18",
        "A5": "18",
    }
    row.update(overrides)
    return row


def test_refresh_ingests_australian_final(conn):
    result = volleyball_australia.refresh(conn, rows=[_row()], now=db.utcnow())
    assert result["inserted"] == 1
    event = conn.execute(
        "SELECT sport, region, country, competition_id, home_score, away_score, start_time_utc, is_final "
        "FROM events WHERE competition_id = 'avsl-men'"
    ).fetchone()
    assert event["sport"] == "volleyball"
    assert event["region"] == "Australia"
    assert event["country"] == "AU"
    assert (event["home_score"], event["away_score"]) == (0, 5)
    assert event["start_time_utc"] == "2026-10-10T03:00:00Z"
    assert event["is_final"] == 1


def test_refresh_skips_incomplete_rows(conn):
    result = volleyball_australia.refresh(
        conn,
        rows=[_row(Status="", H1="", A1="", Date=""), _row(Home="", Away="")],
        now=db.utcnow(),
    )
    assert result["skipped"] == 2
    assert result["inserted"] == 0
