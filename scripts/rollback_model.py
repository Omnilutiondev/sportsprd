from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.services import predictions  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sport", default="hockey")
    parser.add_argument("--market", default="moneyline")
    parser.add_argument("--version", help="version to activate; defaults to the previous active one")
    args = parser.parse_args()

    db.init_db()
    conn = db.connect()
    try:
        if args.version:
            target = conn.execute(
                "SELECT * FROM model_versions WHERE version = ? AND sport = ? AND market = ?",
                (args.version, args.sport, args.market),
            ).fetchone()
        else:
            target = conn.execute(
                "SELECT * FROM model_versions WHERE sport = ? AND market = ? AND status = 'archived' "
                "ORDER BY trained_at DESC LIMIT 1",
                (args.sport, args.market),
            ).fetchone()
        if not target:
            print("no rollback target found")
            return 1

        with db.tx(conn):
            conn.execute(
                "UPDATE model_versions SET status = 'archived' WHERE sport = ? AND market = ?",
                (args.sport, args.market),
            )
            conn.execute("UPDATE model_versions SET status = 'active' WHERE version = ?", (target["version"],))
            conn.execute("DELETE FROM predictions WHERE sport = ? AND market = ? AND status = 'published'", (args.sport, args.market))

        result = predictions.generate(conn)
        print(f"activated {target['version']}; regenerated {result.get('created', 0)} predictions")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
