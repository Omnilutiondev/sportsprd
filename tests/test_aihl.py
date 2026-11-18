from app import db
from app.adapters import aihl


def _row(**overrides):
    row = {
        "date": "30.08. 04:00",
        "home": "Newcastle",
        "away": "CBR Brave",
        "home_score": "2",
        "away_score": "1",
        "stage": "",
    }
    row.update(overrides)
    return row


def test_refresh_ingests_aihl_result(conn):
    result = aihl.refresh(conn, rows=[_row()], now=db.utcnow())
    assert result["inserted"] == 1
    event = conn.execute(
        "SELECT sport, region, country, competition_id, start_time_utc, home_team_id, away_team_id, "
        "home_score, away_score, is_final FROM events WHERE competition_id = 'aihl'"
    ).fetchone()
    assert event["sport"] == "hockey"
    assert event["region"] == "Australia"
    assert event["country"] == "AU"
    assert event["start_time_utc"] == "2026-08-30T04:00:00Z"
    assert event["home_team_id"] == "aihl-newcastle-northstars"
    assert event["away_team_id"] == "aihl-canberra-brave"
    assert (event["home_score"], event["away_score"]) == (2, 1)
    assert event["is_final"] == 1


def test_refresh_skips_incomplete_rows(conn):
    result = aihl.refresh(conn, rows=[_row(date=""), _row(home_score="")], now=db.utcnow())
    assert result["skipped"] == 2
    assert result["inserted"] == 0
