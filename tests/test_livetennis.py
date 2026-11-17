from __future__ import annotations

from app.adapters import livetennis


def test_score_detail_falls_back_to_sets_on_incomplete_games():
    assert livetennis._score_detail([[6, 3], [6, 0]]) == "6-3 6-0"
    assert livetennis._score_detail([[2, 2], [6, 6]], [0, 2]) == "0-2 sets"


def test_refresh_tournaments_upserts_catalog(conn, monkeypatch):
    payload = {
        "data": [
            {
                "id": "2129",
                "name": "ATP Acapulco",
                "tour": "atp",
                "city": "Acapulco",
                "country": "MX",
                "surface": "hard",
                "tier": "atp_500",
            }
        ],
        "meta": {"has_more": False},
    }
    monkeypatch.setattr(livetennis, "_get", lambda *args, **kwargs: payload)
    result = livetennis.refresh_tournaments(conn)
    assert result["stored"] == 2  # one row for ATP, one for WTA
    row = conn.execute("SELECT name, country FROM tennis_tournaments WHERE id='2129'").fetchone()
    assert dict(row) == {"name": "ATP Acapulco", "country": "MX"}


def test_refresh_history_inserts_completed_singles(conn, monkeypatch):
    payload = {
        "data": [
            {
                "id": 999,
                "tour": "atp",
                "tournament": "Finals - Turin",
                "scheduled_time": "2026-11-16T13:10:00Z",
                "outcome": "completed",
                "winner": 2,
                "is_doubles": False,
                "draw": "singles",
                "surface": "hard",
                "round": "Round of 16",
                "score": {"sets": [0, 2], "games": [[2, 2], [6, 6]]},
                "players": {
                    "p1": {"id": 1, "name": "Player One"},
                    "p2": {"id": 2, "name": "Player Two"},
                },
            }
        ],
        "meta": {"has_more": False},
    }
    monkeypatch.setattr(livetennis, "_get", lambda *args, **kwargs: payload)
    result = livetennis.refresh_history(conn)
    assert result["inserted"] == 1
    row = conn.execute(
        "SELECT competition_id, region, country, home_score, away_score, score_detail, venue, surface "
        "FROM events WHERE id = 'livetennis-999'"
    ).fetchone()
    assert row["competition_id"] == "atp"
    assert row["region"] == "Europe"
    assert row["country"] == "IT"
    assert (row["home_score"], row["away_score"]) == (0, 1)
    assert row["score_detail"] == "0-2 sets"
    assert row["venue"] == "Finals - Turin"
    assert row["surface"] == "hard"
