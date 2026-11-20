from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
from sklearn.base import clone
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.config import settings  # noqa: E402
from app.services import model_registry, sport_profile  # noqa: E402
from app.services.features import (  # noqa: E402
    TENNIS_TOTAL_FEATURES,
    TOTAL_FEATURES,
    build_team_features,
    build_tennis_features,
)

LINES = {"volleyball": 3.5, "esports": 2.5, "tennis": 22.5}
LABELS = {"volleyball": "NCAA women's volleyball sets", "esports": "Dota 2 maps", "tennis": "ATP/WTA games"}


def _tennis_sets(score: str | None) -> tuple[int, int] | None:
    if not score:
        return None
    text = str(score).upper()
    if any(token in text for token in ("RET", "W/O", "DEF", "ABD")):
        return None
    sets_won = []
    games = 0
    for token in text.split():
        match = re.match(r"(\d+)-(\d+)", token)
        if not match:
            continue
        a, b = int(match.group(1)), int(match.group(2))
        games += a + b
        sets_won.append((a, b))
    if len(sets_won) < 2:
        return None
    return max(sum(1 for a, b in sets_won if a > b), sum(1 for a, b in sets_won if b > a)), games


def ece(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    edges = np.linspace(0.0, 1.0, bins + 1)
    total = 0.0
    for i in range(bins):
        mask = (p >= edges[i]) & (p < edges[i + 1] if i < bins - 1 else p <= edges[i + 1])
        if not mask.any():
            continue
        total += mask.mean() * abs(y[mask].mean() - p[mask].mean())
    return float(total)


def metrics(y: np.ndarray, p: np.ndarray) -> dict:
    out = {
        "n": int(len(y)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "brier": float(brier_score_loss(y, p)),
        "accuracy": float(accuracy_score(y, (p >= 0.5).astype(int))),
        "ece": ece(y, p),
    }
    if len(set(y.tolist())) > 1:
        out["auc"] = float(roc_auc_score(y, p))
    return out


def build_rows(conn, sport: str, title: str | None = None) -> tuple[list[dict], list[str]]:
    events = [dict(r) for r in conn.execute("SELECT * FROM events WHERE sport = ? ORDER BY start_time_utc", (sport,)).fetchall()]
    titles = [title] if title else sport_profile.model_titles(sport)
    if titles:
        events = [e for e in events if (e.get("title") or "") in titles]
    if sport == "tennis":
        records = build_tennis_features(events)
        features = TENNIS_TOTAL_FEATURES
    else:
        records = build_team_features(events, sport)
        features = TOTAL_FEATURES
    line = LINES[sport]
    by_id = {e["id"]: e for e in events}
    rows = []
    for record in records:
        if not record["is_final"]:
            continue
        if record["features"].get("home_cold") or record["features"].get("away_cold"):
            continue
        event = by_id.get(record["event_id"])
        if not event:
            continue
        if sport == "tennis":
            parsed = _tennis_sets(event.get("score_detail"))
            if not parsed or parsed[0] != 2:  # best-of-three only
                continue
            total = parsed[1]
        else:
            if event.get("home_score") is None or event.get("away_score") is None:
                continue
            if sport == "esports" and max(int(event["home_score"]), int(event["away_score"])) != 2:
                continue  # best-of-three series only
            total = int(event["home_score"]) + int(event["away_score"])
        rows.append(dict(record, over_total=1 if total > line else 0, total=total))
    return rows, features


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sport", required=True, choices=sorted(LINES))
    parser.add_argument("--title", help="restrict to one esports title")
    parser.add_argument("--promote", action="store_true")
    args = parser.parse_args()
    sport = args.sport
    line = LINES[sport]
    profile_titles = [args.title] if args.title else sport_profile.model_titles(sport)
    model_title = args.title or (profile_titles[0] if len(profile_titles) == 1 else None)

    db.init_db()
    conn = db.connect()
    try:
        records, features = build_rows(conn, sport, args.title)
        if len(records) < 400:
            print(json.dumps({"sport": sport, "error": f"only {len(records)} usable rows"}))
            return 1
        days = sorted({r["start_time_utc"][:10] for r in records})
        train_end = days[max(0, int(len(days) * 0.65) - 1)]
        val_end = days[max(1, int(len(days) * 0.82) - 1)]
        train = [r for r in records if r["start_time_utc"][:10] <= train_end]
        val = [r for r in records if train_end < r["start_time_utc"][:10] <= val_end]
        test = [r for r in records if r["start_time_utc"][:10] > val_end]
        if min(len(train), len(val), len(test)) < 100:
            print(json.dumps({"sport": sport, "error": "splits too small", "n": [len(train), len(val), len(test)]}))
            return 1

        def xy(rows):
            return (
                np.array([[r["features"][f] for f in features] for r in rows], dtype=float),
                np.array([r["over_total"] for r in rows], dtype=int),
            )

        x_train, y_train = xy(train)
        x_val, y_val = xy(val)
        x_test, y_test = xy(test)
        print(f"{sport} totals line={line} train={len(train)} val={len(val)} test={len(test)}")

        candidates = {
            "gbm": HistGradientBoostingClassifier(
                max_iter=300, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=40, random_state=42
            ),
            "logistic": Pipeline([("scale", StandardScaler()), ("clf", LogisticRegression(C=0.5, max_iter=2000))]),
        }
        best_name, best_model, best_loss, report = None, None, float("inf"), {}
        for name, candidate in candidates.items():
            candidate.fit(x_train, y_train)
            loss = float(log_loss(y_val, candidate.predict_proba(x_val)[:, 1], labels=[0, 1]))
            report[name] = {"validation_log_loss": round(loss, 5)}
            if loss < best_loss:
                best_name, best_model, best_loss = name, candidate, loss

        val_raw = best_model.predict_proba(x_val)[:, 1]
        calibrator = IsotonicRegression(out_of_bounds="clip")
        calibrator.fit(val_raw, y_val)
        test_raw = best_model.predict_proba(x_test)[:, 1]
        test_cal = np.clip(calibrator.predict(test_raw), 0.02, 0.98)

        base_val = float(log_loss(y_val, np.full(len(y_val), float(y_train.mean())), labels=[0, 1]))
        model_val = float(log_loss(y_val, np.clip(calibrator.predict(val_raw), 0.02, 0.98), labels=[0, 1]))
        metrics_all = {
            "train": metrics(y_train, best_model.predict_proba(x_train)[:, 1]),
            "validation_calibrated": metrics(y_val, np.clip(calibrator.predict(val_raw), 0.02, 0.98)),
            "test_calibrated": metrics(y_test, test_cal),
            "baselines": {"base_rate": metrics(y_test, np.full(len(y_test), float(y_train.mean())))},
            "line": line,
        }
        totals_check = model_registry.totals_gate(metrics_all["test_calibrated"])
        gate = {
            "model_val_log_loss": round(model_val, 5),
            "base_val_log_loss": round(base_val, 5),
            "auc": totals_check["auc"],
            "brier": totals_check["brier"],
            "totals_gate": totals_check,
            "pass": model_val < base_val - 0.005 and totals_check["pass"],
        }

        all_rows = train + val + test
        x_all, y_all = xy(all_rows)
        try:
            final_model = clone(best_model)
        except TypeError:
            final_model = type(best_model)()
        final_model.fit(x_all, y_all)
        train_through = max(r["start_time_utc"][:10] for r in all_rows)

        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M")
        version = f"{sport}-totals-{stamp}"
        path = model_registry.artifact_dir() / f"{version}.joblib"
        joblib.dump({"model": final_model, "calibrator": calibrator, "features": features, "line": line}, path)
        card = settings.reports_dir / f"model_card_{sport}_totals.md"
        card.write_text(
            "\n".join(
                [
                    f"# Model card — {LABELS[sport]} totals (over {line})",
                    "",
                    f"Selected estimator: {best_name}",
                    f"Training window: through {train_through} (walk-forward evaluation from {train_end})",
                    f"Validation window: {train_end} to {val_end}",
                    "Features: causal Elo, form, rest, matches played and rolling total length.",
                    "Cold-start teams are excluded. Tennis uses best-of-three matches only;",
                    "Dota 2 uses best-of-three series only.",
                    "",
                    "## Gate",
                    "```json",
                    json.dumps(gate, indent=2),
                    "```",
                    "",
                    "## Metrics",
                    "```json",
                    json.dumps(metrics_all, indent=2),
                    "```",
                    "",
                    "Not betting advice.",
                    "",
                ]
            )
        )

        # Totals models stay in shadow until they are explicitly promoted.
        status = "active" if (args.promote and gate["pass"]) else "shadow"
        model_registry.register(
            conn,
            version=version,
            sport=sport,
            market="totals",
            artifact=path,
            metrics=metrics_all,
            train_start=min(r["start_time_utc"][:10] for r in all_rows),
            train_end=train_through,
            card=card,
            status=status,
            title=model_title,
        )
        print(json.dumps({"status": status, "selected": best_name, "gate": gate, "test": metrics_all["test_calibrated"]}))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
