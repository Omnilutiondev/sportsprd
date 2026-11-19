from __future__ import annotations

from urllib.parse import urlparse

# Product-owner source registry. `display` is "public" when a source may appear
# as a citation, and "internal" when it may inform research but must never be
# shown publicly (for example, prediction-market prices).
SOURCES = (
    {
        "id": "nhl",
        "name": "NHL public API",
        "domains": ("nhl.com", "api-web.nhle.com"),
        "sports": ("hockey",),
        "display": "public",
        "reliability": 0.9,
        "notes": "Schedules, scores, rosters and team summaries.",
    },
    {
        "id": "moneypuck",
        "name": "MoneyPuck",
        "domains": ("moneypuck.com",),
        "sports": ("hockey",),
        "display": "public",
        "reliability": 0.85,
        "notes": "5v5 xG, Corsi and goalie GSAE open data.",
    },
    {
        "id": "puckpedia",
        "name": "PuckPedia",
        "domains": ("puckpedia.com",),
        "sports": ("hockey",),
        "display": "public",
        "reliability": 0.8,
        "notes": "Line combinations, contracts and injury notes; Cloudflare may block automated fetches.",
    },
    {
        "id": "dailyfaceoff",
        "name": "DailyFaceoff",
        "domains": ("dailyfaceoff.com",),
        "sports": ("hockey",),
        "display": "public",
        "reliability": 0.8,
        "notes": "Projected lines, starting goalies and injury news.",
    },
    {
        "id": "naturalstattrick",
        "name": "Natural Stat Trick",
        "domains": ("naturalstattrick.com",),
        "sports": ("hockey",),
        "display": "public",
        "reliability": 0.85,
        "notes": "Advanced 5v5 and special-teams metrics; Cloudflare 403 to automated clients.",
    },
    {
        "id": "hockeyreference",
        "name": "Hockey Reference",
        "domains": ("hockey-reference.com",),
        "sports": ("hockey",),
        "display": "public",
        "reliability": 0.85,
        "notes": "Historical team and player tables, standings and splits.",
    },
    {
        "id": "therundown",
        "name": "TheRundown",
        "domains": ("therundown.io",),
        "sports": ("tennis",),
        "display": "public",
        "reliability": 0.8,
        "notes": "Tennis fixtures and results.",
    },
    {
        "id": "sackmann",
        "name": "Sackmann tennis archive",
        "domains": ("github.com",),
        "sports": ("tennis",),
        "display": "public",
        "reliability": 0.9,
        "notes": "CC BY-NC-SA match archive; results, surface and serve statistics.",
    },
    {
        "id": "tennisabstract",
        "name": "Tennis Abstract",
        "domains": ("tennisabstract.com",),
        "sports": ("tennis",),
        "display": "public",
        "reliability": 0.85,
        "notes": "Surface-speed ratings and player splits; Cloudflare challenge requires a browser fetch.",
    },
    {
        "id": "flashscore",
        "name": "Flashscore",
        "domains": ("flashscore.com",),
        "sports": ("tennis", "hockey", "volleyball", "esports"),
        "display": "public",
        "reliability": 0.7,
        "notes": "Live scores, results and match statistics.",
    },
    {
        "id": "ultimatetennisstatistics",
        "name": "Ultimate Tennis Statistics",
        "domains": ("ultimatetennisstatistics.com",),
        "sports": ("tennis",),
        "display": "public",
        "reliability": 0.8,
        "notes": "Player ratings, surface splits, head-to-head and match logs.",
    },
    {
        "id": "volleybox",
        "name": "Volleybox",
        "domains": ("volleybox.net",),
        "sports": ("volleyball",),
        "display": "public",
        "reliability": 0.75,
        "notes": "Rosters and player profiles; Cloudflare currently blocks automated fetches.",
    },
    {
        "id": "ncaa",
        "name": "NCAA statistics",
        "domains": ("ncaa.com", "ncaa-api.henrygd.me"),
        "sports": ("volleyball",),
        "display": "public",
        "reliability": 0.9,
        "notes": "Team and individual volleyball statistics via the henrygd mirror.",
    },
    {
        "id": "volleymetrics",
        "name": "VolleyMetrics",
        "domains": ("volleymetrics.com",),
        "sports": ("volleyball",),
        "display": "public",
        "reliability": 0.8,
        "notes": "Advanced volleyball metrics via league and federation portals; direct access currently resets.",
    },
    {
        "id": "cev",
        "name": "CEV",
        "domains": ("cev.eu",),
        "sports": ("volleyball",),
        "display": "public",
        "reliability": 0.8,
        "notes": "European volleyball fixtures and rosters.",
    },
    {
        "id": "pandascore",
        "name": "PandaScore",
        "domains": ("pandascore.co",),
        "sports": ("esports",),
        "display": "public",
        "reliability": 0.85,
        "notes": "Dota 2 fixtures, results and series scores.",
    },
    {
        "id": "opendota",
        "name": "OpenDota",
        "domains": ("opendota.com", "api.opendota.com"),
        "sports": ("esports",),
        "display": "public",
        "reliability": 0.85,
        "notes": "Public match details, drafts, objectives and economy.",
    },
    {
        "id": "hltv",
        "name": "HLTV",
        "domains": ("hltv.org",),
        "sports": ("esports",),
        "display": "public",
        "reliability": 0.8,
        "notes": "Counter-Strike 2 results, rankings and match stats; Cloudflare requires a browser fetch.",
    },
    {
        "id": "oracleselixir",
        "name": "Oracle's Elixir",
        "domains": ("oracleselixir.com",),
        "sports": ("esports",),
        "display": "public",
        "reliability": 0.85,
        "notes": "League of Legends pro match CSVs; Cloudflare-protected, GitHub mirrors exist.",
    },
    {
        "id": "liquipedia",
        "name": "Liquipedia",
        "domains": ("liquipedia.net",),
        "sports": ("esports",),
        "display": "public",
        "reliability": 0.8,
        "notes": "Dota 2 fixtures and tournament pages.",
    },
    {
        "id": "aihl",
        "name": "Australian Ice Hockey League",
        "domains": ("theaihl.com",),
        "sports": ("hockey",),
        "display": "public",
        "reliability": 0.8,
        "notes": "AIHL schedule and results; the official site is WAF-protected, results are read from Flashscore.",
    },
    {
        "id": "avsl",
        "name": "Volleyball Australia",
        "domains": ("volleyball.org.au", "superleague.volleyball.org.au"),
        "sports": ("volleyball",),
        "display": "public",
        "reliability": 0.85,
        "notes": "Australian Volleyball Super League fixtures and set scores.",
    },
    {
        "id": "liiga",
        "name": "Liiga",
        "domains": ("liiga.fi",),
        "sports": ("hockey",),
        "display": "public",
        "reliability": 0.85,
        "notes": "Finnish Liiga fixtures, lineups and results.",
    },
    {
        "id": "shl",
        "name": "SHL",
        "domains": ("shl.se",),
        "sports": ("hockey",),
        "display": "public",
        "reliability": 0.85,
        "notes": "Swedish Hockey League fixtures, lineups and results.",
    },
    {
        "id": "del",
        "name": "DEL",
        "domains": ("del.org",),
        "sports": ("hockey",),
        "display": "public",
        "reliability": 0.85,
        "notes": "German DEL fixtures, lineups and results.",
    },
    {
        "id": "polymarket",
        "name": "Polymarket",
        "domains": ("polymarket.com",),
        "sports": ("hockey", "tennis", "volleyball", "esports"),
        "display": "internal",
        "reliability": 0.5,
        "notes": "Prediction-market pages are internal-only. Prices and implied odds never reach the API or UI.",
    },
)

SOURCE_BY_ID = {source["id"]: source for source in SOURCES}

# Pages that quote prices, odds or prediction-market contracts are never public.
INTERNAL_DOMAINS = (
    "polymarket.com",
    "robinhood.com",
    "kalshi.com",
    "draftkings.com",
    "fanduel.com",
    "betmgm.com",
    "caesars.com",
    "bet365.com",
    "pinnacle.com",
)


def is_internal_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == domain or host.endswith("." + domain) for domain in INTERNAL_DOMAINS)

_SITE_QUERIES = {
    "hockey": (
        ("dailyfaceoff", "site:dailyfaceoff.com"),
        ("hockeyreference", "site:hockey-reference.com"),
        ("naturalstattrick", "site:naturalstattrick.com"),
        ("puckpedia", "site:puckpedia.com"),
        ("polymarket", "site:polymarket.com"),
    ),
    "tennis": (
        ("tennisabstract", "site:tennisabstract.com"),
        ("ultimatetennisstatistics", "site:ultimatetennisstatistics.com"),
        ("flashscore", "site:flashscore.com"),
        ("polymarket", "site:polymarket.com"),
    ),
    "volleyball": (
        ("volleybox", "site:volleybox.net"),
        ("ncaa", "site:ncaa.com"),
        ("volleymetrics", "site:volleymetrics.com"),
        ("polymarket", "site:polymarket.com"),
    ),
    "esports": (
        ("liquipedia", "site:liquipedia.net"),
        ("opendota", "site:opendota.com"),
        ("hltv", "site:hltv.org"),
        ("oracleselixir", "site:oracleselixir.com"),
        ("polymarket", "site:polymarket.com"),
    ),
}

_TERMS = {
    "hockey": "injury lineup probable goalie",
    "tennis": "preview injury surface form",
    "volleyball": "preview injury roster form",
    "esports": "preview roster form patch",
}

regional_sites = {
    ("hockey", "Europe"): (
        ("liiga", "site:liiga.fi"),
        ("shl", "site:shl.se"),
        ("del", "site:del.org"),
    ),
    ("hockey", "Australia"): (("aihl", "site:theaihl.com"),),
    ("volleyball", "Australia"): (("avsl", "site:volleyball.org.au"),),
    ("volleyball", "Europe"): (("cev", "site:cev.eu"),),
}


def source_for_url(url: str) -> dict | None:
    host = (urlparse(url).hostname or "").lower()
    for source in SOURCES:
        if any(host == domain or host.endswith("." + domain) for domain in source["domains"]):
            return source
    return None


def queries_for_event(event: dict, limit: int = 3) -> list[dict]:
    sport = event.get("sport")
    away = event.get("away_name") or "away"
    home = event.get("home_name") or "home"
    terms = _TERMS.get(sport, "preview")
    region = event.get("region")
    entries = list(regional_sites.get((sport, region), ())) + list(_SITE_QUERIES.get(sport, ()))
    queries = []
    seen = set()
    for source_id, site in entries:
        if source_id in seen:
            continue
        seen.add(source_id)
        source = SOURCE_BY_ID[source_id]
        queries.append(
            {
                "source": source_id,
                "query": f"{site} {away} {home} {terms}",
                "internal": source["display"] == "internal",
            }
        )
    return queries[:limit]
