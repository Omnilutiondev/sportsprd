from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from .config import settings

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
SCHEMA_VERSION = 13


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def connect(path: Path | None = None) -> sqlite3.Connection:
    target = path or settings.database_path
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


@contextmanager
def tx(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _competition_slug(sport: str, league: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (league or "").lower()).strip("-")
    return f"{sport}-{slug or 'unknown'}"


def _competition_region(sport: str, league: str) -> str:
    text = (league or "").lower()
    if sport == "hockey" and text == "nhl":
        return "US"
    if sport == "hockey" and text in ("shl", "liiga", "del"):
        return "Europe"
    if sport == "volleyball" and text == "ncaa":
        return "US"
    if "australia" in text:
        return "Australia"
    if any(token in text for token in ("dreamleague", "european", "europe", "epl")):
        return "Europe"
    if sport == "tennis":
        return "Global"
    return "Global"


def _flip_tennis_token(token: str) -> str:
    match = re.match(r"(\d+)-(\d+)(.*)", token)
    if not match:
        return token
    return f"{match.group(2)}-{match.group(1)}{match.group(3)}"


def _fix_tennis_score_orientation(conn: sqlite3.Connection) -> int:
    """Sackmann scores were stored winner-first; rewrite them home-first once."""
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(events)")}
    if not {"source", "score_detail", "home_score", "away_score"} <= columns:
        return 0
    rows = conn.execute(
        "SELECT id, score_detail FROM events WHERE sport = 'tennis' "
        "AND source = 'tennis-sackmann-archive' AND is_final = 1 "
        "AND home_score < away_score AND score_detail IS NOT NULL"
    ).fetchall()
    for row in rows:
        flipped = " ".join(_flip_tennis_token(token) for token in row["score_detail"].split())
        conn.execute(
            "UPDATE events SET score_detail = ? WHERE id = ?", (flipped, row["id"])
        )
    return len(rows)


def _backfill_competitions(conn: sqlite3.Connection) -> None:
    now = utcnow()
    known = (
        (
            "nhl",
            "hockey",
            "National Hockey League",
            "US",
            "US/CA",
            "major",
            "men",
            "season",
        ),
        (
            "ncaa-wvb",
            "volleyball",
            "NCAA Women's Volleyball",
            "US",
            "US",
            "college",
            "women",
            "season",
        ),
        ("atp", "tennis", "ATP Tour", "Global", None, "tour", "men", "tour"),
        ("wta", "tennis", "WTA Tour", "Global", None, "tour", "women", "tour"),
        ("shl", "hockey", "Swedish Hockey League", "Europe", "SE", "pro", "men", "season"),
        ("liiga", "hockey", "Finnish Liiga", "Europe", "FI", "pro", "men", "season"),
        ("del", "hockey", "Deutsche Eishockey Liga", "Europe", "DE", "pro", "men", "season"),
        ("aihl", "hockey", "Australian Ice Hockey League", "Australia", "AU", "pro", "men", "season"),
        ("avsl-men", "volleyball", "Australian Volleyball Super League (Men)", "Australia", "AU", "pro", "men", "season"),
        ("avsl-women", "volleyball", "Australian Volleyball Super League (Women)", "Australia", "AU", "pro", "women", "season"),
    )
    for competition_id, sport, name, region, country, tier, gender, season_format in known:
        conn.execute(
            "INSERT OR IGNORE INTO competitions "
            "(id, sport, name, region, country, tier, gender, season_format, source, license, active, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,1,?,?)",
            (
                competition_id,
                sport,
                name,
                region,
                country,
                tier,
                gender,
                season_format,
                None,
                None,
                now,
                now,
            ),
        )
    conn.execute(
        "UPDATE events SET competition_id = 'nhl', region = 'US', country = 'US/CA' "
        "WHERE sport = 'hockey' AND league = 'NHL'"
    )
    for competition_id, league, country in (
        ("shl", "SHL", "SE"),
        ("liiga", "Liiga", "FI"),
        ("del", "DEL", "DE"),
    ):
        conn.execute(
            "UPDATE events SET competition_id = ?, region = 'Europe', country = ? "
            "WHERE sport = 'hockey' AND league = ? AND competition_id IS NULL",
            (competition_id, country, league),
        )
    conn.execute(
        "UPDATE events SET competition_id = 'ncaa-wvb', region = 'US', country = 'US' "
        "WHERE sport = 'volleyball' AND league = 'NCAA'"
    )
    conn.execute(
        "UPDATE events SET competition_id = lower(league), "
        "region = CASE WHEN region IS NULL OR region = '' THEN 'Global' ELSE region END "
        "WHERE sport = 'tennis' AND lower(league) IN ('atp', 'wta') "
        "AND (competition_id IS NULL OR competition_id = '')"
    )

    rows = conn.execute(
        "SELECT DISTINCT sport, league FROM events WHERE competition_id IS NULL"
    ).fetchall()
    for row in rows:
        sport = row["sport"]
        league = row["league"] or "Unknown"
        competition_id = _competition_slug(sport, league)
        region = _competition_region(sport, league)
        conn.execute(
            "INSERT OR IGNORE INTO competitions "
            "(id, sport, name, region, country, tier, gender, season_format, source, license, active, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,1,?,?)",
            (
                competition_id,
                sport,
                league,
                region,
                None,
                None,
                None,
                "series" if sport == "esports" else "season",
                None,
                None,
                now,
                now,
            ),
        )
        conn.execute(
            "UPDATE events SET competition_id = ?, region = ? WHERE sport = ? AND league = ? AND competition_id IS NULL",
            (competition_id, region, sport, league),
        )

    from .services.tennis_geo import refresh_event_geo

    refresh_event_geo(conn)


def init_db(path: Path | None = None) -> None:
    conn = connect(path)
    try:
        with tx(conn):
            existing_events = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'events'"
            ).fetchone()
            if existing_events:
                event_columns = {r["name"] for r in conn.execute("PRAGMA table_info(events)")}
                for column, kind in (
                    ("competition_id", "TEXT"),
                    ("region", "TEXT"),
                    ("country", "TEXT"),
                ):
                    if column not in event_columns:
                        conn.execute(f"ALTER TABLE events ADD COLUMN {column} {kind}")
            conn.executescript(SCHEMA_PATH.read_text())
            columns = {r["name"] for r in conn.execute("PRAGMA table_info(predictions)")}
            if "raw_probability" not in columns:
                conn.execute("ALTER TABLE predictions ADD COLUMN raw_probability REAL")
            event_columns = {r["name"] for r in conn.execute("PRAGMA table_info(events)")}
            for column, kind in (
                ("competition_id", "TEXT"),
                ("region", "TEXT"),
                ("country", "TEXT"),
                ("merged_into", "TEXT"),
                ("title", "TEXT"),
            ):
                if column not in event_columns:
                    conn.execute(f"ALTER TABLE events ADD COLUMN {column} {kind}")
            if "score_detail" not in event_columns:
                conn.execute("ALTER TABLE events ADD COLUMN score_detail TEXT")
            if "surface" not in event_columns:
                conn.execute("ALTER TABLE events ADD COLUMN surface TEXT")
            if "duration_minutes" not in event_columns:
                conn.execute("ALTER TABLE events ADD COLUMN duration_minutes INTEGER")
            if "round" not in event_columns:
                conn.execute("ALTER TABLE events ADD COLUMN round TEXT")
            if "home_entry" not in event_columns:
                conn.execute("ALTER TABLE events ADD COLUMN home_entry TEXT")
            if "away_entry" not in event_columns:
                conn.execute("ALTER TABLE events ADD COLUMN away_entry TEXT")
            model_columns = {r["name"] for r in conn.execute("PRAGMA table_info(model_versions)")}
            if "title" not in model_columns:
                conn.execute("ALTER TABLE model_versions ADD COLUMN title TEXT")
            retrain_columns = {
                r["name"] for r in conn.execute("PRAGMA table_info(retraining_runs)")
            }
            if "title" not in retrain_columns:
                conn.execute("ALTER TABLE retraining_runs ADD COLUMN title TEXT")
            backtest_columns = {
                r["name"] for r in conn.execute("PRAGMA table_info(backtest_predictions)")
            }
            if "title" not in backtest_columns:
                conn.execute("ALTER TABLE backtest_predictions ADD COLUMN title TEXT")
            team_columns = {r["name"] for r in conn.execute("PRAGMA table_info(teams)")}
            if "hand" not in team_columns:
                conn.execute("ALTER TABLE teams ADD COLUMN hand TEXT")
            prediction_columns = {r["name"] for r in conn.execute("PRAGMA table_info(predictions)")}
            for column in ("reasoning_lean", "factor_lean", "lean"):
                if column not in prediction_columns:
                    conn.execute(f"ALTER TABLE predictions ADD COLUMN {column} TEXT")
            diagnostic_columns = {
                r["name"] for r in conn.execute("PRAGMA table_info(prediction_diagnostics)")
            }
            if "lean" not in diagnostic_columns:
                conn.execute("ALTER TABLE prediction_diagnostics ADD COLUMN lean TEXT")
            if "selection" not in diagnostic_columns:
                conn.execute("ALTER TABLE prediction_diagnostics ADD COLUMN selection TEXT")
            subq_columns = {r["name"] for r in conn.execute("PRAGMA table_info(subq_decisions)")}
            if "model_version" not in subq_columns:
                conn.execute("ALTER TABLE subq_decisions ADD COLUMN model_version TEXT")
            if "noul" not in subq_columns:
                conn.execute("ALTER TABLE subq_decisions ADD COLUMN noul REAL")
                conn.execute(
                    "UPDATE subq_decisions SET noul = CAST(substr(reason, 6) AS REAL) WHERE reason LIKE 'noul=%'"
                )
            monitor_columns = {
                r["name"] for r in conn.execute("PRAGMA table_info(model_monitor_windows)")
            }
            if "title" not in monitor_columns:
                conn.execute("ALTER TABLE model_monitor_windows ADD COLUMN title TEXT")
            for column, kind in (
                ("new_settled", "INTEGER"),
                ("log_loss_lower", "REAL"),
                ("log_loss_upper", "REAL"),
                ("significant", "INTEGER"),
            ):
                if column not in monitor_columns:
                    conn.execute(
                        f"ALTER TABLE model_monitor_windows ADD COLUMN {column} {kind}"
                    )
            _backfill_competitions(conn)
            row = conn.execute("SELECT MAX(version) AS v FROM schema_migrations").fetchone()
            current_version = int(row["v"] or 0) if row else 0
            if current_version < 9:
                _fix_tennis_score_orientation(conn)
            if current_version < 11:
                conn.execute(
                    "UPDATE events SET title = 'Dota 2' WHERE sport = 'esports' AND title IS NULL"
                )
            if current_version < 12:
                conn.execute(
                    "UPDATE model_versions SET title = 'Dota 2' WHERE sport = 'esports' AND title IS NULL"
                )
                conn.execute(
                    "UPDATE retraining_runs SET title = 'Dota 2' WHERE sport = 'esports' AND title IS NULL"
                )
            if current_version < 13:
                conn.execute(
                    "UPDATE backtest_predictions SET title = 'Dota 2' "
                    "WHERE sport = 'esports' AND title IS NULL"
                )
            if current_version < SCHEMA_VERSION:
                conn.execute(
                    "INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (SCHEMA_VERSION, utcnow()),
                )
    finally:
        conn.close()


def schema_version(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT MAX(version) AS v FROM schema_migrations").fetchone()
    return int(row["v"] or 0)
