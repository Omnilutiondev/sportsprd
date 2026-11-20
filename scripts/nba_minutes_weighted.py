"""EXP-37: weight the official NBA injury report by prior-season minutes.

The unweighted report counts (EXP-23) did not add value because a star and a
bench player carried the same weight. This experiment matches each reported
player to their prior-season average minutes and rebuilds the availability
block as a minutes-weighted burden plus a star-out flag.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, VotingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nba_official_reports as reports  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path("/var/lib/sports-prediction/nba-minutes")
OUT = ROOT / "reports" / "nba_minutes_weighted.json"
SEASONS = [f"{year}-{(year + 1) % 100:02d}" for year in range(2017, 2025)]
META = {
    "event_id", "sport", "league", "country", "date", "season",
    "home_team_id", "away_team_id", "home_team", "away_team",
    "home_score", "away_score", "target_home_win", "target_result", "split",
}
WEIGHTED = [
    "injury_out_weight_diff", "injury_doubtful_weight_diff",
    "injury_questionable_weight_diff", "injury_burden_weight_diff",
    "injury_star_out_diff",
]
WEIGHTED_RAW = {
    f"{side}_{column}"
    for side in ("home", "away")
    for column in ("out_weight", "doubtful_weight", "questionable_weight", "burden_weight", "star_out")
}


def _logs(season: str) -> pd.DataFrame:
    path = CACHE / f"{season}.csv"
    if path.exists() and path.stat().st_size > 0:
        return pd.read_csv(path)
    from nba_api.stats.endpoints import leaguegamelog
    import time

    frame = leaguegamelog.LeagueGameLog(
        season=season,
        season_type_all_star="Regular Season",
        player_or_team_abbreviation="P",
        timeout=60,
    ).get_data_frames()[0]
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)
    time.sleep(1.0)
    return frame


def _minutes() -> pd.DataFrame:
    frames = []
    for season in SEASONS:
        frame = _logs(season)
        frame["season"] = season
        frames.append(frame[["season", "TEAM_ABBREVIATION", "PLAYER_NAME", "MIN"]])
    logs = pd.concat(frames, ignore_index=True)
    logs["MIN"] = pd.to_numeric(logs["MIN"], errors="coerce")
    return (
        logs.dropna(subset=["MIN"])
        .groupby(["season", "TEAM_ABBREVIATION", "PLAYER_NAME"])["MIN"]
        .mean()
        .reset_index()
    )


def _tokens(name: str) -> frozenset:
    text = name.lower()
    text = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", text)
    text = re.sub(r"[^a-z ]", " ", text)
    return frozenset(part for part in text.split() if part)


def _maps() -> tuple[dict, dict]:
    frame = _minutes()
    exact, last = {}, {}
    for row in frame.itertuples(index=False):
        tokens = _tokens(row.PLAYER_NAME)
        key = (row.season, tokens)
        exact[key] = max(exact.get(key, 0.0), float(row.MIN))
        if tokens:
            key = (row.season, max(tokens, key=len))
            last[key] = max(last.get(key, 0.0), float(row.MIN))
    return exact, last


def _season_start(day: str) -> int:
    year, month = int(day[:4]), int(day[5:7])
    return year if month >= 8 else year - 1


def panel() -> tuple[pd.DataFrame, float]:
    rows = reports._rows()
    rows["abbr"] = rows["team"].map(reports.TEAMS)
    rows = rows.dropna(subset=["abbr"])
    rows["start"] = rows["date"].map(_season_start)
    rows["prior"] = rows["start"] - 1
    exact, last = _maps()
    matched = []
    for row in rows.itertuples(index=False):
        season = f"{row.prior}-{(row.prior + 1) % 100:02d}"
        tokens = _tokens(row.player)
        minutes = exact.get((season, tokens))
        if minutes is None and tokens:
            minutes = last.get((season, max(tokens, key=len)))
        matched.append(minutes)
    rows["minutes"] = matched
    match_rate = float(rows["minutes"].notna().mean())
    rows["weight"] = rows["minutes"].fillna(10.0).clip(0, 36) / 30.0
    rows["out_weight"] = rows["status"].eq("out") * rows["weight"]
    rows["doubtful_weight"] = rows["status"].eq("doubtful") * rows["weight"]
    rows["questionable_weight"] = rows["status"].eq("questionable") * rows["weight"]
    rows["burden_weight"] = (
        rows["out_weight"] + 0.5 * rows["doubtful_weight"] + 0.25 * rows["questionable_weight"]
    )
    rows["star_out"] = (
        rows["status"].isin(["out", "doubtful"]) & (rows["minutes"].fillna(0) >= 28)
    ).astype(int)
    counts = (
        rows.groupby(["date", "abbr"])[
            ["out_weight", "doubtful_weight", "questionable_weight", "burden_weight", "star_out"]
        ].sum().reset_index()
    )
    return counts, match_rate


def _features(frame: pd.DataFrame) -> list[str]:
    selected = []
    for column in frame.columns:
        if (
            column in META or column in WEIGHTED or column in WEIGHTED_RAW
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


def _logistic():
    return Pipeline([
        ("impute", SimpleImputer(strategy="median")),
        ("scale", StandardScaler()),
        ("clf", LogisticRegression(C=0.5, max_iter=2000)),
    ])


def _gbm():
    return HistGradientBoostingClassifier(
        max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
        min_samples_leaf=40, random_state=42,
    )


def _candidates():
    return {
        "logistic": _logistic(),
        "gbm": _gbm(),
        "blend": VotingClassifier(
            estimators=[("logistic", _logistic()), ("gbm", _gbm())],
            voting="soft",
        ),
    }


def experiment() -> dict:
    games = pd.read_csv(reports.DATA)
    counts, match_rate = panel()
    for side in ("home", "away"):
        merged = counts.rename(columns={
            "abbr": f"{side}_team",
            **{c: f"{side}_{c}" for c in ("out_weight", "doubtful_weight", "questionable_weight", "burden_weight", "star_out")},
        })
        games = games.merge(merged, on=["date", f"{side}_team"], how="left")
    games["matchup"] = games["away_team"] + "@" + games["home_team"]
    games = games.merge(reports.coverage(), on=["date", "matchup"], how="left")
    covered = games["covered"].fillna(False).astype(bool)
    games = games.drop(columns=["covered"])
    for side in ("home", "away"):
        for column in ("out_weight", "doubtful_weight", "questionable_weight", "burden_weight", "star_out"):
            games[f"{side}_{column}"] = games[f"{side}_{column}"].fillna(0)
    for column in ("out_weight", "doubtful_weight", "questionable_weight", "burden_weight", "star_out"):
        games[f"injury_{column}_diff"] = games[f"home_{column}"] - games[f"away_{column}"]

    base_features = _features(games)
    train = games[(games["split"] == "train") & covered]
    val = games[(games["split"] == "val") & covered]
    test = games[(games["split"] == "test") & covered]
    y_train = train["target_home_win"].to_numpy()
    y_val = val["target_home_win"].to_numpy()
    y_test = test["target_home_win"].to_numpy()

    results, predictions = {}, {}
    for variant, columns in (("base", base_features), ("weighted", base_features + WEIGHTED)):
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
    results["weighted_minus_base_ci95"] = _bootstrap(
        y_test, predictions["weighted"], predictions["base"]
    )
    results["rows"] = {"train": len(train), "val": len(val), "test": len(test)}
    results["coverage"] = {
        split: round(float(covered[games["split"] == split].mean()), 4)
        for split in ("train", "val", "test")
    }
    results["minutes_match_rate"] = round(match_rate, 4)
    results["base_features"] = base_features
    return results


def main() -> int:
    result = experiment()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
