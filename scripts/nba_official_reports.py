"""EXP-23: join the official NBA injury report to each game and test it.

The NBA publishes a timestamped injury report before every game. Reports are
PDFs on the league CMS; 2018-12 to 2025-12 use an hourly name
(`Injury-Report_YYYY-MM-DD_HHPM.pdf`) and 2026 onward a 15-minute name
(`Injury-Report_YYYY-MM-DD_HH_MMAM.pdf`). This collector downloads the last
safe report for each game date, parses it with `pdftotext -layout`, and builds
team-level availability counts.

The report lists players with a status, not the full roster. A team absent
from a report that covers its game is treated as zero reported injuries; a game
absent from the report is uncovered and excluded from the paired comparison.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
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
DATA = Path("/tmp/kaggle-multisport-v2/basketball.csv")
CACHE = Path("/var/lib/sports-prediction/nba-reports")
PARSED = CACHE / "parsed"
BASE = "https://ak-static.cms.nba.com/referee/injury/Injury-Report_{date}_{suffix}.pdf"
OUT = ROOT / "reports" / "nba_availability.json"
STATUSES = {"out", "questionable", "doubtful", "probable", "available"}
TEAMS = {
    "Atlanta Hawks": "ATL", "Boston Celtics": "BOS", "Brooklyn Nets": "BKN",
    "Charlotte Hornets": "CHA", "Chicago Bulls": "CHI", "Cleveland Cavaliers": "CLE",
    "Dallas Mavericks": "DAL", "Denver Nuggets": "DEN", "Detroit Pistons": "DET",
    "Golden State Warriors": "GSW", "Houston Rockets": "HOU", "Indiana Pacers": "IND",
    "LA Clippers": "LAC", "Los Angeles Clippers": "LAC", "Los Angeles Lakers": "LAL",
    "Memphis Grizzlies": "MEM", "Miami Heat": "MIA", "Milwaukee Bucks": "MIL",
    "Minnesota Timberwolves": "MIN", "New Orleans Pelicans": "NOP",
    "New York Knicks": "NYK", "Oklahoma City Thunder": "OKC", "Orlando Magic": "ORL",
    "Philadelphia 76ers": "PHI", "Phoenix Suns": "PHX", "Portland Trail Blazers": "POR",
    "Sacramento Kings": "SAC", "San Antonio Spurs": "SAS", "Toronto Raptors": "TOR",
    "Utah Jazz": "UTA", "Washington Wizards": "WAS",
}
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


def _suffixes(date: str) -> list[str]:
    if date >= "2026-01-01":
        return ["05_00PM", "06_00PM", "07_00PM", "01_00PM", "12_00PM"]
    return ["05PM", "06PM", "07PM", "01PM", "12PM"]


def _download(date: str) -> Path | None:
    path = CACHE / "pdf" / f"{date}.pdf"
    if path.exists() and path.stat().st_size > 0:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    for suffix in _suffixes(date):
        try:
            resp = requests.get(
                BASE.format(date=date, suffix=suffix),
                headers={"User-Agent": "sportsprd-research/1.0"},
                timeout=45,
            )
        except requests.RequestException:
            continue
        if resp.status_code == 200 and resp.content:
            path.write_bytes(resp.content)
            return path
        if resp.status_code == 403:
            continue
        time.sleep(0.2)
    return None


def _parse(path: Path) -> pd.DataFrame:
    text = subprocess.run(
        ["pdftotext", "-layout", str(path), "-"],
        capture_output=True, text=True, check=True,
    ).stdout
    rows, games, team, matchup, game_time = [], {}, None, None, None
    for line in text.splitlines():
        parts = [p for p in re.split(r"\s{2,}", line.strip()) if p]
        matchup_at = next(
            (i for i, part in enumerate(parts) if re.fullmatch(r"[A-Z]{2,3}@[A-Z]{2,3}", part)),
            None,
        )
        if matchup_at is not None:
            matchup = parts[matchup_at]
            time_at = next(
                (i for i, part in enumerate(parts) if re.match(r"^\d{1,2}:\d{2}", part)),
                None,
            )
            # Continuation pages drop the date/time columns; those blocks are
            # treated as evening games, which is true for all but a handful of
            # afternoon tips each season.
            game_time = parts[time_at][:5] if time_at is not None else "19:00"
            games[matchup] = game_time
        player = next(
            (i for i, part in enumerate(parts) if "," in part and any(c.isalpha() for c in part)),
            None,
        )
        if player is None:
            continue
        status = next(
            (parts[i].lower() for i in range(player + 1, len(parts)) if parts[i].lower() in STATUSES),
            None,
        )
        if status is None:
            continue
        line_text = " ".join(parts).lower()
        if "g league" in line_text or "two-way" in line_text or "on assignment" in line_text:
            continue
        if player >= 2:
            team = parts[player - 1]
        if team is None or matchup is None:
            continue
        rows.append({
            "team": team,
            "player": parts[player],
            "status": status,
            "matchup": matchup,
            "game_time": game_time,
        })
    return pd.DataFrame(rows), pd.DataFrame(
        [{"matchup": k, "game_time": v} for k, v in games.items()]
    )


def collect(start: str, end: str, pause: float = 0.3) -> Path:
    PARSED.mkdir(parents=True, exist_ok=True)
    games = pd.read_csv(DATA, usecols=["date"])
    dates = sorted(
        d for d in games["date"].dropna().unique()
        if start <= d <= end
    )
    missing = []
    for i, date in enumerate(dates, 1):
        out = PARSED / f"{date}.csv"
        if out.exists():
            continue
        path = _download(date)
        if path is None:
            missing.append(date)
            continue
        frame, games = _parse(path)
        frame["date"] = date
        games["date"] = date
        frame.to_csv(out, index=False)
        games.to_csv(PARSED / f"{date}_games.csv", index=False)
        time.sleep(pause)
        if i % 50 == 0:
            print(f"{i}/{len(dates)} dates, missing {len(missing)}", flush=True)
    print(f"collected {len(dates) - len(missing)} of {len(dates)} dates", flush=True)
    return PARSED


def reparse() -> None:
    """Rewrite parsed rows from cached PDFs after a parser change."""
    for pdf in sorted((CACHE / "pdf").glob("*.pdf")):
        frame, games = _parse(pdf)
        frame["date"] = pdf.stem
        games["date"] = pdf.stem
        frame.to_csv(PARSED / f"{pdf.stem}.csv", index=False)
        games.to_csv(PARSED / f"{pdf.stem}_games.csv", index=False)


def _rows() -> pd.DataFrame:
    frames = []
    for path in sorted(PARSED.glob("*.csv")):
        if path.stem.endswith("_games"):
            continue
        frame = pd.read_csv(path)
        if len(frame):
            frames.append(frame)
    return pd.concat(frames, ignore_index=True)


def coverage() -> pd.DataFrame:
    """A game is covered when it appears in a report captured before tip-off."""
    frames = []
    for path in sorted(PARSED.glob("*_games.csv")):
        frame = pd.read_csv(path)
        if len(frame):
            frames.append(frame)
    if not frames:
        return pd.DataFrame(columns=["date", "matchup", "covered"])
    games = pd.concat(frames, ignore_index=True)
    games["hour"] = games["game_time"].str.split(":").str[0].astype(int)
    games["hour"] = games["hour"].where(games["hour"] >= 12, games["hour"] + 12)
    games["covered"] = games["hour"] >= 18
    return games[["date", "matchup", "covered"]]


def panel() -> pd.DataFrame:
    rows = _rows()
    rows["abbr"] = rows["team"].map(TEAMS)
    rows = rows.dropna(subset=["abbr"])
    counts = (
        rows.assign(
            out=rows["status"].eq("out").astype(int),
            doubtful=rows["status"].eq("doubtful").astype(int),
            questionable=rows["status"].eq("questionable").astype(int),
            probable=rows["status"].eq("probable").astype(int),
        )
        .groupby(["date", "abbr"])[["out", "doubtful", "questionable", "probable"]]
        .sum()
        .reset_index()
    )
    counts["burden"] = (
        counts["out"] + 0.5 * counts["doubtful"] + 0.25 * counts["questionable"]
    )
    return counts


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


def experiment() -> dict:
    games = pd.read_csv(DATA)
    counts = panel()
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
    games = games.merge(coverage(), on=["date", "matchup"], how="left")
    covered = games["covered"].fillna(False).astype(bool)
    games = games.drop(columns=["covered"])
    for side in ("home", "away"):
        for column in ("out", "doubtful", "questionable", "probable", "burden"):
            games[f"{side}_{column}"] = games[f"{side}_{column}"].fillna(0)
    for column in ("out", "doubtful", "questionable", "probable", "burden"):
        games[f"injury_{column}_diff"] = games[f"home_{column}"] - games[f"away_{column}"]

    base_features = _features(games)
    splits = {
        "train": games[(games["split"] == "train") & covered],
        "val": games[(games["split"] == "val") & covered],
        "test": games[(games["split"] == "test") & covered],
    }
    train, val, test = splits["train"], splits["val"], splits["test"]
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
    results["rows"] = {k: len(v) for k, v in splits.items()}
    results["coverage"] = {
        split: round(float(covered[games["split"] == split].mean()), 4)
        for split in ("train", "val", "test")
    }
    results["base_features"] = base_features
    return results


def export(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    panel().to_csv(directory / "team_status.csv", index=False)
    coverage().to_csv(directory / "game_coverage.csv", index=False)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--collect", action="store_true")
    parser.add_argument("--reparse", action="store_true")
    parser.add_argument("--export", type=Path)
    parser.add_argument("--start", default="2018-12-01")
    parser.add_argument("--end", default="2026-06-30")
    parser.add_argument("--pause", type=float, default=0.3)
    args = parser.parse_args()
    if args.collect:
        collect(args.start, args.end, args.pause)
    if args.reparse:
        reparse()
    if args.export:
        export(args.export)
    result = experiment()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
