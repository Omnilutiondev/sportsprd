"""Test whether nflverse weekly injury reports improve the NFL holdout.

Injury reports are published before the game. The experiment joins the final
week report to each game and compares the same model with and without team
availability features.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from sklearn.ensemble import HistGradientBoostingClassifier, VotingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
DATA = Path("/tmp/kaggle-multisport-v2/americanfootball.csv")
GAMES = Path("/tmp/kaggle-source-cache/nfl/games.csv")
CACHE = Path("/tmp/nfl-injuries")
OUT = ROOT / "reports" / "nfl_availability.json"
INJURY_URL = "https://github.com/nflverse/nflverse-data/releases/download/injuries/injuries_{season}.csv"
META = {
    "event_id", "sport", "league", "country", "date", "season",
    "home_team_id", "away_team_id", "home_team", "away_team",
    "home_score", "away_score", "target_home_win", "target_result", "split", "week",
}
INJURY = [
    "injury_out_diff", "injury_doubtful_diff", "injury_questionable_diff",
    "injury_dnp_diff", "injury_limited_diff", "injury_qb_out_diff", "injury_burden_diff",
]
INJURY_RAW = {
    f"{side}_{column}"
    for side in ("home", "away")
    for column in ("out", "doubtful", "questionable", "dnp", "limited", "qb_out", "burden", "reported")
}


def _download(season: int) -> Path | None:
    path = CACHE / f"injuries_{season}.csv"
    if path.exists() and path.stat().st_size > 0:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        resp = requests.get(INJURY_URL.format(season=season), timeout=60)
        resp.raise_for_status()
    except requests.RequestException:
        return None
    path.write_bytes(resp.content)
    return path


def _reports() -> pd.DataFrame:
    frames = []
    for season in range(2010, 2027):
        path = _download(season)
        if path is None:
            continue
        frame = pd.read_csv(path)
        frame["season"] = season
        frames.append(frame)
    reports = pd.concat(frames, ignore_index=True)
    reports["team"] = reports["team"].astype(str).str.strip()
    reports["week"] = pd.to_numeric(reports["week"], errors="coerce")
    reports = reports.dropna(subset=["week"])
    reports["week"] = reports["week"].astype(int)
    return reports


def _team_week(reports: pd.DataFrame) -> pd.DataFrame:
    reports["out"] = reports["report_status"].eq("Out").astype(int)
    reports["doubtful"] = reports["report_status"].eq("Doubtful").astype(int)
    reports["questionable"] = reports["report_status"].eq("Questionable").astype(int)
    reports["dnp"] = reports["practice_status"].eq("Did Not Participate In Practice").astype(int)
    reports["limited"] = reports["practice_status"].eq("Limited Participation in Practice").astype(int)
    reports["qb_out"] = (
        reports["position"].eq("QB") & reports["report_status"].isin(["Out", "Doubtful"])
    ).astype(int)
    reports["burden"] = reports["out"] + 0.5 * reports["doubtful"] + 0.25 * reports["questionable"]
    grouped = (
        reports.groupby(["season", "week", "team"])[
            ["out", "doubtful", "questionable", "dnp", "limited", "qb_out", "burden"]
        ].sum().reset_index()
    )
    grouped["reported"] = 1
    return grouped


def _features(frame: pd.DataFrame) -> list[str]:
    selected = []
    for column in frame.columns:
        if (
            column in META
            or column in INJURY
            or column in INJURY_RAW
            or not pd.api.types.is_numeric_dtype(frame[column])
        ):
            continue
        if frame[column].notna().mean() < 0.2 or frame[column].nunique(dropna=True) < 2:
            continue
        selected.append(column)
    return selected


def _bootstrap(y, candidate, baseline, seed=42):
    rng = np.random.default_rng(seed)
    deltas = []
    for _ in range(1000):
        idx = rng.integers(0, len(y), len(y))
        if y[idx].min() == y[idx].max():
            continue
        deltas.append(log_loss(y[idx], candidate[idx]) - log_loss(y[idx], baseline[idx]))
    return [round(float(np.percentile(deltas, 2.5)), 4), round(float(np.percentile(deltas, 97.5)), 4)]


def _candidates():
    return {
        "logistic": Pipeline([
            ("impute", SimpleImputer(strategy="median")),
            ("scale", StandardScaler()),
            ("clf", LogisticRegression(C=0.5, max_iter=2000)),
        ]),
        "gbm": HistGradientBoostingClassifier(
            max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
            min_samples_leaf=40, random_state=42,
        ),
        "blend": VotingClassifier(
            estimators=[
                ("logistic", Pipeline([
                    ("impute", SimpleImputer(strategy="median")),
                    ("scale", StandardScaler()),
                    ("clf", LogisticRegression(C=0.5, max_iter=2000)),
                ])),
                ("gbm", HistGradientBoostingClassifier(
                    max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                    min_samples_leaf=40, random_state=42,
                )),
            ],
            voting="soft",
        ),
    }


def run() -> dict:
    reports = _reports()
    team_week = _team_week(reports)
    games = pd.read_csv(GAMES)[["game_id", "season", "week"]]
    games["event_id"] = "nfl-" + games["game_id"].astype(str)
    frame = pd.read_csv(DATA).merge(games[["event_id", "week"]], on="event_id", how="left")
    frame["season"] = pd.to_numeric(frame["season"], errors="coerce")
    frame["week"] = pd.to_numeric(frame["week"], errors="coerce")

    for side in ("home", "away"):
        merged = team_week.rename(columns={
            "team": f"{side}_team",
            "out": f"{side}_out",
            "doubtful": f"{side}_doubtful",
            "questionable": f"{side}_questionable",
            "dnp": f"{side}_dnp",
            "limited": f"{side}_limited",
            "qb_out": f"{side}_qb_out",
            "burden": f"{side}_burden",
            "reported": f"{side}_reported",
        })
        frame = frame.merge(
            merged,
            on=["season", "week", f"{side}_team"],
            how="left",
        )
        for column in ("out", "doubtful", "questionable", "dnp", "limited", "qb_out", "burden", "reported"):
            frame[f"{side}_{column}"] = frame[f"{side}_{column}"].fillna(0)
    for column in ("out", "doubtful", "questionable", "dnp", "limited", "qb_out", "burden"):
        frame[f"injury_{column}_diff"] = frame[f"home_{column}"] - frame[f"away_{column}"]

    base_features = _features(frame)
    train = frame[frame["split"] == "train"]
    val = frame[frame["split"] == "val"]
    test = frame[frame["split"] == "test"]
    y_train = train["target_home_win"].to_numpy()
    y_val = val["target_home_win"].to_numpy()
    y_test = test["target_home_win"].to_numpy()

    results = {}
    predictions = {}
    for variant, columns in (("base", base_features), ("injury", base_features + INJURY)):
        best_name, best_model, best_loss = None, None, float("inf")
        for name, candidate in _candidates().items():
            candidate.fit(train[columns], y_train)
            loss = float(log_loss(y_val, candidate.predict_proba(val[columns])[:, 1]))
            if loss < best_loss:
                best_name, best_model, best_loss = name, candidate, loss
        probs = best_model.predict_proba(test[columns])[:, 1]
        predictions[variant] = probs
        results[variant] = {
            "model": best_name,
            "validation_log_loss": round(best_loss, 4),
            "log_loss": round(float(log_loss(y_test, probs)), 4),
            "brier": round(float(brier_score_loss(y_test, probs)), 4),
            "accuracy": round(float(accuracy_score(y_test, (probs >= 0.5).astype(int))), 4),
            "auc": round(float(roc_auc_score(y_test, probs)), 4),
        }
    results["injury_minus_base_ci95"] = _bootstrap(
        y_test, predictions["injury"], predictions["base"]
    )
    results["rows"] = {"train": len(train), "val": len(val), "test": len(test)}
    results["injury_coverage"] = {
        "train": round(float(train["home_reported"].mean()), 4),
        "val": round(float(val["home_reported"].mean()), 4),
        "test": round(float(test["home_reported"].mean()), 4),
    }
    results["base_features"] = base_features
    return results


def main() -> int:
    result = run()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
