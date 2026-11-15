from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.adapters import evidence, nhl  # noqa: E402
from app.services import analytics, predictions, settlement  # noqa: E402


def main() -> int:
    db.init_db()
    conn = db.connect()
    try:
        upcoming = nhl.fetch_upcoming(conn)
        settled = settlement.settle(conn)
        created = predictions.generate(conn)
        try:
            evidence_result = evidence.refresh(conn)
        except Exception as exc:  # noqa: BLE001
            evidence_result = {"error": str(exc)[:200]}
        coverage = analytics.coverage(conn)
        print(
            json.dumps(
                {
                    "ingest": upcoming,
                    "settle": settled,
                    "predict": created,
                    "evidence": evidence_result,
                    "coverage": coverage,
                }
            )
        )
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
