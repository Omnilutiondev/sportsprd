"""Measure factor-item lean accuracy against settled outcomes.

Each factor item that emits a directional lean is scored against the actual
home/away result. This is a research diagnostic: it does not change any served
probability or register a model.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.services import factors  # noqa: E402


def _wilson(wins: int, total: int) -> tuple[float, float]:
    if not total:
        return (0.0, 0.0)
    z = 1.96
    p = wins / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    margin = z * ((p * (1 - p) / total + z * z / (4 * total * total)) ** 0.5) / denom
    return (max(0.0, centre - margin), min(1.0, centre + margin))


def collect(conn, sports: list[str], since: str | None) -> dict:
    rows = conn.execute(
        "SELECT e.id, e.sport, e.home_score, e.away_score FROM events e "
        "WHERE e.is_final = 1 AND e.home_score IS NOT NULL AND e.away_score IS NOT NULL "
        "AND e.home_score != e.away_score AND e.merged_into IS NULL "
        + ("AND e.start_time_utc >= ? " if since else "")
        + "ORDER BY e.start_time_utc",
        ((since,) if since else ()),
    ).fetchall()
    stats: dict[tuple[str, str], dict] = {}
    baselines: dict[str, dict] = {}
    for row in rows:
        sport = row["sport"]
        if sports and sport not in sports:
            continue
        home_won = int(row["home_score"]) > int(row["away_score"])
        base = baselines.setdefault(sport, {"n": 0, "home_wins": 0})
        base["n"] += 1
        base["home_wins"] += 1 if home_won else 0
        data = factors.build(conn, row["id"], "home")
        if not data:
            continue
        for section in data["sections"]:
            for item in section["items"]:
                entry = stats.setdefault(
                    (sport, item["id"]),
                    {
                        "sport": sport,
                        "item": item["id"],
                        "label": item["label"],
                        "neutral": 0,
                        "unavailable": 0,
                        "home_leans": 0,
                        "home_lean_wins": 0,
                        "away_leans": 0,
                        "away_lean_wins": 0,
                    },
                )
                if item["status"] == "favours_home":
                    entry["home_leans"] += 1
                    entry["home_lean_wins"] += 1 if home_won else 0
                elif item["status"] == "favours_away":
                    entry["away_leans"] += 1
                    entry["away_lean_wins"] += 1 if home_won else 0
                elif item["status"] == "unavailable":
                    entry["unavailable"] += 1
                else:
                    entry["neutral"] += 1
    return {"stats": stats, "baselines": baselines}


def summarise(collected: dict, min_leans: int) -> dict:
    output = {"baselines": {}, "items": []}
    for sport, base in sorted(collected["baselines"].items()):
        output["baselines"][sport] = {
            "n": base["n"],
            "home_win_rate": round(base["home_wins"] / base["n"], 4) if base["n"] else None,
        }
    for (sport, item_id), entry in sorted(collected["stats"].items()):
        leaned = entry["home_leans"] + entry["away_leans"]
        correct = entry["home_lean_wins"] + (entry["away_leans"] - entry["away_lean_wins"])
        accuracy = correct / leaned if leaned else None
        low, high = _wilson(correct, leaned)
        baseline = output["baselines"][sport]["home_win_rate"] or 0.5
        # A lean only has an edge if it beats the home-advantage baseline, not 0.5.
        expected = (
            (entry["home_leans"] * baseline + entry["away_leans"] * (1 - baseline)) / leaned
            if leaned
            else None
        )
        lift = accuracy - expected if accuracy is not None and expected is not None else None
        output["items"].append(
            {
                "sport": sport,
                "item": item_id,
                "label": entry["label"],
                "leaned": leaned,
                "accuracy": round(accuracy, 4) if accuracy is not None else None,
                "ci_low": round(low, 4),
                "ci_high": round(high, 4),
                "baseline": round(baseline, 4),
                "expected_accuracy": round(expected, 4) if expected is not None else None,
                "lift": round(lift, 4) if lift is not None else None,
                "lift_ci_low": round(low - expected, 4) if expected is not None else None,
                "lift_ci_high": round(high - expected, 4) if expected is not None else None,
                "home_lean_n": entry["home_leans"],
                "home_lean_home_win_rate": (
                    round(entry["home_lean_wins"] / entry["home_leans"], 4) if entry["home_leans"] else None
                ),
                "away_lean_n": entry["away_leans"],
                "away_lean_home_win_rate": (
                    round(entry["away_lean_wins"] / entry["away_leans"], 4) if entry["away_leans"] else None
                ),
                "neutral": entry["neutral"],
                "unavailable": entry["unavailable"],
                "enough": leaned >= min_leans,
            }
        )
    return output


def render_markdown(result: dict, min_leans: int) -> str:
    lines = [
        "# Factor Signal Audit",
        "",
        "Directional factor leans scored against settled outcomes. Accuracy is the",
        "share of leaned events where the flagged side won. Because home sides win",
        "more than half of settled events, the useful number is **lift**: accuracy",
        "minus the accuracy expected from home advantage alone. A lift interval that",
        "contains zero means the item has no demonstrated edge.",
        "",
        f"Minimum leans to call an item measured: {min_leans}.",
        "",
        "## Baseline",
        "",
        "| Sport | Settled | Home win rate |",
        "|---|---:|---:|",
    ]
    for sport, base in result["baselines"].items():
        lines.append(f"| {sport} | {base['n']} | {base['home_win_rate']:.3f} |")
    lines += [
        "",
        "## Items",
        "",
        "| Sport | Item | Leaned | Accuracy | Lift | Lift 95% CI | Home lean → home win | Away lean → home win | Status |",
        "|---|---|---:|---:|---:|---|---:|---:|---|",
    ]
    for entry in sorted(result["items"], key=lambda row: (row["sport"], -(row["leaned"] or 0))):
        accuracy = f"{entry['accuracy']:.3f}" if entry["accuracy"] is not None else "—"
        lift = f"{entry['lift']:+.3f}" if entry["lift"] is not None else "—"
        home_rate = (
            f"{entry['home_lean_home_win_rate']:.3f}" if entry["home_lean_home_win_rate"] is not None else "—"
        )
        away_rate = (
            f"{entry['away_lean_home_win_rate']:.3f}" if entry["away_lean_home_win_rate"] is not None else "—"
        )
        ci = (
            f"{entry['lift_ci_low']:+.3f} to {entry['lift_ci_high']:+.3f}" if entry["leaned"] else "—"
        )
        if entry["leaned"] < min_leans:
            status = "insufficient"
        elif entry["lift_ci_low"] > 0:
            status = "positive"
        elif entry["lift_ci_high"] < 0:
            status = "inverted"
        else:
            status = "neutral"
        lines.append(
            f"| {entry['sport']} | {entry['label']} (`{entry['item']}`) | {entry['leaned']} | "
            f"{accuracy} | {lift} | {ci} | {home_rate} | {away_rate} | {status} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sport", action="append", help="repeatable; defaults to every sport")
    parser.add_argument("--since", help="ISO date lower bound on start_time_utc")
    parser.add_argument("--min-leans", type=int, default=30)
    parser.add_argument("--out", default="reports/factor_signal")
    args = parser.parse_args()

    db.init_db()
    conn = db.connect()
    try:
        collected = collect(conn, args.sport or [], args.since)
        result = summarise(collected, args.min_leans)
    finally:
        conn.close()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    out.with_suffix(".md").write_text(render_markdown(result, args.min_leans))
    print(json.dumps({"items": len(result["items"]), "out": str(out)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
