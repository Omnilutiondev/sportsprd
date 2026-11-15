from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from .. import db
from ..config import settings

log = logging.getLogger("sportsprd.tennis")

SOURCE = "tennis-sackmann-archive"
SOURCE_URL = "https://github.com/Aneeshers/tennis-sackmann-archive"
LICENSE = "CC BY-NC-SA 4.0"
LEAGUES = {"atp": "ATP", "wta": "WTA"}


def _match_files(root: Path) -> list[tuple[str, Path]]:
    files: list[tuple[str, Path]] = []
    for tour in LEAGUES:
        for path in sorted((root / tour).glob(f"{tour}_matches_*.csv")):
            files.append((tour, path))
    return files


def _event_id(tour: str, row) -> str:
    return f"tennis-{tour}-{row.tourney_id}-{int(row.match_num)}-{int(row.tourney_date)}"


def ingest(root: Path | None = None, conn=None) -> dict:
    base = root or settings.data_dir / "temp" / "github" / "tennis_sackmann"
    files = _match_files(base)
    if not files:
        raise FileNotFoundError(f"no tennis match files under {base}")

    own = conn is None
    conn = conn or db.connect()
    now = db.utcnow()
    counts = {"events": 0, "players": 0, "files": len(files)}
    try:
        with db.tx(conn):
            for tour, path in files:
                league = LEAGUES[tour]
                frame = pd.read_csv(path, low_memory=False)
                for row in frame.itertuples(index=False):
                    if pd.isna(row.winner_id) or pd.isna(row.loser_id):
                        continue
                    winner = f"{tour}-{int(row.winner_id)}"
                    loser = f"{tour}-{int(row.loser_id)}"
                    home, away = (winner, loser) if winner < loser else (loser, winner)
                    for pid, name in ((winner, row.winner_name), (loser, row.loser_name)):
                        conn.execute(
                            "INSERT OR REPLACE INTO teams (id, sport, league, name, abbreviation, source, source_url, license, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                            (pid, "tennis", league, str(name), None, SOURCE, SOURCE_URL, LICENSE, now),
                        )
                        counts["players"] += 1
                    date = pd.to_datetime(str(int(row.tourney_date)), format="%Y%m%d", errors="coerce")
                    if pd.isna(date):
                        continue
                    start = date.strftime("%Y-%m-%dT12:00:00Z")
                    home_score, away_score = (1, 0) if home == winner else (0, 1)
                    conn.execute(
                        "INSERT OR REPLACE INTO events (id, sport, league, season, start_time_utc, home_team_id, away_team_id, venue, status, home_score, away_score, is_final, score_detail, source, source_url, license, ingested_at, updated_at) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            _event_id(tour, row),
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
                            str(row.score) if hasattr(row, "score") else None,
                            SOURCE,
                            SOURCE_URL,
                            LICENSE,
                            now,
                            now,
                        ),
                    )
                    counts["events"] += 1
    finally:
        if own:
            conn.close()
    log.info("tennis_ingest", extra={"status": "ok", "event_id": str(counts["events"])})
    return counts
