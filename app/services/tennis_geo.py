from __future__ import annotations

import re

# Tournament-name prefixes mapped to (region, country). Region is the board
# filter bucket; country is ISO-3166 alpha-2 where known.
TOURNAMENTS: dict[str, tuple[str, str]] = {
    "australian open": ("Australia", "AU"),
    "united cup": ("Australia", "AU"),
    "atp cup": ("Australia", "AU"),
    "brisbane": ("Australia", "AU"),
    "adelaide": ("Australia", "AU"),
    "hobart": ("Australia", "AU"),
    "sydney": ("Australia", "AU"),
    "melbourne": ("Australia", "AU"),
    "canberra": ("Australia", "AU"),
    "perth": ("Australia", "AU"),
    "auckland": ("Australia", "NZ"),
    "wellington": ("Australia", "NZ"),
    "roland garros": ("Europe", "FR"),
    "nitto atp finals": ("Europe", "IT"),
    "atp finals": ("Europe", "IT"),
    "finals turin": ("Europe", "IT"),
    "next gen atp finals": ("Global", "SA"),
    "next gen finals jeddah": ("Global", "SA"),
    "finals riyadh": ("Global", "SA"),
    "wimbledon": ("Europe", "GB"),
    "queen s club": ("Europe", "GB"),
    "eastbourne": ("Europe", "GB"),
    "nottingham": ("Europe", "GB"),
    "birmingham": ("Europe", "GB"),
    "glasgow": ("Europe", "GB"),
    "london": ("Europe", "GB"),
    "indian wells": ("US", "US"),
    "miami": ("US", "US"),
    "us open": ("US", "US"),
    "charleston": ("US", "US"),
    "cleveland": ("US", "US"),
    "delray beach": ("US", "US"),
    "dallas": ("US", "US"),
    "houston": ("US", "US"),
    "washington": ("US", "US"),
    "winston salem": ("US", "US"),
    "newport": ("US", "US"),
    "atlanta": ("US", "US"),
    "san diego": ("US", "US"),
    "los angeles": ("US", "US"),
    "austin": ("US", "US"),
    "charlotte": ("US", "US"),
    "montreal": ("US", "CA"),
    "toronto": ("US", "CA"),
    "vancouver": ("US", "CA"),
    "canada masters": ("US", "CA"),
    "cincinnati": ("US", "US"),
    "monterrey": ("US", "MX"),
    "guadalajara": ("US", "MX"),
    "acapulco": ("US", "MX"),
    "los cabos": ("US", "MX"),
    "merida": ("US", "MX"),
    "rome": ("Europe", "IT"),
    "milan": ("Europe", "IT"),
    "turin": ("Europe", "IT"),
    "florence": ("Europe", "IT"),
    "naples": ("Europe", "IT"),
    "palermo": ("Europe", "IT"),
    "venice": ("Europe", "IT"),
    "parma": ("Europe", "IT"),
    "madrid": ("Europe", "ES"),
    "barcelona": ("Europe", "ES"),
    "mallorca": ("Europe", "ES"),
    "valencia": ("Europe", "ES"),
    "seville": ("Europe", "ES"),
    "monte carlo": ("Europe", "MC"),
    "paris masters": ("Europe", "FR"),
    "paris": ("Europe", "FR"),
    "marseille": ("Europe", "FR"),
    "lyon": ("Europe", "FR"),
    "montpellier": ("Europe", "FR"),
    "metz": ("Europe", "FR"),
    "strasbourg": ("Europe", "FR"),
    "hamburg": ("Europe", "DE"),
    "munich": ("Europe", "DE"),
    "stuttgart": ("Europe", "DE"),
    "halle": ("Europe", "DE"),
    "berlin": ("Europe", "DE"),
    "bad homburg": ("Europe", "DE"),
    "cologne": ("Europe", "DE"),
    "vienna": ("Europe", "AT"),
    "kitzbuhel": ("Europe", "AT"),
    "linz": ("Europe", "AT"),
    "rotterdam": ("Europe", "NL"),
    "amsterdam": ("Europe", "NL"),
    "s hertogenbosch": ("Europe", "NL"),
    "antwerp": ("Europe", "BE"),
    "brussels": ("Europe", "BE"),
    "geneva": ("Europe", "CH"),
    "gstaad": ("Europe", "CH"),
    "basel": ("Europe", "CH"),
    "zurich": ("Europe", "CH"),
    "stockholm": ("Europe", "SE"),
    "bastad": ("Europe", "SE"),
    "copenhagen": ("Europe", "DK"),
    "oslo": ("Europe", "NO"),
    "helsinki": ("Europe", "FI"),
    "prague": ("Europe", "CZ"),
    "ostrava": ("Europe", "CZ"),
    "warsaw": ("Europe", "PL"),
    "budapest": ("Europe", "HU"),
    "bucharest": ("Europe", "RO"),
    "cluj napoca": ("Europe", "RO"),
    "iasi": ("Europe", "RO"),
    "sofia": ("Europe", "BG"),
    "belgrade": ("Europe", "RS"),
    "zagreb": ("Europe", "HR"),
    "umag": ("Europe", "HR"),
    "ljubljana": ("Europe", "SI"),
    "portoroz": ("Europe", "SI"),
    "athens": ("Europe", "GR"),
    "istanbul": ("Europe", "TR"),
    "antalya": ("Europe", "TR"),
    "tel aviv": ("Europe", "IL"),
    "dubai": ("Global", "AE"),
    "abu dhabi": ("Global", "AE"),
    "doha": ("Global", "QA"),
    "riyadh": ("Global", "SA"),
    "jeddah": ("Global", "SA"),
    "beijing": ("Global", "CN"),
    "shanghai": ("Global", "CN"),
    "wuhan": ("Global", "CN"),
    "chengdu": ("Global", "CN"),
    "zhuhai": ("Global", "CN"),
    "guangzhou": ("Global", "CN"),
    "nanchang": ("Global", "CN"),
    "ningbo": ("Global", "CN"),
    "hong kong": ("Global", "HK"),
    "tokyo": ("Global", "JP"),
    "osaka": ("Global", "JP"),
    "seoul": ("Global", "KR"),
    "busan": ("Global", "KR"),
    "almaty": ("Global", "KZ"),
    "astana": ("Global", "KZ"),
    "tashkent": ("Global", "UZ"),
    "bangkok": ("Global", "TH"),
    "singapore": ("Global", "SG"),
    "kuala lumpur": ("Global", "MY"),
    "jakarta": ("Global", "ID"),
    "mumbai": ("Global", "IN"),
    "new delhi": ("Global", "IN"),
    "chennai": ("Global", "IN"),
    "buenos aires": ("Global", "AR"),
    "cordoba": ("Global", "AR"),
    "santiago": ("Global", "CL"),
    "lp open by ind": ("Global", "CL"),
    "copa lp chile": ("Global", "CL"),
    "rio de janeiro": ("Global", "BR"),
    "sao paulo": ("Global", "BR"),
    "bogota": ("Global", "CO"),
    "lima": ("Global", "PE"),
    "montevideo": ("Global", "UY"),
    "quito": ("Global", "EC"),
    "marrakech": ("Global", "MA"),
    "rabat": ("Global", "MA"),
    "monastir": ("Global", "TN"),
    "tunis": ("Global", "TN"),
    "cairo": ("Global", "EG"),
    "lagos": ("Global", "NG"),
    "nairobi": ("Global", "KE"),
}


def _key(value: str) -> str:
    text = (value or "").lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return text.strip()


_KEYS = sorted(TOURNAMENTS, key=len, reverse=True)

EUROPE = {
    "AL", "AD", "AT", "BY", "BE", "BA", "BG", "HR", "CY", "CZ", "DK", "EE", "FI",
    "FR", "DE", "GR", "HU", "IS", "IE", "IT", "LV", "LT", "LU", "MT", "MD", "MC",
    "ME", "NL", "MK", "NO", "PL", "PT", "RO", "RU", "SM", "RS", "SK", "SI", "ES",
    "SE", "CH", "TR", "UA", "GB",
}


def region_for_country(country: str | None) -> tuple[str, str] | None:
    code = (country or "").strip().upper()
    if not code:
        return None
    if code in {"US", "CA", "MX"}:
        return "US", code
    if code in {"AU", "NZ"}:
        return "Australia", code
    if code in EUROPE:
        return "Europe", code
    return "Global", code


def classify(venue: str | None, dynamic: dict[str, tuple[str, str]] | None = None) -> tuple[str, str] | None:
    key = _key(venue or "")
    if not key:
        return None
    if key in TOURNAMENTS:
        return TOURNAMENTS[key]
    for candidate in _KEYS:
        if key.startswith(candidate) or f" {candidate} " in f" {key} ":
            return TOURNAMENTS[candidate]
    if dynamic:
        if key in dynamic:
            return dynamic[key]
        for candidate, geo in dynamic.items():
            if len(candidate) >= 4 and (key.startswith(candidate) or f" {candidate} " in f" {key} "):
                return geo
    return None


def _dynamic_map(conn) -> dict[str, tuple[str, str]]:
    try:
        rows = conn.execute(
            "SELECT name, city, country FROM tennis_tournaments WHERE country IS NOT NULL"
        ).fetchall()
    except Exception:  # noqa: BLE001
        return {}
    out: dict[str, tuple[str, str]] = {}
    for row in rows:
        geo = region_for_country(row["country"])
        if not geo:
            continue
        for value in (row["name"], row["city"]):
            key = _key(value)
            if key:
                out.setdefault(key, geo)
    return out


def refresh_event_geo(conn) -> int:
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(events)")}
    if "venue" not in columns:
        return 0
    dynamic = _dynamic_map(conn)
    rows = conn.execute(
        "SELECT DISTINCT venue FROM events WHERE sport = 'tennis' AND venue IS NOT NULL "
        "AND venue <> '' AND (region IS NULL OR region = 'Global')"
    ).fetchall()
    updated = 0
    for row in rows:
        geo = classify(row["venue"], dynamic)
        if not geo:
            continue
        region, country = geo
        updated += conn.execute(
            "UPDATE events SET region = ?, country = ? WHERE sport = 'tennis' AND venue = ? "
            "AND (region IS NULL OR region = 'Global')",
            (region, country, row["venue"]),
        ).rowcount
    return updated
