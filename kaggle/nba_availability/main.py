"""EXP-23: official NBA injury reports versus the base basketball model.

The panel is built from the official pre-game reports (see
`scripts/nba_official_reports.py`) and mounted as a private dataset. Reports
are timestamped before tip-off, so the availability block is causal.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, VotingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

WORK = Path("/kaggle/working") if os.path.isdir("/kaggle/working") else Path("/tmp/nba-availability-out")
META = {
    "event_id", "sport", "league", "country", "date", "season",
    "home_team_id", "away_team_id", "home_team", "away_team",
    "home_score", "away_score", "target_home_win", "target_result", "split",
}
INJURY = [
    "injury_out_diff", "injury_doubtful_diff", "injury_questionable_diff",
    "injury_probable_diff", "injury_burden_diff",
]
INJURY_RAW = {
    f"{side}_{column}"
    for side in ("home", "away")
    for column in ("out", "doubtful", "questionable", "probable", "burden", "covered")
}


def _find(name: str) -> Path:
    roots = ["/kaggle/input"]
    if not os.path.isdir("/kaggle/input"):
        roots = ["/tmp/kaggle-multisport-v2"]
    for base in roots:
        for root, _, files in os.walk(base):
            if name in files:
                return Path(root) / name
    raise FileNotFoundError(name)


def _features(frame: pd.DataFrame) -> list[str]:
    selected = []
    for column in frame.columns:
        if (
            column in META or column in INJURY or column in INJURY_RAW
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


def run() -> dict:
    games = pd.read_csv(_find("basketball.csv"))
    counts = pd.read_csv(_find("team_status.csv"))
    for side in ("home", "away"):
        merged = counts.rename(columns={
            "abbr": f"{side}_team",
            "out": f"{side}_out",
            "doubtful": f"{side}_doubtful",
            "questionable": f"{side}_questionable",
            "probable": f"{side}_probable",
            "burden": f"{side}_burden",
        })
        games = games.merge(merged, on=["date", f"{side}_team"], how="left")
    games["matchup"] = games["away_team"] + "@" + games["home_team"]
    games = games.merge(pd.read_csv(_find("game_coverage.csv")), on=["date", "matchup"], how="left")
    covered = games["covered"].fillna(False).astype(bool)
    games = games.drop(columns=["covered"])
    for side in ("home", "away"):
        for column in ("out", "doubtful", "questionable", "probable", "burden"):
            games[f"{side}_{column}"] = games[f"{side}_{column}"].fillna(0)
    for column in ("out", "doubtful", "questionable", "probable", "burden"):
        games[f"injury_{column}_diff"] = games[f"home_{column}"] - games[f"away_{column}"]

    base_features = _features(games)
    train = games[(games["split"] == "train") & covered]
    val = games[(games["split"] == "val") & covered]
    test = games[(games["split"] == "test") & covered]
    y_train = train["target_home_win"].to_numpy()
    y_val = val["target_home_win"].to_numpy()
    y_test = test["target_home_win"].to_numpy()

    results, predictions = {}, {}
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
    results["coverage"] = {
        split: round(float(covered[games["split"] == split].mean()), 4)
        for split in ("train", "val", "test")
    }
    results["base_features"] = base_features
    return results


def _markdown(result: dict) -> str:
    base, injury, ci = result["base"], result["injury"], result["injury_minus_base_ci95"]
    verdict = "clears" if ci[1] < 0 else ("inconclusive" if ci[0] <= 0 else "worse")
    return "\n".join([
        "# NBA official availability experiment (EXP-23)",
        "",
        f"Paired bootstrap 95% CI of injury minus base log loss: {ci} — **{verdict}**.",
        "",
        "| Variant | Model | Val LL | Test LL | Brier | Accuracy | AUC |",
        "|---|---|---:|---:|---:|---:|---:|",
        f"| Base | {base['model']} | {base['validation_log_loss']} | {base['log_loss']} | "
        f"{base['brier']} | {base['accuracy']:.3f} | {base['auc']} |",
        f"| Injury | {injury['model']} | {injury['validation_log_loss']} | {injury['log_loss']} | "
        f"{injury['brier']} | {injury['accuracy']:.3f} | {injury['auc']} |",
        "",
        f"Rows: train {result['rows']['train']}, val {result['rows']['val']}, test {result['rows']['test']}.",
        "",
        "Report coverage (share of games with both teams in a pre-game report): "
        f"train {result['coverage']['train']}, val {result['coverage']['val']}, "
        f"test {result['coverage']['test']}.",
        "",
        "Only games covered in both variants are compared. The report lists players "
        "with a status, so a team absent from a report is treated as zero reported "
        "injuries.",
    ])


def main() -> int:
    result = run()
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "nba_availability.json").write_text(json.dumps(result, indent=2))
    (WORK / "nba_availability.md").write_text(_markdown(result))
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
