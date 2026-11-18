from __future__ import annotations

import logging
import re
from pathlib import Path

import pandas as pd

from .. import db
from ..config import settings

log = logging.getLogger("sportsprd.tennis")

SOURCE = "tennis-sackmann-archive"
SOURCE_URL = "https://github.com/Aneeshers/tennis-sackmann-archive"
LICENSE = "CC BY-NC-SA 4.0"
LEAGUES = {"atp": "ATP", "wta": "WTA"}
MIN_YEAR = 2020


def _match_files(root: Path) -> list[tuple[str, Path]]:
    files: list[tuple[str, Path]] = []
    for tour in LEAGUES:
        for path in sorted((root / tour).glob(f"{tour}_matches_*.csv")):
            if any(
                token in path.name.lower()
                for token in ("doubles", "futures", "qual_chall", "qual_itf")
            ):
                continue
            try:
                year = int(path.stem.rsplit("_", 1)[1])
            except (IndexError, ValueError):
                continue
            if year >= MIN_YEAR:
                files.append((tour, path))
    return files


def _hands(root: Path, tour: str) -> dict[int, str | None]:
    path = root / tour / f"{tour}_players.csv"
    if not path.exists():
        return {}
    frame = pd.read_csv(path, low_memory=False)
    out: dict[int, str | None] = {}
    for row in frame.itertuples(index=False):
        hand = getattr(row, "hand", None)
        out[int(row.player_id)] = hand if hand in ("R", "L") else None
    return out


def _int(value):
    return None if pd.isna(value) else int(value)


def _event_id(tour: str, row) -> str:
    return (
        f"tennis-{tour}-{row.tourney_id}-{int(row.match_num)}-{int(row.tourney_date)}"
    )


def _flip_score_token(token: str) -> str:
    match = re.match(r"(\d+)-(\d+)(.*)", token)
    if not match:
        return token
    return f"{match.group(2)}-{match.group(1)}{match.group(3)}"


def home_first_score(score: str | None, home_is_winner: bool) -> str | None:
    """Sackmann scores are winner-first; store them home-first."""
    if not score or home_is_winner:
        return score
    return " ".join(_flip_score_token(token) for token in score.split())


def _prepare_file(tour: str, path: Path, tour_hands: dict[int, str | None], now: str):
    """Parse one archive file outside any database transaction."""
    league = LEAGUES[tour]
    frame = pd.read_csv(path, low_memory=False)
    teams: list[tuple] = []
    events: list[tuple] = []
    stats: list[tuple] = []

    for row in frame.itertuples(index=False):
        if pd.isna(row.winner_id) or pd.isna(row.loser_id):
            continue
        winner = f"{tour}-{int(row.winner_id)}"
        loser = f"{tour}-{int(row.loser_id)}"
        home, away = (winner, loser) if winner < loser else (loser, winner)
        for pid, name, player_id in (
            (winner, row.winner_name, int(row.winner_id)),
            (loser, row.loser_name, int(row.loser_id)),
        ):
            teams.append(
                (
                    pid,
                    "tennis",
                    league,
                    str(name),
                    None,
                    tour_hands.get(player_id),
                    SOURCE,
                    SOURCE_URL,
                    LICENSE,
                    now,
                )
            )
        date = pd.to_datetime(
            str(int(row.tourney_date)), format="%Y%m%d", errors="coerce"
        )
        if pd.isna(date):
            continue
        start = date.strftime("%Y-%m-%dT12:00:00Z")
        home_score, away_score = (1, 0) if home == winner else (0, 1)
        surface = (
            None
            if pd.isna(getattr(row, "surface", None))
            else str(row.surface).strip().title()
        )
        minutes = getattr(row, "minutes", None)
        duration = None if pd.isna(minutes) else int(minutes)
        round_name = getattr(row, "round", None)
        winner_entry = getattr(row, "winner_entry", None)
        loser_entry = getattr(row, "loser_entry", None)
        event_id = _event_id(tour, row)
        raw_score = str(row.score) if hasattr(row, "score") and not pd.isna(row.score) else None
        events.append(
            (
                event_id,
                "tennis",
                league,
                str(date.year),
                start,
                home,
                away,
                str(row.tourney_name),
                "final",
                home_score,
                away_score,
                1,
                home_first_score(raw_score, home == winner),
                surface,
                duration,
                None if pd.isna(round_name) else str(round_name),
                (winner_entry if home == winner else loser_entry)
                if not pd.isna(winner_entry if home == winner else loser_entry)
                else None,
                (loser_entry if home == winner else winner_entry)
                if not pd.isna(loser_entry if home == winner else winner_entry)
                else None,
                SOURCE,
                SOURCE_URL,
                LICENSE,
                now,
                now,
            )
        )
        for player_id, prefix in ((int(row.winner_id), "w"), (int(row.loser_id), "l")):
            stats.append(
                (
                    event_id,
                    f"{tour}-{player_id}",
                    _int(getattr(row, f"{prefix}_ace", None)),
                    _int(getattr(row, f"{prefix}_df", None)),
                    _int(getattr(row, f"{prefix}_svpt", None)),
                    _int(getattr(row, f"{prefix}_1stIn", None)),
                    _int(getattr(row, f"{prefix}_1stWon", None)),
                    _int(getattr(row, f"{prefix}_2ndWon", None)),
                    _int(getattr(row, f"{prefix}_SvGms", None)),
                    _int(getattr(row, f"{prefix}_bpSaved", None)),
                    _int(getattr(row, f"{prefix}_bpFaced", None)),
                )
            )
    return teams, events, stats


def ingest(root: Path | None = None, conn=None) -> dict:
    base = root or settings.data_dir / "temp" / "github" / "tennis_sackmann"
    files = _match_files(base)
    if not files:
        raise FileNotFoundError(f"no tennis match files under {base}")

    own = conn is None
    conn = conn or db.connect()
    now = db.utcnow()
    counts = {"events": 0, "players": 0, "files": len(files)}
    hands = {tour: _hands(base, tour) for tour in LEAGUES}
    try:
        prepared = [_prepare_file(tour, path, hands[tour], now) for tour, path in files]
        with db.tx(conn):
            for teams, events, stats in prepared:
                conn.executemany(
                    "INSERT OR REPLACE INTO teams (id, sport, league, name, abbreviation, hand, source, source_url, license, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    teams,
                )
                conn.executemany(
                    "INSERT OR REPLACE INTO events (id, sport, league, season, start_time_utc, home_team_id, away_team_id, venue, status, home_score, away_score, is_final, score_detail, surface, duration_minutes, round, home_entry, away_entry, source, source_url, license, ingested_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    events,
                )
                conn.executemany(
                    "INSERT OR REPLACE INTO tennis_match_stats (event_id, player_id, aces, double_faults, serve_points, first_in, first_won, second_won, service_games, bp_saved, bp_faced) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    stats,
                )
                counts["players"] += len(teams)
                counts["events"] += len(events)
    finally:
        if own:
            conn.close()
    log.info("tennis_ingest", extra={"status": "ok", "event_id": str(counts["events"])})
    return counts
