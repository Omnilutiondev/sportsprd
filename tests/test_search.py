from datetime import datetime, timedelta, timezone

from app import db
from app.adapters import search, source_catalog


def _seed(conn):
    now = db.utcnow()
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat().replace("+00:00", "Z")
    with db.tx(conn):
        for tid, name in (("h1", "Bruins"), ("a1", "Rangers"), ("h2", "Stars"), ("a2", "Kings")):
            conn.execute(
                "INSERT INTO teams (id, sport, league, name, abbreviation, source, updated_at) VALUES (?,?,?,?,NULL,?,?)",
                (tid, "hockey", "NHL", name, "nhl", now),
            )
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) "
            "VALUES ('e1','hockey','NHL',?,'h1','a1','scheduled',0,'nhl',?,?)",
            (future, now, now),
        )
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) "
            "VALUES ('e2','hockey','NHL',?,'h2','a2','scheduled',0,'nhl',?,?)",
            (future, now, now),
        )
        conn.execute(
            "INSERT INTO events (id, sport, league, start_time_utc, home_team_id, away_team_id, status, is_final, source, ingested_at, updated_at) "
            "VALUES ('e3','hockey','NHL',?,'h1','a2','scheduled',0,'nhl',?,?)",
            (future, now, now),
        )
        for eid in ("e1", "e2"):
            conn.execute(
                "INSERT INTO predictions (id, event_id, sport, market, selection, probability, confidence, model_version, status, created_at, published_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (f"p-{eid}", eid, "hockey", "moneyline", "home", 0.6, 0.2, "v1", "published", now, now),
            )
        conn.execute(
            "INSERT INTO evidence (id, event_id, sport, source, url, title, retrieved_at, reliability) "
            "VALUES ('ev1','e1','hockey','espn','https://example.com/1','Existing',?,0.6)",
            (now,),
        )


def test_refresh_only_queries_published_events_without_evidence(conn, monkeypatch):
    _seed(conn)
    queried = []

    def fake_search(query, limit=5):
        queried.append(query)
        return ([{"title": "Preview", "url": "https://example.com/preview", "snippet": "x", "published": None}], "tavily")

    monkeypatch.setattr(search, "search", fake_search)
    result = search.refresh(conn, max_events=5)

    assert result["events"] == 1  # only e2: e1 has evidence, e3 has no published prediction
    assert len(queried) == 4
    assert "site:dailyfaceoff.com" in queried[0]
    assert "site:hockey-reference.com" in queried[1]
    assert "site:naturalstattrick.com" in queried[2]
    assert "Stars" in queried[0]
    linked = conn.execute("SELECT COUNT(*) AS n FROM evidence WHERE event_id = 'e2'").fetchone()["n"]
    assert linked == 1


def test_refresh_skips_when_nothing_needs_evidence(conn, monkeypatch):
    _seed(conn)
    with db.tx(conn):
        conn.execute("INSERT INTO evidence (id, event_id, sport, source, url, title, retrieved_at, reliability) VALUES ('ev2','e2','hockey','espn','https://example.com/2','Existing',?,0.6)", (db.utcnow(),))
    called = []
    monkeypatch.setattr(search, "search", lambda *a, **k: (called.append(1), ([], "none"))[1])
    result = search.refresh(conn, max_events=5)
    assert result["events"] == 0
    assert called == []


def test_fetch_event_caches_search_results(conn, monkeypatch):
    _seed(conn)
    calls = []
    monkeypatch.setattr(
        search,
        "search",
        lambda *a, **k: (calls.append(1), ([{"title": "Preview", "url": "https://example.com/x", "snippet": "x", "published": None}], "tavily"))[1],
    )
    first = search.fetch_event(conn, "e2")
    second = search.fetch_event(conn, "e2")
    assert first["linked"] == 1
    assert second["provider"] == "cache"
    assert len(calls) == 4


def test_fetch_event_rejects_non_http_urls(conn, monkeypatch):
    _seed(conn)
    monkeypatch.setattr(
        search,
        "search",
        lambda *a, **k: ([{"title": "Bad", "url": "javascript:alert(1)", "snippet": "x", "published": None}], "tavily"),
    )
    result = search.fetch_event(conn, "e2")
    assert result["linked"] == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM evidence WHERE event_id = 'e2'").fetchone()["n"] == 0


def test_fetch_event_requires_published_prediction(conn, monkeypatch):
    _seed(conn)
    called = []
    monkeypatch.setattr(search, "search", lambda *a, **k: (called.append(1), ([], "none"))[1])
    result = search.fetch_event(conn, "e3")
    assert result["provider"] == "not_published"
    assert called == []


def test_given_hockey_event_when_research_runs_then_source_queries_run_first(conn, monkeypatch):
    _seed(conn)
    queries = []
    monkeypatch.setattr(
        search,
        "search",
        lambda query, limit=5: (queries.append(query), ([], "none"))[1],
    )
    search.fetch_event(conn, "e2")
    assert "site:dailyfaceoff.com" in queries[0]
    assert "site:hockey-reference.com" in queries[1]
    assert "site:naturalstattrick.com" in queries[2]
    assert "site:" not in queries[3]


def test_polymarket_results_are_internal_only(conn, monkeypatch):
    _seed(conn)
    monkeypatch.setattr(
        search,
        "search",
        lambda *a, **k: (
            [{"title": "Market page", "url": "https://polymarket.com/event/nhl-bruins-rangers", "snippet": "x", "published": None}],
            "tavily",
        ),
    )
    search.fetch_event(conn, "e2")
    row = conn.execute("SELECT source, flags FROM evidence WHERE event_id = 'e2'").fetchone()
    assert row["source"] == "polymarket"
    assert "internal" in row["flags"]
    assert source_catalog.SOURCE_BY_ID["polymarket"]["display"] == "internal"


def test_source_catalog_prioritises_sport_specific_feeds():
    tennis = source_catalog.queries_for_event(
        {"sport": "tennis", "home_name": "Player A", "away_name": "Player B"}, limit=3
    )
    assert tennis[0]["source"] == "tennisabstract"
    assert tennis[1]["source"] == "ultimatetennisstatistics"
    assert tennis[2]["source"] == "flashscore"

    esports = source_catalog.queries_for_event(
        {"sport": "esports", "home_name": "Team A", "away_name": "Team B"}, limit=3
    )
    assert [item["source"] for item in esports] == ["liquipedia", "opendota", "hltv"]

    europe = source_catalog.queries_for_event(
        {"sport": "hockey", "region": "Europe", "home_name": "Team A", "away_name": "Team B"}, limit=3
    )
    assert [item["source"] for item in europe] == ["liiga", "shl", "del"]

    australia = source_catalog.queries_for_event(
        {"sport": "hockey", "region": "Australia", "home_name": "Team A", "away_name": "Team B"}, limit=3
    )
    assert australia[0]["source"] == "aihl"


def test_prediction_market_domains_are_internal():
    assert source_catalog.is_internal_url("https://polymarket.com/event/x")
    assert source_catalog.is_internal_url("https://robinhood.com/us/en/prediction-markets/x")
    assert not source_catalog.is_internal_url("https://www.nhl.com/gamecenter/x")
