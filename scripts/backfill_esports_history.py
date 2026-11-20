"""Backfill finished esports matches for titles without a model.

PandaScore's unqualified past list is dominated by canceled matches, so this
walks month ranges with status=finished and inserts any match not already in the
events table. Idempotent by event id. Writes no predictions.
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.adapters import pandascore  # noqa: E402


def month_ranges(months: int, offset: int = 0):
    end = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    for _ in range(offset):
        end = (end - timedelta(days=1)).replace(day=1)
    for _ in range(months):
        start = (end - timedelta(days=1)).replace(day=1)
        yield start, end
        end = start


def _stamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--title", action="append", choices=sorted(pandascore.TITLES))
    parser.add_argument("--months", type=int, default=6)
    parser.add_argument("--offset", type=int, default=0, help="skip this many recent months")
    parser.add_argument("--max-pages", type=int, default=60)
    parser.add_argument("--sleep", type=float, default=1.0)
    args = parser.parse_args()

    db.init_db()
    conn = db.connect()
    now = db.utcnow()
    lookup = pandascore._team_lookup(conn)
    totals = {}
    try:
        for slug in args.title or ["csgo", "lol"]:
            config = pandascore.TITLES[slug]
            inserted = updated = skipped = 0
            for start, end in month_ranges(args.months, args.offset):
                for page in range(1, args.max_pages + 1):
                    params = {
                        "page[size]": 50,
                        "page[number]": page,
                        "range[begin_at]": f"{_stamp(start)},{_stamp(end)}",
                        "filter[status]": "finished",
                        "sort": "-begin_at",
                    }
                    try:
                        data = pandascore._get(f"/{slug}/matches/past", params)
                    except Exception as exc:  # noqa: BLE001
                        print(f"error {slug} {start.date()} p{page}: {str(exc)[:100]}")
                        break
                    if not data:
                        break
                    with db.tx(conn):
                        for match in data:
                            result = pandascore._result(match, lookup, config)
                            begin = pandascore._start(match)
                            if not result or not begin:
                                skipped += 1
                                continue
                            home_id, away_id, home_score, away_score = result
                            events = pandascore._find_events(
                                conn, home_id, away_id, begin, title=config["title"]
                            )
                            if events:
                                written, _ = pandascore._write_result(
                                    conn, events, home_id, home_score, away_score, match, now
                                )
                                updated += written
                                continue
                            home, away = pandascore._opponents(match)
                            if home and away:
                                pandascore._ensure_team(conn, home, config, now)
                                pandascore._ensure_team(conn, away, config, now)
                            inserted += pandascore._insert_past(
                                conn, match, result, begin, config, now
                            )
                    if len(data) < 50:
                        break
                    time.sleep(args.sleep)
            totals[config["title"]] = {
                "inserted": inserted,
                "updated": updated,
                "skipped": skipped,
            }
            print(totals[config["title"]])
    finally:
        conn.close()
    print(totals)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
