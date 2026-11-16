from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.adapters import dota  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pages", type=int, default=60)
    parser.add_argument("--pause", type=float, default=1.1)
    args = parser.parse_args()

    db.init_db()
    conn = db.connect()
    try:
        print(dota.history(conn, pages=args.pages, pause=args.pause))
        print(dota.upcoming(conn))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
