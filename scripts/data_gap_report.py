from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.config import settings  # noqa: E402

SPORTS = ("hockey", "tennis", "volleyball", "esports")
ADVANCED_KEYS = (
    "moneypuck_team_stats",
    "moneypuck_goalie_stats",
    "moneypuck_history",
    "dailyfaceoff_goalies",
    "dailyfaceoff_lines",
    "ncaa_volleyball_stats",
    "ncaa_volleyball_players",
    "tennis_surface_speed",
    "opendota_profiles",
)


def _coverage(conn) -> dict:
    result = {}
    for sport in SPORTS:
        row = conn.execute(
            "SELECT COUNT(*) n, MIN(start_time_utc) first, MAX(start_time_utc) last, "
            "SUM(CASE WHEN home_score IS NULL OR away_score IS NULL THEN 1 ELSE 0 END) missing_scores, "
            "SUM(CASE WHEN score_detail IS NULL THEN 1 ELSE 0 END) missing_detail "
            "FROM events WHERE sport = ? AND is_final = 1",
            (sport,),
        ).fetchone()
        result[sport] = dict(row)
        if sport == "tennis":
            result[sport]["missing_surface"] = conn.execute(
                "SELECT COUNT(*) n FROM events WHERE sport = 'tennis' AND is_final = 1 AND surface IS NULL"
            ).fetchone()["n"]
    return result


def _phase1_coverage(conn) -> dict:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=120)).isoformat().replace("+00:00", "Z")
    nhl_finals = conn.execute(
        "SELECT COUNT(*) n FROM events WHERE sport = 'hockey' AND league = 'NHL' "
        "AND is_final = 1 AND start_time_utc >= ?",
        (cutoff,),
    ).fetchone()["n"]
    nhl_stats = conn.execute(
        "SELECT COUNT(*) n FROM hockey_game_stats s JOIN events e ON e.id = s.event_id "
        "WHERE e.sport = 'hockey' AND e.league = 'NHL' AND e.is_final = 1 "
        "AND e.start_time_utc >= ?",
        (cutoff,),
    ).fetchone()["n"]
    vb_finals = conn.execute(
        "SELECT COUNT(*) n FROM events WHERE sport = 'volleyball' AND is_final = 1 "
        "AND start_time_utc >= ?",
        (cutoff,),
    ).fetchone()["n"]
    vb_lines = conn.execute(
        "SELECT COUNT(*) n FROM events WHERE sport = 'volleyball' AND is_final = 1 "
        "AND start_time_utc >= ? AND score_detail LIKE '%linescores%'",
        (cutoff,),
    ).fetchone()["n"]
    return {
        "nhl_finals": nhl_finals,
        "nhl_with_game_stats": nhl_stats,
        "volleyball_finals": vb_finals,
        "volleyball_with_linescores": vb_lines,
    }


def _tennis_stats(conn) -> dict:
    rows = conn.execute(
        "SELECT substr(e.start_time_utc, 1, 7) month, COUNT(DISTINCT e.id) events, "
        "COUNT(DISTINCT s.event_id) with_stats "
        "FROM events e LEFT JOIN tennis_match_stats s ON s.event_id = e.id "
        "WHERE e.sport = 'tennis' AND e.is_final = 1 "
        "GROUP BY month ORDER BY month"
    ).fetchall()
    months = [dict(row) for row in rows]
    gaps = [row for row in months if row["events"] >= 20 and row["with_stats"] == 0]
    return {
        "months": months[-18:],
        "gap_months": gaps,
        "events_with_stats": conn.execute(
            "SELECT COUNT(DISTINCT event_id) n FROM tennis_match_stats"
        ).fetchone()["n"],
    }


def _advanced_facts(conn) -> dict:
    result = {}
    for key in ADVANCED_KEYS:
        row = conn.execute(
            "SELECT value_json, updated_at FROM board_facts WHERE key = ?", (key,)
        ).fetchone()
        if not row:
            result[key] = {"present": False}
            continue
        try:
            value = json.loads(row["value_json"])
        except (TypeError, ValueError):
            value = None
        counts = {}
        if isinstance(value, dict):
            for field in ("teams", "goalies", "events", "profiles", "games"):
                if isinstance(value.get(field), (list, dict)):
                    counts[field] = len(value[field])
            if "season" in value:
                counts["season"] = value["season"]
        result[key] = {
            "present": True,
            "updated_at": row["updated_at"],
            "counts": counts,
        }
    return result


def _labels(conn) -> dict:
    return {
        "tennis_retirements": conn.execute(
            "SELECT COUNT(*) n FROM events WHERE sport = 'tennis' AND is_final = 1 "
            "AND (score_detail LIKE '%RET%' OR score_detail LIKE '%W/O%' "
            "OR score_detail LIKE '%DEF%' OR score_detail LIKE '%ABD%')"
        ).fetchone()["n"],
        "tennis_surfaces": [
            dict(row)
            for row in conn.execute(
                "SELECT surface, COUNT(*) n FROM events WHERE sport = 'tennis' "
                "GROUP BY surface ORDER BY n DESC"
            )
        ],
        "hockey_detail": [
            dict(row)
            for row in conn.execute(
                "SELECT CASE WHEN score_detail LIKE '%OT%' THEN 'OT' "
                "WHEN score_detail LIKE '%SO%' THEN 'SO' ELSE 'other' END label, COUNT(*) n "
                "FROM events WHERE sport = 'hockey' AND is_final = 1 GROUP BY label"
            )
        ],
        "esports_detail": [
            dict(row)
            for row in conn.execute(
                "SELECT CASE WHEN lower(score_detail) LIKE '%forfeit%' THEN 'forfeit' "
                "WHEN lower(score_detail) LIKE '%walkover%' THEN 'walkover' ELSE 'other' END label, "
                "COUNT(*) n FROM events WHERE sport = 'esports' AND is_final = 1 GROUP BY label"
            )
        ],
    }


def _markdown(payload: dict) -> str:
    lines = [
        "# Data gap report",
        "",
        f"Generated: {payload['generated_at']}",
        "",
        "## Event coverage",
        "",
        "| Sport | Final events | First | Last | Missing scores | Missing detail |",
        "|---|---:|---|---|---:|---:|",
    ]
    for sport, row in payload["coverage"].items():
        lines.append(
            f"| {sport} | {row['n']} | {row['first']} | {row['last']} | "
            f"{row['missing_scores']} | {row['missing_detail']} |"
        )
    lines.extend(["", "## Phase 1 detail coverage", ""])
    phase1 = payload["phase1"]
    lines.append(f"- NHL finals with period/first-goal/shot detail: {phase1['nhl_with_game_stats']}/{phase1['nhl_finals']}")
    lines.append(f"- Volleyball finals with per-set point detail: {phase1['volleyball_with_linescores']}/{phase1['volleyball_finals']}")
    lines.extend(["", "## Tennis stats coverage", ""])
    for row in payload["tennis_stats"]["months"]:
        lines.append(
            f"- {row['month']}: {row['events']} events, {row['with_stats']} with stats"
        )
    if payload["tennis_stats"]["gap_months"]:
        lines.extend(["", "Gap months with 20+ events and no stats:"])
        for row in payload["tennis_stats"]["gap_months"]:
            lines.append(f"- {row['month']}: {row['events']} events")
    lines.extend(["", "## Advanced data facts", ""])
    for key, row in payload["advanced_facts"].items():
        lines.append(f"- {key}: {row}")
    lines.extend(["", "## Label checks", ""])
    lines.append(f"- Tennis retirements/walkovers: {payload['labels']['tennis_retirements']}")
    lines.append(f"- Tennis surfaces: {payload['labels']['tennis_surfaces']}")
    lines.append(f"- Hockey detail: {payload['labels']['hockey_detail']}")
    lines.append(f"- Esports detail: {payload['labels']['esports_detail']}")
    return "\n".join(lines)


def main() -> int:
    db.init_db()
    conn = db.connect()
    try:
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "coverage": _coverage(conn),
            "phase1": _phase1_coverage(conn),
            "tennis_stats": _tennis_stats(conn),
            "advanced_facts": _advanced_facts(conn),
            "labels": _labels(conn),
        }
    finally:
        conn.close()
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = settings.reports_dir / "data_gap_report.json"
    markdown_path = settings.reports_dir / "data_gap_report.md"
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True))
    markdown_path.write_text(_markdown(payload))
    print(json.dumps(payload["coverage"]))
    print(f"wrote {json_path} and {markdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
