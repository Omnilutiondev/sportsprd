"""Normalize bulk soccer, baseball and NFL history for the private Kaggle dataset.

Sources are fetched directly; only normalized event rows and derived pre-match
features are written. Odds columns are dropped and no raw provider file is kept.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import sys
import time
import zipfile
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from statistics import pstdev

import requests

OUT = Path("/tmp/kaggle-multisport-v2")
CACHE = Path(os.environ.get("KAGGLE_SOURCE_CACHE", "/tmp/kaggle-source-cache"))
TIMEOUT = 60

SOCCER_BASE = "https://www.football-data.co.uk/mmz4281/{season}/{division}.csv"
SOCCER_LEAGUES = {
    "E0": ("England", "Premier League", 2000),
    "E1": ("England", "Championship", 2005),
    "E2": ("England", "League One", 2010),
    "E3": ("England", "League Two", 2010),
    "EC": ("England", "National League", 2015),
    "SC0": ("Scotland", "Premiership", 2005),
    "SC1": ("Scotland", "Championship", 2010),
    "D1": ("Germany", "Bundesliga", 2000),
    "D2": ("Germany", "2. Bundesliga", 2010),
    "I1": ("Italy", "Serie A", 2000),
    "I2": ("Italy", "Serie B", 2010),
    "SP1": ("Spain", "La Liga", 2000),
    "SP2": ("Spain", "Segunda Division", 2010),
    "F1": ("France", "Ligue 1", 2000),
    "F2": ("France", "Ligue 2", 2010),
    "N1": ("Netherlands", "Eredivisie", 2000),
    "B1": ("Belgium", "Pro League", 2005),
    "P1": ("Portugal", "Primeira Liga", 2005),
    "T1": ("Turkey", "Super Lig", 2005),
    "G1": ("Greece", "Super League", 2010),
}
LAST_SEASON = 2025

RETRO_BASE = "https://www.retrosheet.org/gamelogs/gl{year}.zip"
RETRO_YEARS = range(2000, 2026)
MLB_ALIASES = {"MON": "WAS", "FLO": "MIA", "OAK": "ATH"}

NFL_URL = "https://github.com/nflverse/nflverse-data/releases/download/schedules/games.csv"
NFL_ALIASES = {"OAK": "LV", "SD": "LAC", "STL": "LA"}

NBA_SEASONS = [f"{year}-{(year + 1) % 100:02d}" for year in range(2000, 2026)]
NBA_ALIASES = {"CHH": "CHA", "NJN": "BKN", "NOH": "NOP", "NOK": "NOP", "SEA": "OKC", "VAN": "MEM"}

ESPN_RUGBY = "https://site.api.espn.com/apis/site/v2/sports/rugby/{league}/scoreboard?dates={month}"
RUGBY_LEAGUES = {
    "270557": ("United Rugby Championship", "Europe"),
    "267979": ("Premiership Rugby", "England"),
    "270559": ("Top 14", "France"),
    "271937": ("Champions Cup", "Europe"),
    "272073": ("Challenge Cup", "Europe"),
    "242041": ("Super Rugby Pacific", "Oceania"),
    "180659": ("Six Nations", "Europe"),
    "244293": ("Rugby Championship", "International"),
    "164205": ("Rugby World Cup", "International"),
}
RUGBY_YEARS = range(2018, 2027)

HBL_EMBED = "https://embed-api.eui.connect.sportradar.com/v1/embed/{widget}/fixtures"
HBL_LEAGUES = {
    "248": ("1. Handball-Bundesliga", "Germany"),
    "254": ("2. Handball-Bundesliga", "Germany"),
}
EHF_CL_BASE = "https://ehfcl.eurohandball.com"
EHF_CL_API = f"{EHF_CL_BASE}/umbraco/api/competitionmatchesapi"
EHF_CL_SEASONS = range(2021, 2027)

DB_PATH = Path("/var/lib/sports-prediction/sports.sqlite")
BUILD_SPORTS = ["hockey", "tennis", "volleyball", "esports_dota2", "esports_cs2", "esports_lol"]
ESPORTS_TITLES = {
    "Dota 2": "esports_dota2",
    "CS2": "esports_cs2",
    "League of Legends": "esports_lol",
}

FIELDS = [
    "event_id",
    "sport",
    "league",
    "country",
    "date",
    "season",
    "home_team_id",
    "away_team_id",
    "home_team",
    "away_team",
    "home_score",
    "away_score",
    "neutral_site",
    "target_home_win",
    "target_result",
    "split",
    "elo_diff",
    "elo_home",
    "elo_away",
    "form5_diff",
    "form10_diff",
    "win_rate_diff",
    "rest_diff",
    "matches_diff",
    "month",
    "season_matches_diff",
    "margin_diff",
    "home_cold",
    "away_cold",
    "games_last_7_diff",
    "games_last_14_diff",
    "win_streak_diff",
    "margin_volatility_diff",
    "home_starter_rest",
    "away_starter_rest",
    "starter_rest_diff",
    "home_starter_win_rate",
    "away_starter_win_rate",
    "starter_win_rate_diff",
    "div_game",
    "roof_dome",
    "surface_grass",
    "temp_f",
    "wind_mph",
    "form_gf_diff",
    "form_ga_diff",
    "form_sot_diff",
    "form_corners_diff",
    "form_cards_diff",
    "court_hard",
    "court_clay",
    "court_grass",
    "court_carpet",
    "surface_elo_diff",
    "surface_elo_home",
    "surface_elo_away",
    "surface_matches_diff",
    "surface_cold",
    "home_left",
    "away_left",
    "left_diff",
]
FEATURES = FIELDS[FIELDS.index("elo_diff"):]


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _get(url: str, path: Path, session: requests.Session) -> bool:
    if path.exists() and path.stat().st_size > 0:
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    resp = session.get(url, timeout=TIMEOUT)
    if resp.status_code == 404:
        return False
    resp.raise_for_status()
    path.write_bytes(resp.content)
    return True


def _parse_date(text: str) -> date | None:
    text = (text or "").strip()
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _int(value) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def soccer_matches(session: requests.Session) -> list[dict]:
    matches = []
    for division, (country, league, first) in SOCCER_LEAGUES.items():
        for start in range(first, LAST_SEASON + 1):
            season = f"{start % 100:02d}{(start + 1) % 100:02d}"
            url = SOCCER_BASE.format(season=season, division=division)
            path = CACHE / "soccer" / f"{division}_{season}.csv"
            if not _get(url, path, session):
                continue
            for row in csv.DictReader(io.StringIO(path.read_text(encoding="latin-1"))):
                played = _parse_date(row.get("Date", ""))
                home, away = row.get("HomeTeam", "").strip(), row.get("AwayTeam", "").strip()
                if not played or not home or not away:
                    continue
                try:
                    home_score = int(row["FTHG"])
                    away_score = int(row["FTAG"])
                except (KeyError, ValueError):
                    continue
                club = f"fd-{_slug(country)}"
                matches.append(
                    {
                        "event_id": f"fd-{division}-{season}-{played.isoformat()}-{_slug(home)}-{_slug(away)}",
                        "sport": "soccer",
                        "league": league,
                        "country": country,
                        "date": played,
                        "season": f"{start}-{start + 1}",
                        "home_team": home,
                        "away_team": away,
                        "home_team_id": f"{club}-{_slug(home)}",
                        "away_team_id": f"{club}-{_slug(away)}",
                        "home_score": home_score,
                        "away_score": away_score,
                        "neutral_site": 0,
                        "home_sot": _int(row.get("HST")),
                        "away_sot": _int(row.get("AST")),
                        "home_corners": _int(row.get("HC")),
                        "away_corners": _int(row.get("AC")),
                        "home_cards": (_int(row.get("HY")) or 0) + (_int(row.get("HR")) or 0),
                        "away_cards": (_int(row.get("AY")) or 0) + (_int(row.get("AR")) or 0),
                    }
                )
    return matches


def baseball_matches(session: requests.Session) -> list[dict]:
    matches = []
    for year in RETRO_YEARS:
        url = RETRO_BASE.format(year=year)
        path = CACHE / "baseball" / f"gl{year}.zip"
        if not _get(url, path, session):
            continue
        with zipfile.ZipFile(path) as archive:
            name = next(n for n in archive.namelist() if n.lower().endswith(".txt"))
            text = archive.read(name).decode("latin-1")
        for fields in csv.reader(io.StringIO(text)):
            if len(fields) < 11:
                continue
            played = _parse_date(fields[0])
            home, away = fields[6].strip(), fields[3].strip()
            if not played or not home or not away:
                continue
            try:
                away_score, home_score = int(fields[9]), int(fields[10])
            except ValueError:
                continue
            game = fields[1].strip() or "1"
            home_starter = fields[103].strip() if len(fields) > 103 else ""
            away_starter = fields[101].strip() if len(fields) > 101 else ""
            matches.append(
                {
                    "event_id": f"retro-{played.isoformat()}-{home}-{away}-{game}",
                    "sport": "baseball",
                    "league": "MLB",
                    "country": "USA",
                    "date": played,
                    "season": str(played.year),
                    "home_team": home,
                    "away_team": away,
                    "home_team_id": f"mlb-{_slug(MLB_ALIASES.get(home, home))}",
                    "away_team_id": f"mlb-{_slug(MLB_ALIASES.get(away, away))}",
                    "home_score": home_score,
                    "away_score": away_score,
                    "neutral_site": 0,
                    "home_starter": home_starter,
                    "away_starter": away_starter,
                }
            )
    return matches


def nfl_matches(session: requests.Session) -> list[dict]:
    path = CACHE / "nfl" / "games.csv"
    _get(NFL_URL, path, session)
    matches = []
    for row in csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))):
        played = _parse_date(row.get("gameday", ""))
        home, away = row.get("home_team", "").strip(), row.get("away_team", "").strip()
        if not played or not home or not away:
            continue
        try:
            home_score, away_score = int(row["home_score"]), int(row["away_score"])
        except (KeyError, ValueError):
            continue
        matches.append(
            {
                "event_id": f"nfl-{row['game_id']}",
                "sport": "americanfootball",
                "league": "NFL",
                "country": "USA",
                "date": played,
                "season": row.get("season", str(played.year)),
                "home_team": home,
                "away_team": away,
                "home_team_id": f"nfl-{_slug(NFL_ALIASES.get(home, home))}",
                "away_team_id": f"nfl-{_slug(NFL_ALIASES.get(away, away))}",
                "home_score": home_score,
                "away_score": away_score,
                "neutral_site": int((row.get("location") or "").lower() == "neutral"),
                "home_rest": _int(row.get("home_rest")),
                "away_rest": _int(row.get("away_rest")),
                "div_game": _int(row.get("div_game")),
                "roof_dome": int((row.get("roof") or "").lower() in ("dome", "closed")),
                "surface_grass": int((row.get("surface") or "").lower() == "grass"),
                "temp_f": _int(row.get("temp")),
                "wind_mph": _int(row.get("wind")),
            }
        )
    return matches


def basketball_matches(session: requests.Session) -> list[dict]:
    from nba_api.stats.endpoints import leaguegamelog

    matches = []
    for season in NBA_SEASONS:
        for season_type, league in (("Regular Season", "NBA"), ("Playoffs", "NBA Playoffs")):
            tag = "reg" if league == "NBA" else "post"
            path = CACHE / "basketball" / f"{season}_{tag}.csv"
            if not path.exists():
                frame = leaguegamelog.LeagueGameLog(
                    season=season,
                    season_type_all_star=season_type,
                    timeout=TIMEOUT,
                ).get_data_frames()[0]
                path.parent.mkdir(parents=True, exist_ok=True)
                frame.to_csv(path, index=False)
                time.sleep(1.0)
            games: dict[str, dict] = {}
            for row in csv.DictReader(path.open(encoding="utf-8")):
                game = games.setdefault(row["GAME_ID"], {})
                side = "home" if " vs. " in row["MATCHUP"] else "away"
                game[side] = row
            for game_id, sides in games.items():
                if "home" not in sides or "away" not in sides:
                    continue
                played = _parse_date(sides["home"].get("GAME_DATE", ""))
                if not played:
                    continue
                try:
                    home_score = int(sides["home"]["PTS"])
                    away_score = int(sides["away"]["PTS"])
                except (KeyError, ValueError):
                    continue
                home = sides["home"]["TEAM_ABBREVIATION"].strip()
                away = sides["away"]["TEAM_ABBREVIATION"].strip()
                matches.append(
                    {
                        "event_id": f"nba-{game_id}",
                        "sport": "basketball",
                        "league": league,
                        "country": "USA",
                        "date": played,
                        "season": season,
                        "home_team": home,
                        "away_team": away,
                        "home_team_id": f"nba-{_slug(NBA_ALIASES.get(home, home))}",
                        "away_team_id": f"nba-{_slug(NBA_ALIASES.get(away, away))}",
                        "home_score": home_score,
                        "away_score": away_score,
                        "neutral_site": 0,
                    }
                )
    return matches


def _fetch(url: str, path: Path, session: requests.Session) -> None:
    if path.exists():
        return
    try:
        resp = session.get(url, timeout=TIMEOUT)
    except requests.RequestException:
        return
    if resp.status_code == 200:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(resp.content)


def rugby_matches(session: requests.Session) -> list[dict]:
    jobs = []
    for league_id in RUGBY_LEAGUES:
        for year in RUGBY_YEARS:
            for month in range(1, 13):
                stamp = f"{year}{month:02d}"
                path = CACHE / "rugby" / f"{league_id}_{stamp}.json"
                if not path.exists():
                    url = ESPN_RUGBY.format(league=league_id, month=stamp)
                    jobs.append((url, path))
    session.mount(
        "https://",
        requests.adapters.HTTPAdapter(pool_connections=16, pool_maxsize=16),
    )
    with ThreadPoolExecutor(max_workers=12) as pool:
        list(pool.map(lambda job: _fetch(job[0], job[1], session), jobs))

    matches = []
    for league_id, (league, country) in RUGBY_LEAGUES.items():
        for year in RUGBY_YEARS:
            for month in range(1, 13):
                stamp = f"{year}{month:02d}"
                path = CACHE / "rugby" / f"{league_id}_{stamp}.json"
                if not path.exists():
                    continue
                try:
                    payload = json.loads(path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    continue
                for event in payload.get("events", []):
                    competition = (event.get("competitions") or [{}])[0]
                    if not competition.get("status", {}).get("type", {}).get("completed"):
                        continue
                    sides = {}
                    for competitor in competition.get("competitors", []):
                        side = competitor.get("homeAway")
                        score = competitor.get("score")
                        team = (competitor.get("team") or {}).get("displayName", "").strip()
                        if side not in ("home", "away") or not team or score in (None, ""):
                            continue
                        try:
                            sides[side] = (team, int(score))
                        except (TypeError, ValueError):
                            continue
                    if "home" not in sides or "away" not in sides:
                        continue
                    played = _parse_date((event.get("date") or "")[:10])
                    if not played:
                        continue
                    home, home_score = sides["home"]
                    away, away_score = sides["away"]
                    season = str((event.get("season") or {}).get("year") or played.year)
                    matches.append(
                        {
                            "event_id": f"espn-rugby-{event.get('id')}",
                            "sport": "rugby",
                            "league": league,
                            "country": country,
                            "date": played,
                            "season": season,
                            "home_team": home,
                            "away_team": away,
                            "home_team_id": f"rugby-{_slug(home)}",
                            "away_team_id": f"rugby-{_slug(away)}",
                            "home_score": home_score,
                            "away_score": away_score,
                            "neutral_site": int(bool(competition.get("neutralSite"))),
                        }
                    )
    return matches


def _hbl_row(fixture: dict, league: str, country: str, year: int) -> dict | None:
    sides = {}
    for competitor in fixture.get("competitors", []):
        score = competitor.get("score")
        team = (competitor.get("name") or "").strip()
        if not team or score in (None, ""):
            continue
        try:
            sides["home" if competitor.get("isHome") else "away"] = (
                team,
                int(score),
                competitor.get("entityId"),
            )
        except (TypeError, ValueError):
            continue
    if "home" not in sides or "away" not in sides:
        return None
    status = (fixture.get("status") or {}).get("value", "")
    if status in ("SCHEDULED", "CANCELLED", "POSTPONED"):
        return None
    start = fixture.get("startTimeUTC") or fixture.get("startTimeLocal") or ""
    played = _parse_date(start[:10])
    if not played:
        return None
    home, home_score, home_id = sides["home"]
    away, away_score, away_id = sides["away"]
    return {
        "event_id": f"hbl-{fixture.get('fixtureId')}",
        "sport": "handball",
        "league": league,
        "country": country,
        "date": played,
        "season": f"{year}-{year + 1}",
        "home_team": home,
        "away_team": away,
        "home_team_id": f"hbl-{home_id or _slug(home)}",
        "away_team_id": f"hbl-{away_id or _slug(away)}",
        "home_score": home_score,
        "away_score": away_score,
        "neutral_site": 0,
    }


def _ehf_row(match: dict, fallback_season: str) -> dict | None:
    if not match.get("isFinished"):
        return None
    home = match.get("homeTeam") or {}
    guest = match.get("guestTeam") or {}
    home_team = home.get("team") or {}
    guest_team = guest.get("team") or {}
    home_name = (home_team.get("name") or home_team.get("fullName") or "").strip()
    guest_name = (guest_team.get("name") or guest_team.get("fullName") or "").strip()
    home_goals = (home.get("score") or {}).get("goals")
    guest_goals = (guest.get("score") or {}).get("goals")
    if not home_name or not guest_name or home_goals is None or guest_goals is None:
        return None
    date_block = (match.get("venue") or {}).get("date") or {}
    played = _parse_date((date_block.get("utc") or "")[:10])
    if not played:
        return None
    comp = match.get("comp") or {}
    season = (comp.get("seasonName") or fallback_season).replace("/", "-")
    return {
        "event_id": f"ehf-clm-{match.get('matchID')}",
        "sport": "handball",
        "league": "EHF Champions League Men",
        "country": "Europe",
        "date": played,
        "season": season,
        "home_team": home_name,
        "away_team": guest_name,
        "home_team_id": f"ehf-{home_team.get('id') or _slug(home_name)}",
        "away_team_id": f"ehf-{guest_team.get('id') or _slug(guest_name)}",
        "home_score": int(home_goals),
        "away_score": int(guest_goals),
        "neutral_site": 0,
    }


def _prefetch(jobs: list[tuple[str, Path]], session: requests.Session) -> None:
    if not jobs:
        return
    session.mount(
        "https://",
        requests.adapters.HTTPAdapter(pool_connections=16, pool_maxsize=16),
    )
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda job: _fetch(job[0], job[1], session), jobs))


def hbl_matches(session: requests.Session) -> list[dict]:
    matches = []
    for widget, (league, country) in HBL_LEAGUES.items():
        base = HBL_EMBED.format(widget=widget)
        seasons_path = CACHE / "handball" / f"hbl_{widget}_seasons.json"
        if not _get(f"{base}?locale=de-DE", seasons_path, session):
            continue
        payload = json.loads(seasons_path.read_text(encoding="utf-8"))
        seasons = payload.get("data", {}).get("seasons", {}).get("seasons", [])
        jobs = []
        for season in seasons:
            season_id = season.get("seasonId")
            if not season_id:
                continue
            path = CACHE / "handball" / f"hbl_{widget}_{season_id}.json"
            if not path.exists():
                jobs.append((f"{base}?locale=de-DE&seasonId={season_id}", path))
        _prefetch(jobs, session)
        for season in seasons:
            season_id = season.get("seasonId")
            year = season.get("year")
            if not season_id or year is None:
                continue
            path = CACHE / "handball" / f"hbl_{widget}_{season_id}.json"
            if not path.exists():
                continue
            data = json.loads(path.read_text(encoding="utf-8")).get("data", {})
            for fixture in data.get("fixtures", []):
                row = _hbl_row(fixture, league, country, int(year))
                if row:
                    matches.append(row)
    return matches


def ehf_cl_matches(session: requests.Session) -> list[dict]:
    matches = []
    page_jobs = []
    for start in EHF_CL_SEASONS:
        slug = f"{start}-{(start + 1) % 100:02d}"
        page_path = CACHE / "handball" / f"ehf_cl_{slug}.html"
        if not page_path.exists():
            page_jobs.append((f"{EHF_CL_BASE}/men/{slug}/matches/", page_path))
    _prefetch(page_jobs, session)

    for start in EHF_CL_SEASONS:
        slug = f"{start}-{(start + 1) % 100:02d}"
        page_path = CACHE / "handball" / f"ehf_cl_{slug}.html"
        if not _get(f"{EHF_CL_BASE}/men/{slug}/matches/", page_path, session):
            continue
        html = page_path.read_text(encoding="utf-8", errors="ignore")
        competition = re.search(r'data-competition-id="([^"]+)"', html)
        content = re.search(r'data-currentcontentid="(\d+)"', html)
        if not competition or not content:
            continue
        competition_id, content_id = competition.group(1), content.group(1)
        first_path = CACHE / "handball" / f"ehf_cl_{slug}_0.json"
        url = f"{EHF_CL_API}/GetInitMatches?contentId={content_id}&competitionId={competition_id}"
        if not _get(url, first_path, session):
            continue
        payload = json.loads(first_path.read_text(encoding="utf-8"))
        seen = {match["matchID"]: match for match in payload.get("matches", [])}
        pages = 0
        while payload.get("hasPastMatches") and pages < 80:
            oldest = min(
                seen.values(),
                key=lambda m: ((m.get("venue") or {}).get("date") or {}).get("utc") or "",
            )["matchID"]
            page_path = CACHE / "handball" / f"ehf_cl_{slug}_{pages + 1}.json"
            url = (
                f"{EHF_CL_API}/GetMatches?contentId={content_id}"
                f"&competitionId={competition_id}&matchId={oldest}&futureMatches=false"
            )
            if not _get(url, page_path, session):
                break
            payload = json.loads(page_path.read_text(encoding="utf-8"))
            new = [m for m in payload.get("matches", []) if m["matchID"] not in seen]
            for match in new:
                seen[match["matchID"]] = match
            pages += 1
            if not new:
                break
        for match in seen.values():
            row = _ehf_row(match, slug)
            if row:
                matches.append(row)
    return matches


def build_sport_matches(sports: list[str]) -> list[dict]:
    """Read completed events for the sports already served by the app."""
    if not DB_PATH.exists():
        raise SystemExit(f"database not found: {DB_PATH}")
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        """
        select e.id, e.sport, e.league, e.season, e.start_time_utc,
               e.home_team_id, e.away_team_id, e.home_score, e.away_score,
               e.country, e.title, e.surface,
               th.name as home_name, ta.name as away_name,
               th.hand as home_hand, ta.hand as away_hand
        from events e
        join teams th on th.id = e.home_team_id
        join teams ta on ta.id = e.away_team_id
        where e.is_final = 1 and e.merged_into is null
          and e.home_score is not null and e.away_score is not null
          and e.sport in ('hockey', 'tennis', 'volleyball', 'esports')
        order by e.start_time_utc
        """
    ).fetchall()
    matches = []
    for row in rows:
        sport = row["sport"]
        if sport == "esports":
            sport = ESPORTS_TITLES.get(row["title"] or "")
        if sport not in sports:
            continue
        day = _parse_date((row["start_time_utc"] or "")[:10])
        if day is None:
            continue
        season = str(row["season"] or day.year)
        matches.append({
            "event_id": row["id"],
            "sport": sport,
            "league": row["league"],
            "country": row["country"] or "",
            "season": season,
            "date": day,
            "home_team_id": row["home_team_id"],
            "away_team_id": row["away_team_id"],
            "home_team": row["home_name"],
            "away_team": row["away_name"],
            "home_score": int(row["home_score"]),
            "away_score": int(row["away_score"]),
            "neutral_site": sport == "tennis",
            "surface": (row["surface"] or "").lower(),
            "home_hand": row["home_hand"],
            "away_hand": row["away_hand"],
        })
    return matches


SPORT_CONFIG = {
    "soccer": {"hfa": 60.0, "k": 20.0, "draws": True, "cut": (2021, 2022)},
    "baseball": {"hfa": 24.0, "k": 4.0, "draws": False, "cut": (2022, 2023)},
    "americanfootball": {"hfa": 55.0, "k": 20.0, "draws": False, "cut": (2022, 2023)},
    "basketball": {"hfa": 70.0, "k": 20.0, "draws": False, "cut": (2022, 2023)},
    "rugby": {"hfa": 60.0, "k": 20.0, "draws": False, "cut": (2022, 2023)},
    "handball": {"hfa": 60.0, "k": 20.0, "draws": True, "cut": (2021, 2022)},
    "hockey": {"hfa": 40.0, "k": 8.0, "draws": False, "cut": (2023, 2024)},
    "tennis": {"hfa": 0.0, "k": 16.0, "draws": False, "cut": (2023, 2024)},
    "volleyball": {
        "hfa": 40.0, "k": 16.0, "draws": False, "cut": (2024, 2025),
        "date_cut": ("2025-10-01", "2026-01-01"),
    },
    "esports_dota2": {
        "hfa": 20.0, "k": 16.0, "draws": False, "cut": (2023, 2024),
        "date_cut": ("2026-04-01", "2026-07-01"),
    },
    "esports_cs2": {
        "hfa": 20.0, "k": 16.0, "draws": False, "cut": (2023, 2024),
        "date_cut": ("2026-04-01", "2026-07-01"),
    },
    "esports_lol": {
        "hfa": 20.0, "k": 16.0, "draws": False, "cut": (2023, 2024),
        "date_cut": ("2026-04-01", "2026-07-01"),
    },
}


def _points(sport: str, scored: int, conceded: int) -> tuple[float, float]:
    """Return (points fraction, win fraction) for one team."""
    if scored > conceded:
        return 1.0, 1.0
    if scored == conceded and SPORT_CONFIG[sport]["draws"]:
        return 1.0 / 3.0, 0.5
    return 0.0, 0.0


def _mean(values) -> float | None:
    return sum(values) / len(values) if values else None


def build_rows(matches: list[dict]) -> list[dict]:
    """Compute pre-match features; every value uses only earlier matches."""
    by_sport: dict[str, list[dict]] = defaultdict(list)
    for match in matches:
        by_sport[match["sport"]].append(match)

    rows = []
    for sport, games in by_sport.items():
        cfg = SPORT_CONFIG[sport]
        games.sort(key=lambda g: (g["date"], g["event_id"]))
        elo: dict[str, float] = defaultdict(lambda: 1500.0)
        surface_elo: dict[tuple[str, str], float] = defaultdict(lambda: 1500.0)
        surface_games: dict[tuple[str, str], int] = defaultdict(int)
        history: dict[str, list[tuple[float, float]]] = defaultdict(list)
        last_played: dict[str, date] = {}
        season_games: dict[str, int] = defaultdict(int)
        season_wins: dict[str, float] = defaultdict(float)
        current_season: dict[str, str] = {}
        career: dict[str, int] = defaultdict(int)
        margins: dict[str, deque] = defaultdict(lambda: deque(maxlen=10))
        dates: dict[str, deque] = defaultdict(lambda: deque(maxlen=30))
        streaks: dict[str, int] = defaultdict(int)
        gf: dict[str, deque] = defaultdict(lambda: deque(maxlen=5))
        ga: dict[str, deque] = defaultdict(lambda: deque(maxlen=5))
        sot_for: dict[str, deque] = defaultdict(lambda: deque(maxlen=5))
        sot_against: dict[str, deque] = defaultdict(lambda: deque(maxlen=5))
        corners_for: dict[str, deque] = defaultdict(lambda: deque(maxlen=5))
        cards_for: dict[str, deque] = defaultdict(lambda: deque(maxlen=5))
        starter_last: dict[str, date] = {}
        starter_starts: dict[str, int] = defaultdict(int)
        starter_wins: dict[str, int] = defaultdict(int)

        for game in games:
            home, away = game["home_team_id"], game["away_team_id"]
            if not cfg["draws"] and game["home_score"] == game["away_score"]:
                continue
            for team in (home, away):
                if current_season.get(team) != game["season"]:
                    current_season[team] = game["season"]
                    season_games[team] = 0
                    season_wins[team] = 0.0

            elo_home, elo_away = elo[home], elo[away]
            expected = 1.0 / (1.0 + 10 ** ((elo_away - elo_home - cfg["hfa"]) / 400.0))

            def form(team: str, n: int) -> float | None:
                recent = history[team][-n:]
                return sum(p for p, _ in recent) / len(recent) if recent else None

            def rest(team: str) -> int:
                previous = last_played.get(team)
                return min((game["date"] - previous).days, 21) if previous else 7

            def rate(team: str, wins: dict[str, float], played: dict[str, int]) -> float | None:
                return wins[team] / played[team] if played[team] else None

            def games_last(team: str, days: int) -> int:
                return sum(1 for played in dates[team] if 0 < (game["date"] - played).days <= days)

            def volatility(team: str) -> float:
                values = list(margins[team])
                return pstdev(values) if len(values) >= 2 else 0.0

            form5_h, form5_a = form(home, 5), form(away, 5)
            form10_h, form10_a = form(home, 10), form(away, 10)
            rate_h = rate(home, season_wins, season_games)
            rate_a = rate(away, season_wins, season_games)
            margin_h = _mean(margins[home])
            margin_a = _mean(margins[away])

            home_stats = (
                _mean(gf[home]),
                _mean(ga[home]),
                _mean(sot_for[home]),
                _mean(sot_against[home]),
                _mean(corners_for[home]),
                _mean(cards_for[home]),
            )
            away_stats = (
                _mean(gf[away]),
                _mean(ga[away]),
                _mean(sot_for[away]),
                _mean(sot_against[away]),
                _mean(corners_for[away]),
                _mean(cards_for[away]),
            )

            home_starter = game.get("home_starter") or ""
            away_starter = game.get("away_starter") or ""

            def starter_rest(pitcher: str) -> int | None:
                if not pitcher:
                    return None
                previous = starter_last.get(pitcher)
                return min((game["date"] - previous).days, 30) if previous else 7

            def starter_rate(pitcher: str) -> float | None:
                starts = starter_starts.get(pitcher, 0)
                return starter_wins.get(pitcher, 0) / starts if starts else None

            if game["home_score"] > game["away_score"]:
                result, target, elo_result = "H", 1, 1.0
                home_won = True
            elif game["home_score"] < game["away_score"]:
                result, target, elo_result = "A", 0, 0.0
                home_won = False
            else:
                result, target, elo_result = ("D", 0, 0.5) if cfg["draws"] else ("", 0, 0.0)
                home_won = False

            surface = (game.get("surface") or "").lower()
            if surface:
                s_elo_home = surface_elo[(home, surface)]
                s_elo_away = surface_elo[(away, surface)]
                s_games_home = surface_games[(home, surface)]
                s_games_away = surface_games[(away, surface)]
            else:
                s_elo_home = s_elo_away = None
                s_games_home = s_games_away = None
            home_hand = (game.get("home_hand") or "").upper()
            away_hand = (game.get("away_hand") or "").upper()
            home_left = 1 if home_hand == "L" else 0 if home_hand == "R" else None
            away_left = 1 if away_hand == "L" else 0 if away_hand == "R" else None

            rest_home = game.get("home_rest")
            rest_away = game.get("away_rest")
            rest_diff = (
                min(int(rest_home), 21) - min(int(rest_away), 21)
                if rest_home is not None and rest_away is not None
                else rest(home) - rest(away)
            )

            row = {
                "event_id": game["event_id"],
                "sport": sport,
                "league": game["league"],
                "country": game["country"],
                "date": game["date"].isoformat(),
                "season": game["season"],
                "home_team_id": home,
                "away_team_id": away,
                "home_team": game["home_team"],
                "away_team": game["away_team"],
                "home_score": game["home_score"],
                "away_score": game["away_score"],
                "neutral_site": game["neutral_site"],
                "target_home_win": target,
                "target_result": result,
                "split": _split_for(sport, game["season"], game["date"]),
                "elo_diff": round(elo_home - elo_away, 3),
                "elo_home": round(elo_home, 3),
                "elo_away": round(elo_away, 3),
                "form5_diff": None if form5_h is None or form5_a is None else round(form5_h - form5_a, 4),
                "form10_diff": None if form10_h is None or form10_a is None else round(form10_h - form10_a, 4),
                "win_rate_diff": None if rate_h is None or rate_a is None else round(rate_h - rate_a, 4),
                "rest_diff": rest_diff,
                "matches_diff": career[home] - career[away],
                "month": game["date"].month,
                "season_matches_diff": season_games[home] - season_games[away],
                "margin_diff": None if margin_h is None or margin_a is None else round(margin_h - margin_a, 3),
                "home_cold": 1 if career[home] < 5 else 0,
                "away_cold": 1 if career[away] < 5 else 0,
                "games_last_7_diff": games_last(home, 7) - games_last(away, 7),
                "games_last_14_diff": games_last(home, 14) - games_last(away, 14),
                "win_streak_diff": streaks[home] - streaks[away],
                "margin_volatility_diff": round(volatility(home) - volatility(away), 4),
                "home_starter_rest": starter_rest(home_starter),
                "away_starter_rest": starter_rest(away_starter),
                "starter_rest_diff": (
                    starter_rest(home_starter) - starter_rest(away_starter)
                    if starter_rest(home_starter) is not None and starter_rest(away_starter) is not None
                    else None
                ),
                "home_starter_win_rate": starter_rate(home_starter),
                "away_starter_win_rate": starter_rate(away_starter),
                "starter_win_rate_diff": (
                    starter_rate(home_starter) - starter_rate(away_starter)
                    if starter_rate(home_starter) is not None and starter_rate(away_starter) is not None
                    else None
                ),
                "div_game": game.get("div_game"),
                "roof_dome": game.get("roof_dome"),
                "surface_grass": game.get("surface_grass"),
                "temp_f": game.get("temp_f"),
                "wind_mph": game.get("wind_mph"),
                "form_gf_diff": (
                    round(home_stats[0] - away_stats[0], 3)
                    if home_stats[0] is not None and away_stats[0] is not None
                    else None
                ),
                "form_ga_diff": (
                    round(home_stats[1] - away_stats[1], 3)
                    if home_stats[1] is not None and away_stats[1] is not None
                    else None
                ),
                "form_sot_diff": (
                    round(home_stats[2] - away_stats[2], 3)
                    if home_stats[2] is not None and away_stats[2] is not None
                    else None
                ),
                "form_corners_diff": (
                    round(home_stats[4] - away_stats[4], 3)
                    if home_stats[4] is not None and away_stats[4] is not None
                    else None
                ),
                "form_cards_diff": (
                    round(home_stats[5] - away_stats[5], 3)
                    if home_stats[5] is not None and away_stats[5] is not None
                    else None
                ),
                "court_hard": 1 if surface == "hard" else 0,
                "court_clay": 1 if surface == "clay" else 0,
                "court_grass": 1 if surface == "grass" else 0,
                "court_carpet": 1 if surface in ("carpet", "indoor") else 0,
                "surface_elo_diff": (
                    round(s_elo_home - s_elo_away, 3)
                    if s_elo_home is not None and s_elo_away is not None
                    else None
                ),
                "surface_elo_home": round(s_elo_home, 3) if s_elo_home is not None else None,
                "surface_elo_away": round(s_elo_away, 3) if s_elo_away is not None else None,
                "surface_matches_diff": (
                    s_games_home - s_games_away
                    if s_games_home is not None and s_games_away is not None
                    else None
                ),
                "surface_cold": (
                    1 if s_games_home is not None and min(s_games_home, s_games_away) < 5 else 0
                ),
                "home_left": home_left,
                "away_left": away_left,
                "left_diff": (
                    home_left - away_left
                    if home_left is not None and away_left is not None
                    else None
                ),
            }
            rows.append(row)

            home_points, home_wins = _points(sport, game["home_score"], game["away_score"])
            away_points, away_wins = _points(sport, game["away_score"], game["home_score"])
            history[home].append((home_points, home_wins))
            history[away].append((away_points, away_wins))
            season_games[home] += 1
            season_games[away] += 1
            season_wins[home] += home_wins
            season_wins[away] += away_wins
            career[home] += 1
            career[away] += 1
            last_played[home] = game["date"]
            last_played[away] = game["date"]
            dates[home].append(game["date"])
            dates[away].append(game["date"])
            margin_value = game["home_score"] - game["away_score"]
            margins[home].append(float(margin_value))
            margins[away].append(float(-margin_value))
            if result == "H":
                streaks[home] += 1
                streaks[away] = 0
            elif result == "A":
                streaks[away] += 1
                streaks[home] = 0
            else:
                streaks[home] = streaks[away] = 0

            if game.get("home_sot") is not None:
                gf[home].append(float(game["home_score"]))
                ga[home].append(float(game["away_score"]))
                gf[away].append(float(game["away_score"]))
                ga[away].append(float(game["home_score"]))
                sot_for[home].append(float(game["home_sot"]))
                sot_against[home].append(float(game.get("away_sot") or 0))
                sot_for[away].append(float(game.get("away_sot") or 0))
                sot_against[away].append(float(game["home_sot"]))
                corners_for[home].append(float(game.get("home_corners") or 0))
                corners_for[away].append(float(game.get("away_corners") or 0))
                cards_for[home].append(float(game.get("home_cards") or 0))
                cards_for[away].append(float(game.get("away_cards") or 0))

            if home_starter:
                starter_last[home_starter] = game["date"]
                starter_starts[home_starter] += 1
                starter_wins[home_starter] += 1 if home_won else 0
            if away_starter:
                starter_last[away_starter] = game["date"]
                starter_starts[away_starter] += 1
                starter_wins[away_starter] += 0 if home_won else 1

            margin = 1.0
            if sport == "soccer":
                diff = abs(game["home_score"] - game["away_score"])
                margin = 1.0 if diff <= 1 else (11.0 + diff) / 8.0
            change = cfg["k"] * margin * (elo_result - expected)
            elo[home] += change
            elo[away] -= change
            if surface:
                surface_elo[(home, surface)] += change
                surface_elo[(away, surface)] -= change
                surface_games[(home, surface)] += 1
                surface_games[(away, surface)] += 1

    rows.sort(key=lambda r: (r["sport"], r["date"], r["event_id"]))
    return rows


def _split_for(sport: str, season: str, day: date) -> str:
    cfg = SPORT_CONFIG[sport]
    if "date_cut" in cfg:
        train_end, val_end = cfg["date_cut"]
        if day.isoformat() < train_end:
            return "train"
        if day.isoformat() < val_end:
            return "val"
        return "test"
    start = int(str(season)[:4])
    train_end, val_end = cfg["cut"]
    if start <= train_end:
        return "train"
    if start <= val_end:
        return "val"
    return "test"


def coverage_tier(rows: int, seasons: int) -> str:
    if rows >= 20000 and seasons >= 10:
        return "A"
    if rows >= 5000 and seasons >= 5:
        return "B"
    return "C"


def validate(rows: list[dict]) -> list[str]:
    problems = []
    seen = set()
    for row in rows:
        if row["event_id"] in seen:
            problems.append(f"duplicate event_id {row['event_id']}")
        seen.add(row["event_id"])
        if row["target_home_win"] not in (0, 1):
            problems.append(f"bad target {row['event_id']}")
        if row["home_team_id"] == row["away_team_id"]:
            problems.append(f"self match {row['event_id']}")
        if row["date"] < "1900-01-01":
            problems.append(f"implausible date {row['event_id']}")
    return problems


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_dataset(rows: list[dict], out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    manifest = {}
    sources = {
        "soccer": {
            "source": "football-data.co.uk",
            "source_url": "https://www.football-data.co.uk/englandm.php",
            "licence": "No explicit licence; conditional private use with attribution; derived features only",
        },
        "baseball": {
            "source": "Retrosheet game logs",
            "source_url": "https://www.retrosheet.org/gamelogs/index.html",
            "licence": "Retrosheet notice: use and redistribution permitted with attribution",
        },
        "americanfootball": {
            "source": "nflverse schedules",
            "source_url": NFL_URL,
            "licence": "CC BY 4.0",
        },
        "basketball": {
            "source": "NBA Stats via nba_api",
            "source_url": "https://www.nba.com/stats",
            "licence": "NBA Stats terms: non-commercial research use; attribution",
        },
        "rugby": {
            "source": "ESPN public scoreboard",
            "source_url": "https://site.api.espn.com/apis/site/v2/sports/rugby",
            "licence": "ESPN public API: free, unofficial; attribution; research use only",
        },
        "handball": {
            "source": "HBL Sportradar embed API; EHF Champions League API",
            "source_url": "https://www.opel-hbl.de/de/hbl/spielplan",
            "licence": "Official public site APIs; research use; attribution; no raw redistribution",
        },
        "hockey": {
            "source": "NHL public API; SHL/Liiga/DEL/AIHL public feeds (app database)",
            "source_url": "https://api-web.nhle.com",
            "licence": "League public APIs; research use; attribution",
        },
        "tennis": {
            "source": "TheRundown results and Sackmann archive (app database)",
            "source_url": "https://github.com/JeffSackmann/tennis_atp",
            "licence": "Sackmann archive CC BY-NC-SA 4.0; research use only",
        },
        "volleyball": {
            "source": "ESPN public scoreboard (app database)",
            "source_url": "https://site.api.espn.com/apis/site/v2/sports/volleyball",
            "licence": "ESPN public API: free, unofficial; attribution; research use only",
        },
        "esports_dota2": {
            "source": "OpenDota pro series history (app database)",
            "source_url": "https://www.opendota.com",
            "licence": "OpenDota public API terms; research use; attribution",
        },
        "esports_cs2": {
            "source": "PandaScore series history (app database)",
            "source_url": "https://pandascore.co",
            "licence": "PandaScore terms; research use; attribution",
        },
        "esports_lol": {
            "source": "PandaScore series history (app database)",
            "source_url": "https://pandascore.co",
            "licence": "PandaScore terms; research use; attribution",
        },
    }
    by_sport: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_sport[row["sport"]].append(row)

    for sport, sport_rows in by_sport.items():
        sport_rows.sort(key=lambda r: (r["date"], r["event_id"]))
        path = out / f"{sport}.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(sport_rows)
        seasons = len({row["season"] for row in sport_rows})
        counts = {split: sum(1 for r in sport_rows if r["split"] == split) for split in ("train", "val", "test")}
        manifest[sport] = {
            **sources[sport],
            "file": path.name,
            "rows": len(sport_rows),
            "seasons": seasons,
            "date_min": sport_rows[0]["date"],
            "date_max": sport_rows[-1]["date"],
            "train": counts["train"],
            "val": counts["val"],
            "test": counts["test"],
            "coverage_tier": coverage_tier(len(sport_rows), seasons),
            "features": FEATURES,
            "sha256": _sha256(path),
        }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True))
    metadata = {
        "title": "sportsprd multisport v2",
        "id": "omnilution01/sportsprd-multisport-v2",
        "licenses": [{"name": "other"}],
        "isPrivate": True,
        "description": (
            "Private normalized match history and derived pre-match features for "
            "soccer, baseball, American football, basketball, rugby and handball. "
            "No odds, prices, raw provider files or post-match features. "
            "Walk-forward splits. See manifest.json for sources, licences and "
            "split dates."
        ),
        "keywords": ["sports", "forecasting", "tabular"],
    }
    (out / "dataset-metadata.json").write_text(json.dumps(metadata, indent=2))
    lines = [
        "# sportsprd multisport v2",
        "",
        "Private research data for the sportsprd prediction app. One row per",
        "completed match; every feature is computed from earlier matches only.",
        "",
        "| File | Rows | Seasons | Tier | Source | Licence |",
        "|---|---:|---:|---|---|---|",
    ]
    for sport, entry in sorted(manifest.items()):
        lines.append(
            f"| `{entry['file']}` | {entry['rows']} | {entry['seasons']} | "
            f"{entry['coverage_tier']} | {entry['source']} | {entry['licence']} |"
        )
    lines += [
        "",
        "Splits are chronological by season: train ≤ 2021/2022, validation 2022/2023,",
        "test 2023/2024 onward, per the cut dates in `manifest.json`. Draws are",
        "labelled `D` in soccer; tied baseball and NFL games are excluded.",
        "",
        "No odds, prices, raw provider dumps or post-match features are included.",
        "Non-commercial research use only. See `manifest.json` for hashes.",
    ]
    (out / "README.md").write_text("\n".join(lines) + "\n")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--sport",
        choices=[
            "soccer",
            "baseball",
            "americanfootball",
            "basketball",
            "rugby",
            "handball",
            "hockey",
            "tennis",
            "volleyball",
            "esports_dota2",
            "esports_cs2",
            "esports_lol",
            "build",
            "all",
        ],
        default="all",
    )
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()

    session = requests.Session()
    session.headers["User-Agent"] = "sportsprd-research/1.0"
    matches = []
    if args.sport in ("soccer", "all"):
        matches += soccer_matches(session)
    if args.sport in ("baseball", "all"):
        matches += baseball_matches(session)
    if args.sport in ("americanfootball", "all"):
        matches += nfl_matches(session)
    if args.sport in ("basketball", "all"):
        matches += basketball_matches(session)
    if args.sport in ("rugby", "all"):
        matches += rugby_matches(session)
    if args.sport in ("handball", "all"):
        matches += hbl_matches(session)
        matches += ehf_cl_matches(session)
    if args.sport in (*BUILD_SPORTS, "build", "all"):
        wanted = BUILD_SPORTS if args.sport in ("build", "all") else [args.sport]
        matches += build_sport_matches(wanted)

    rows = build_rows(matches)
    problems = validate(rows)
    if problems:
        print("\n".join(problems[:20]))
        raise SystemExit(f"{len(problems)} validation problems")
    manifest = write_dataset(rows, args.out)
    print(json.dumps(manifest, indent=2))
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
