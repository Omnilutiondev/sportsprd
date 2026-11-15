from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.adapters import nhl, tennis  # noqa: E402
from app.config import settings  # noqa: E402


def coverage(conn) -> dict:
    rows = conn.execute(
        """
        SELECT sport,
               COUNT(*) AS events,
               SUM(is_final) AS finals,
               MIN(start_time_utc) AS first_event,
               MAX(start_time_utc) AS last_event,
               SUM(CASE WHEN is_final = 1 AND (home_score IS NULL OR away_score IS NULL) THEN 1 ELSE 0 END) AS missing_scores
        FROM events GROUP BY sport ORDER BY sport
        """
    ).fetchall()
    by_league = conn.execute(
        "SELECT sport, league, COUNT(*) AS events FROM events GROUP BY sport, league ORDER BY sport, league"
    ).fetchall()
    upcoming = conn.execute(
        "SELECT sport, COUNT(*) AS n FROM events WHERE is_final = 0 AND start_time_utc >= ? GROUP BY sport",
        (db.utcnow(),),
    ).fetchall()
    return {
        "generated_at": db.utcnow(),
        "sports": [dict(r) for r in rows],
        "leagues": [dict(r) for r in by_league],
        "upcoming": [dict(r) for r in upcoming],
    }


def write_report(report: dict) -> None:
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    (settings.reports_dir / "coverage.json").write_text(json.dumps(report, indent=2))
    lines = ["# Data coverage", "", f"Generated: {report['generated_at']}", "", "| Sport | Events | Finals | First | Last | Missing scores |", "|---|---:|---:|---|---|---:|"]
    for row in report["sports"]:
        lines.append(
            f"| {row['sport']} | {row['events']} | {row['finals'] or 0} | {row['first_event']} | {row['last_event']} | {row['missing_scores'] or 0} |"
        )
    lines += ["", "## Upcoming", ""]
    for row in report["upcoming"]:
        lines.append(f"- {row['sport']}: {row['n']}")
    (settings.reports_dir / "coverage.md").write_text("\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sport", choices=["hockey", "tennis", "all"], default="all")
    parser.add_argument("--start", default="2023-09-01")
    parser.add_argument("--upcoming", action="store_true")
    args = parser.parse_args()

    db.init_db()
    conn = db.connect()
    try:
        if args.sport in ("hockey", "all"):
            start = datetime.strptime(args.start, "%Y-%m-%d").date()
            result = nhl.backfill(conn, start, date.today())
            print("hockey", result)
        if args.upcoming:
            print("upcoming", nhl.fetch_upcoming(conn))
        if args.sport in ("tennis", "all"):
            print("tennis", tennis.ingest(conn=conn))
        report = coverage(conn)
        write_report(report)
        print(json.dumps(report["sports"], indent=2))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
