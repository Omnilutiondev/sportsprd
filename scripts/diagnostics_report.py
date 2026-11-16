from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402


def summary(conn, sport: str | None = None, limit: int = 10) -> dict:
    clause = "WHERE d.sport = ?" if sport else ""
    params = [sport] if sport else []
    rows = conn.execute(
        "SELECT d.*, e.start_time_utc, th.name AS home_name, ta.name AS away_name "
        "FROM prediction_diagnostics d LEFT JOIN events e ON e.id = d.event_id "
        "LEFT JOIN teams th ON th.id = e.home_team_id LEFT JOIN teams ta ON ta.id = e.away_team_id "
        f"{clause} ORDER BY d.updated_at DESC",
        params,
    ).fetchall()
    by_sport: dict[str, dict] = defaultdict(
        lambda: {"n": 0, "flags": defaultdict(int), "confidence": 0.0, "disagreement": 0.0, "lean_coverage": 0.0}
    )
    flagged = []
    for row in rows:
        item = by_sport[row["sport"]]
        item["n"] += 1
        item["flags"][row["flag"]] += 1
        item["confidence"] += float(row["confidence_score"] or 0)
        item["disagreement"] += float(row["disagreement"] or 0)
        item["lean_coverage"] += float(row["lean_coverage"] or 0)
        if row["flag"] in ("watch", "volatile", "abstain"):
            flagged.append(
                {
                    "prediction_id": row["prediction_id"],
                    "sport": row["sport"],
                    "event": f"{row['away_name']} at {row['home_name']}",
                    "start_time_utc": row["start_time_utc"],
                    "champion_probability": row["champion_probability"],
                    "baseline_probability": row["baseline_probability"],
                    "disagreement": row["disagreement"],
                    "flag": row["flag"],
                    "confidence_score": row["confidence_score"],
                }
            )
    sports = {}
    for name, item in sorted(by_sport.items()):
        n = item["n"] or 1
        sports[name] = {
            "n": item["n"],
            "flags": dict(item["flags"]),
            "avg_confidence": round(item["confidence"] / n, 4),
            "avg_disagreement": round(item["disagreement"] / n, 4),
            "avg_lean_coverage": round(item["lean_coverage"] / n, 4),
        }
    return {"sports": sports, "flagged": flagged[:limit]}


def main() -> int:
    parser = argparse.ArgumentParser(description="Internal challenger diagnostics report")
    parser.add_argument("--sport", choices=["hockey", "tennis", "volleyball", "esports", "basketball"])
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    conn = db.connect()
    try:
        data = summary(conn, args.sport, args.limit)
    finally:
        conn.close()
    if args.json:
        print(json.dumps(data, indent=2, sort_keys=True))
        return 0
    for sport, item in data["sports"].items():
        print(
            f"{sport}: n={item['n']} flags={item['flags']} "
            f"confidence={item['avg_confidence']:.3f} disagreement={item['avg_disagreement']:.3f} "
            f"lean_coverage={item['avg_lean_coverage']:.3f}"
        )
    if data["flagged"]:
        print("\nFlagged estimates:")
        for item in data["flagged"]:
            print(
                f"  {item['flag']:8} {item['sport']:10} {item['event']} "
                f"model={item['champion_probability']:.3f} baseline={item['baseline_probability']:.3f} "
                f"disagreement={item['disagreement']:.3f}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
