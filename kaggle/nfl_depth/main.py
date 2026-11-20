"""EXP-34: do depth-chart continuity and referee tendency add to the NFL model?

Depth charts are published weekly before games; referee assignments are known
in advance. Both are joined causally (same week or prior games only) and tested
against the EXP-31 injury model on the same walk-forward holdout.
"""

from __future__ import annotations

import json
import os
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

WORK = Path("/kaggle/working") if os.path.isdir("/kaggle/working") else Path("/tmp/nfl-depth-out")
CACHE = Path("/kaggle/working/cache") if os.path.isdir("/kaggle/working") else Path("/tmp/nfl-depth")
OUT = WORK / "nfl_depth_referee.json"


def _find(name: str) -> Path:
    roots = ["/kaggle/input"]
    if not os.path.isdir("/kaggle/input"):
        roots = ["/tmp/kaggle-multisport-v2"]
    for base in roots:
        for root, _, files in os.walk(base):
            if name in files:
                return Path(root) / name
    raise FileNotFoundError(name)


DATA = _find("americanfootball.csv")
DEPTH_URL = "https://github.com/nflverse/nflverse-data/releases/download/depth_charts/depth_charts_{season}.csv"
OFFICIALS_URL = "https://github.com/nflverse/nflverse-data/releases/download/officials/officials.csv"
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
DEPTH = ["qb_change", "ol_changes", "skill_changes", "def_changes", "starter_changes"]
REF = ["ref_home_win_prior", "ref_total_prior", "ref_games_prior"]
BUCKETS = {
    "QB": {"QB"},
    "RB": {"RB", "HB", "FB"},
    "WR": {"WR"},
    "TE": {"TE"},
    "OL": {"LT", "LG", "C", "RG", "RT", "T"},
    "DL": {"DE", "DT", "NT", "EDGE", "LDE", "LDT", "RDE", "RDT", "N"},
    "LB": {"LB", "ILB", "OLB", "MLB", "LOLB", "LILB", "MIKE", "WLB", "SLB"},
    "DB": {"CB", "DB", "FS", "SS", "S", "LCB", "RCB", "NB", "NCB", "NICKE", "NKL"},
}
BUCKET_OF = {pos: name for name, positions in BUCKETS.items() for pos in positions}


def _download(url: str, path: Path) -> Path | None:
    if path.exists() and path.stat().st_size > 0:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        resp = requests.get(url, timeout=90)
        resp.raise_for_status()
    except requests.RequestException:
        return None
    path.write_bytes(resp.content)
    return path


def _depth(seasons: list[int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    old, new = [], []
    for season in seasons:
        path = _download(DEPTH_URL.format(season=season), CACHE / f"depth_{season}.csv")
        if path is None:
            continue
        header = pd.read_csv(path, nrows=0)
        if "dt" in header.columns:
            frame = pd.read_csv(path, usecols=["dt", "team", "gsis_id", "pos_abb", "pos_rank"])
            frame["bucket"] = frame["pos_abb"].map(BUCKET_OF)
            frame = frame[(frame["pos_rank"] == 1) & frame["bucket"].notna()]
            new.append(frame.dropna(subset=["gsis_id"]))
        else:
            frame = pd.read_csv(path, usecols=[
                "season", "club_code", "week", "game_type", "depth_team",
                "depth_position", "gsis_id",
            ])
            old.append(frame)
    depth_old = pd.concat(old, ignore_index=True)
    depth_old = depth_old[depth_old["game_type"] == "REG"]
    depth_old["week"] = pd.to_numeric(depth_old["week"], errors="coerce")
    depth_old = depth_old.dropna(subset=["week", "gsis_id"])
    depth_old["week"] = depth_old["week"].astype(int)
    depth_old["bucket"] = depth_old["depth_position"].map(BUCKET_OF)
    depth_old = depth_old[(depth_old["depth_team"] == 1) & depth_old["bucket"].notna()]
    depth_new = pd.concat(new, ignore_index=True) if new else pd.DataFrame(
        columns=["dt", "team", "gsis_id", "bucket"]
    )
    if len(depth_new):
        depth_new["dt"] = pd.to_datetime(depth_new["dt"], utc=True)
    return depth_old, depth_new


def _continuity_new(depth: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    """Change counts from dated snapshots, comparing a week apart."""
    snaps = (
        depth.groupby(["team", "dt", "bucket"])["gsis_id"]
        .agg(frozenset)
        .unstack("bucket")
        .sort_index()
    )
    by_team = {}
    for team, frame in snaps.groupby(level=0):
        frame = frame.droplevel(0)
        by_team[team] = (frame.index, frame)
    rows = []
    for _, game in games.iterrows():
        date = pd.Timestamp(game["date"], tz="UTC")
        record = {"event_id": game["event_id"]}
        for side in ("home", "away"):
            team = game[f"{side}_team"]
            times, frame = by_team.get(team, (None, None))
            if times is None:
                for column in DEPTH:
                    record[f"{side}_{column}"] = np.nan
                continue
            current_i = times.searchsorted(date - pd.Timedelta(days=1), side="right") - 1
            prior_i = times.searchsorted(date - pd.Timedelta(days=8), side="right") - 1
            if current_i < 0 or prior_i < 0:
                for column in DEPTH:
                    record[f"{side}_{column}"] = np.nan
                continue
            current, prior = frame.iloc[current_i], frame.iloc[prior_i]
            counts = {}
            for bucket in BUCKETS:
                a, b = current.get(bucket), prior.get(bucket)
                counts[bucket] = len(a ^ b) if isinstance(a, frozenset) and isinstance(b, frozenset) else np.nan
            record[f"{side}_qb_change"] = float(counts["QB"] > 0) if not np.isnan(counts["QB"]) else np.nan
            record[f"{side}_ol_changes"] = counts["OL"]
            record[f"{side}_skill_changes"] = np.nansum([counts["RB"], counts["WR"], counts["TE"]])
            record[f"{side}_def_changes"] = np.nansum([counts["DL"], counts["LB"], counts["DB"]])
            record[f"{side}_starter_changes"] = np.nansum(list(counts.values()))
        rows.append(record)
    return pd.DataFrame(rows)


def _continuity(depth: pd.DataFrame) -> pd.DataFrame:
    pivot = (
        depth.set_index(["season", "week", "club_code", "bucket"])["gsis_id"]
        .groupby(level=[0, 1, 2, 3])
        .agg(frozenset)
        .unstack("bucket")
        .sort_index()
    )
    lookup = {key: row for key, row in pivot.iterrows()}
    rows = []
    for (season, week, club), row in lookup.items():
        prev = lookup.get((season, week - 1, club))
        record = {"season": season, "week": week, "club_code": club}
        for bucket in BUCKETS:
            current = row.get(bucket)
            previous = prev.get(bucket) if prev is not None else None
            if not isinstance(current, frozenset) or not isinstance(previous, frozenset):
                record[f"{bucket.lower()}_changed"] = np.nan
            else:
                record[f"{bucket.lower()}_changed"] = len(current ^ previous)
        rows.append(record)
    frame = pd.DataFrame(rows)
    frame["qb_change"] = (frame["qb_changed"] > 0).astype(float)
    frame.loc[frame["qb_changed"].isna(), "qb_change"] = np.nan
    frame["ol_changes"] = frame["ol_changed"]
    frame["skill_changes"] = frame[["rb_changed", "wr_changed", "te_changed"]].sum(axis=1, min_count=1)
    frame["def_changes"] = frame[["dl_changed", "lb_changed", "db_changed"]].sum(axis=1, min_count=1)
    frame["starter_changes"] = frame[
        ["qb_changed", "rb_changed", "wr_changed", "te_changed", "ol_changed", "dl_changed", "lb_changed", "db_changed"]
    ].sum(axis=1, min_count=1)
    return frame[["season", "week", "club_code"] + DEPTH]


def _officials(games: pd.DataFrame) -> pd.DataFrame:
    path = _download(OFFICIALS_URL, CACHE / "officials.csv")
    officials = pd.read_csv(path)
    refs = officials[officials["position"] == "Referee"][["game_id", "official_name"]]
    refs["old_game_id"] = refs["game_id"].astype(str)

    schedule_path = Path("/tmp/kaggle-source-cache/nfl/games.csv")
    if schedule_path.exists():
        schedule = pd.read_csv(schedule_path, usecols=["game_id", "old_game_id"])
    else:
        schedule = pd.read_csv(
            "https://github.com/nflverse/nflverse-data/releases/download/schedules/games.csv.gz",
            usecols=["game_id", "old_game_id"],
        )
    schedule["event_id"] = "nfl-" + schedule["game_id"].astype(str)
    schedule["old_game_id"] = schedule["old_game_id"].astype(str)
    refs = schedule.merge(refs[["old_game_id", "official_name"]], on="old_game_id", how="inner")

    frame = games[["event_id", "date", "target_home_win", "home_score", "away_score"]].merge(
        refs[["event_id", "official_name"]], on="event_id", how="left"
    )
    frame["total"] = frame["home_score"] + frame["away_score"]
    frame = frame.sort_values("date")
    grouped = frame.groupby("official_name")
    frame["ref_home_win_prior"] = grouped["target_home_win"].transform(
        lambda s: s.shift().expanding().mean()
    )
    frame["ref_total_prior"] = grouped["total"].transform(lambda s: s.shift().expanding().mean())
    frame["ref_games_prior"] = grouped.cumcount()
    return frame[["event_id"] + REF]


def _injuries(frame: pd.DataFrame) -> pd.DataFrame:
    seasons = sorted(int(s) for s in frame["season"].dropna().unique())
    frames = []
    for season in seasons:
        path = _download(INJURY_URL.format(season=season), CACHE / f"injuries_{season}.csv")
        if path is None:
            continue
        report = pd.read_csv(path)
        report["season"] = season
        frames.append(report)
    reports = pd.concat(frames, ignore_index=True)
    reports["team"] = reports["team"].astype(str).str.strip()
    reports["week"] = pd.to_numeric(reports["week"], errors="coerce")
    reports = reports.dropna(subset=["week"])
    reports["week"] = reports["week"].astype(int)
    reports["out"] = reports["report_status"].eq("Out").astype(int)
    reports["doubtful"] = reports["report_status"].eq("Doubtful").astype(int)
    reports["questionable"] = reports["report_status"].eq("Questionable").astype(int)
    reports["dnp"] = reports["practice_status"].eq("Did Not Participate In Practice").astype(int)
    reports["limited"] = reports["practice_status"].eq("Limited Participation in Practice").astype(int)
    reports["qb_out"] = (
        reports["position"].eq("QB") & reports["report_status"].isin(["Out", "Doubtful"])
    ).astype(int)
    reports["burden"] = reports["out"] + 0.5 * reports["doubtful"] + 0.25 * reports["questionable"]
    counts = (
        reports.groupby(["season", "week", "team"])[
            ["out", "doubtful", "questionable", "dnp", "limited", "qb_out", "burden"]
        ].sum().reset_index()
    )
    counts["reported"] = 1
    for side in ("home", "away"):
        merged = counts.rename(columns={
            "team": f"{side}_team",
            **{c: f"{side}_{c}" for c in ("out", "doubtful", "questionable", "dnp", "limited", "qb_out", "burden", "reported")},
        })
        frame = frame.merge(merged, on=["season", "week", f"{side}_team"], how="left")
        for column in ("out", "doubtful", "questionable", "dnp", "limited", "qb_out", "burden", "reported"):
            frame[f"{side}_{column}"] = frame[f"{side}_{column}"].fillna(0)
    for column in ("out", "doubtful", "questionable", "dnp", "limited", "qb_out", "burden"):
        frame[f"injury_{column}_diff"] = frame[f"home_{column}"] - frame[f"away_{column}"]
    return frame


def _features(frame: pd.DataFrame, extra: list[str]) -> list[str]:
    selected = []
    for column in frame.columns:
        if (
            column in META or column in INJURY or column in INJURY_RAW
            or column in DEPTH or column in REF or column in extra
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


def _fit(train, val, test, columns):
    best_name, best_model, best_loss = None, None, float("inf")
    for name, candidate in _candidates().items():
        candidate.fit(train[columns], train["target_home_win"])
        loss = float(log_loss(val["target_home_win"], candidate.predict_proba(val[columns])[:, 1]))
        if loss < best_loss:
            best_name, best_model, best_loss = name, candidate, loss
    probs = best_model.predict_proba(test[columns])[:, 1]
    return best_name, best_loss, probs


def _score(y, probs):
    return {
        "log_loss": round(float(log_loss(y, probs)), 4),
        "brier": round(float(brier_score_loss(y, probs)), 4),
        "accuracy": round(float(accuracy_score(y, (probs >= 0.5).astype(int))), 4),
        "auc": round(float(roc_auc_score(y, probs)), 4),
    }


def run() -> dict:
    games = pd.read_csv(DATA)
    parts = games["event_id"].str.extract(r"^nfl-(\d{4})_(\d{1,2})_")
    games["season"] = pd.to_numeric(parts[0], errors="coerce")
    games["week"] = pd.to_numeric(parts[1], errors="coerce")
    games = _injuries(games)

    seasons = sorted(int(s) for s in games["season"].dropna().unique() if s >= 2002)
    depth_old, depth_new = _depth(seasons)
    continuity = _continuity(depth_old)
    for side in ("home", "away"):
        merged = continuity.rename(columns={
            "club_code": f"{side}_team",
            **{c: f"{side}_{c}" for c in DEPTH},
        })
        games = games.merge(merged, on=["season", "week", f"{side}_team"], how="left")
    if len(depth_new):
        snap = _continuity_new(depth_new, games)
        snap = snap.rename(columns={c: f"{c}_snap" for c in snap.columns if c != "event_id"})
        games = games.merge(snap, on="event_id", how="left")
        for side in ("home", "away"):
            for column in DEPTH:
                games[f"{side}_{column}"] = games[f"{side}_{column}"].fillna(
                    games[f"{side}_{column}_snap"]
                )
        games = games.drop(columns=[c for c in games.columns if c.endswith("_snap")])
    for column in DEPTH:
        games[f"{column}_diff"] = games[f"home_{column}"] - games[f"away_{column}"]

    games = games.merge(_officials(games), on="event_id", how="left")

    base = _features(
        games,
        DEPTH + REF
        + [f"{side}_{c}" for side in ("home", "away") for c in DEPTH]
        + [f"{c}_diff" for c in DEPTH],
    )
    injury = base + INJURY
    depth = injury + [f"{c}_diff" for c in DEPTH]
    full = depth + REF

    train = games[games["split"] == "train"]
    val = games[games["split"] == "val"]
    test = games[games["split"] == "test"]
    y_test = test["target_home_win"].to_numpy()

    variants = {"base": base, "injury": injury, "injury_depth": depth, "injury_depth_ref": full}
    results, predictions = {}, {}
    for name, columns in variants.items():
        model, val_loss, probs = _fit(train, val, test, columns)
        predictions[name] = probs
        results[name] = {"model": model, "validation_log_loss": round(val_loss, 4), **_score(y_test, probs)}

    results["depth_minus_injury_ci95"] = _bootstrap(y_test, predictions["injury_depth"], predictions["injury"])
    results["full_minus_injury_ci95"] = _bootstrap(y_test, predictions["injury_depth_ref"], predictions["injury"])
    results["full_minus_base_ci95"] = _bootstrap(y_test, predictions["injury_depth_ref"], predictions["base"])
    results["rows"] = {"train": len(train), "val": len(val), "test": len(test)}
    results["coverage"] = {
        "depth_train": round(float(train["home_starter_changes"].notna().mean()), 4),
        "depth_test": round(float(test["home_starter_changes"].notna().mean()), 4),
        "referee_train": round(float(train["ref_home_win_prior"].notna().mean()), 4),
        "referee_test": round(float(test["ref_home_win_prior"].notna().mean()), 4),
        "injury_train": round(float(train["home_reported"].mean()), 4),
        "injury_test": round(float(test["home_reported"].mean()), 4),
    }
    results["base_features"] = base
    return results


def main() -> int:
    result = run()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
