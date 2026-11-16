from __future__ import annotations

import argparse
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.adapters import espn_volleyball  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2024-08-15")
    parser.add_argument("--end", default=date.today().isoformat())
    parser.add_argument("--pause", type=float, default=0.2)
    args = parser.parse_args()

    db.init_db()
    conn = db.connect()
    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)
    total = inserted = updated = 0
    errors = 0
    try:
        day = start
        while day <= end:
            try:
                result = espn_volleyball.ingest_day(conn, day.strftime("%Y%m%d"))
                inserted += result["inserted"]
                updated += result["updated"]
            except Exception as exc:  # noqa: BLE001
                errors += 1
                print(f"{day}: {str(exc)[:120]}", flush=True)
            total += 1
            if total % 25 == 0:
                print(f"{day} days={total} inserted={inserted} updated={updated} errors={errors}", flush=True)
            time.sleep(args.pause)
            day += timedelta(days=1)
    finally:
        conn.close()
    print({"days": total, "inserted": inserted, "updated": updated, "errors": errors})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
