from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.services.features import (  # noqa: E402
    HOCKEY_FEATURES,
    TEAM_FEATURES,
    TENNIS_FEATURES,
    build_hockey_features,
    build_team_features,
    build_tennis_features,
)

OUT = Path("/tmp/kaggle-multisport")
SPORTS = ("hockey", "tennis", "volleyball", "esports")
FEATURES = {
    "hockey": HOCKEY_FEATURES,
    "tennis": TENNIS_FEATURES,
    "volleyball": TEAM_FEATURES,
    "esports": TEAM_FEATURES,
}
FIXED = {
    "hockey": ("2024-06-30", "2025-12-31"),
    "tennis": ("2024-12-31", "2025-12-31"),
}


def _load(conn, sport: str, title: str | None = None) -> list[dict]:
    events = [
        dict(row)
        for row in conn.execute(
            "SELECT * FROM events WHERE sport = ? AND (? IS NULL OR title = ?) "
            "ORDER BY start_time_utc",
            (sport, title, title),
        ).fetchall()
    ]
    if sport == "hockey":
        return [
            row for row in build_hockey_features(events) if row.get("home_win") is not None
        ]
    if sport == "tennis":
        events = [event for event in events if event.get("source") != "the-odds-api"]
        return [
            row
            for row in build_tennis_features(events)
            if row.get("is_final")
            and row.get("home_win") is not None
            and row["features"]["home_cold"] == 0
            and row["features"]["away_cold"] == 0
        ]
    return [
        row
        for row in build_team_features(events, sport)
        if row.get("home_win") is not None
        and row["features"]["home_cold"] == 0
        and row["features"]["away_cold"] == 0
    ]


def _split(records, sport):
    if sport in FIXED:
        train_end, val_end = FIXED[sport]
    else:
        days = sorted({row["start_time_utc"][:10] for row in records})
        train_end = days[max(0, int(len(days) * 0.65) - 1)]
        val_end = days[max(1, int(len(days) * 0.82) - 1)]
    for row in records:
        day = row["start_time_utc"][:10]
        row["split"] = "train" if day <= train_end else ("val" if day <= val_end else "test")
    return train_end, val_end


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    db.init_db()
    conn = db.connect()
    try:
        manifest = {}
        targets = [(sport, None) for sport in SPORTS if sport != "esports"] + [
            ("esports", "Dota 2"),
            ("esports", "CS2"),
            ("esports", "League of Legends"),
        ]
        for sport, title in targets:
            records = _load(conn, sport, title)
            if not records:
                continue
            train_end, val_end = _split(records, sport)
            features = FEATURES[sport]
            slug = "".join(ch for ch in (title or "").lower() if ch.isalnum())
            key = f"{sport}_{slug}" if title else sport
            rows = []
            for record in records:
                row = {
                    "event_id": record["event_id"],
                    "title": title,
                    "date": record["start_time_utc"][:10],
                    "split": record["split"],
                    "target": int(record["home_win"]),
                }
                for name in features:
                    row[name] = float(record["features"][name])
                rows.append(row)
            frame = pd.DataFrame(rows).sort_values(["date", "event_id"])
            path = OUT / f"{key}.csv"
            frame.to_csv(path, index=False)
            manifest[key] = {
                "title": title,
                "rows": int(len(frame)),
                "train": int((frame["split"] == "train").sum()),
                "val": int((frame["split"] == "val").sum()),
                "test": int((frame["split"] == "test").sum()),
                "date_min": str(frame["date"].min()),
                "date_max": str(frame["date"].max()),
                "train_end": train_end,
                "val_end": val_end,
                "features": features,
                "file": path.name,
            }
    finally:
        conn.close()

    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True))
    metadata = {
        "title": "sportsprd multisport core",
        "id": "omnilution01/sportsprd-multisport-core",
        "licenses": [{"name": "other"}],
        "description": (
            "Private derived feature tables for the sportsprd prediction app. "
            "No odds, prices, credentials, or raw provider files are included. "
            "Derived from public sports sources; non-commercial use only. "
            "See manifest.json for feature lists and split dates."
        ),
        "keywords": ["sports", "forecasting", "tabular"],
    }
    (OUT / "dataset-metadata.json").write_text(json.dumps(metadata, indent=2))
    print(json.dumps(manifest, indent=2))
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
