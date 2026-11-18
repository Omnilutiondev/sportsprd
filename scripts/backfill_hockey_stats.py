from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.adapters import nhl  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=120)
    parser.add_argument("--limit", type=int, default=500)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--pause", type=float, default=0.05)
    args = parser.parse_args()

    db.init_db()
    conn = db.connect()
    try:
        client = nhl.NHLClient(pause=args.pause)
        result = nhl.refresh_game_stats(
            conn, days_back=args.days, limit=args.limit, force=args.force, client=client
        )
    finally:
        conn.close()
    print(result)
    return 0 if not result["failed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
