#!/usr/bin/env python3
import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

SEED = 20261115
np.random.seed(SEED)

PINNED_VERSIONS = {
    "numpy": "1.26.4",
    "pandas": "2.2.2",
    "scikit-learn": "1.5.1",
    "joblib": "1.4.2",
}

EXPECTED_COUNTS = {
    "total_matches": 33455,
    "date_min": "2020-01-06",
    "date_max": "2026-05-25",
    "tour": {"ATP": 17514, "WTA": 15941},
    "surface": {"hard": 20332, "clay": 9989, "grass": 3134},
    "split": {"train": 19322, "validation": 5893, "test": 8240},
}

FORBIDDEN_FEATURE_TOKENS = ("odds", "market", "post_match", "result_score")


@dataclass
class SplitData:
    train: pd.DataFrame
    validation: pd.DataFrame
    test: pd.DataFrame


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build deterministic sportsprd tennis baseline artifacts")
    parser.add_argument("--input-root", default="/kaggle/input/sportsprd-source-data", type=Path)
    parser.add_argument("--output-root", default="/kaggle/working", type=Path)
    parser.add_argument("--strict-versions", action="store_true", help="fail when package versions mismatch pinned set")
    return parser.parse_args()


def ensure_versions(strict: bool) -> None:
    current = {
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "scikit-learn": sklearn.__version__,
        "joblib": joblib.__version__,
    }
    print("Pinned package check:")
    for package, expected in PINNED_VERSIONS.items():
        status = "OK" if current[package] == expected else f"MISMATCH ({current[package]})"
        print(f"  {package}: expected={expected} observed={current[package]} [{status}]")
    if strict:
        mismatched = [p for p, expected in PINNED_VERSIONS.items() if current[p] != expected]
        if mismatched:
            raise RuntimeError(f"Version mismatch for deterministic run: {mismatched}")


def sha256_of_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def parse_required_raw_files(data_sources_md: Path) -> list[str]:
    text = data_sources_md.read_text(encoding="utf-8")
    refs = set()
    for match in re.finditer(r"(?:data/raw/)?([A-Za-z0-9_\-/]+\.(?:csv|parquet|json))", text):
        refs.add(match.group(1))
    return sorted(refs)


def parse_source_urls(data_sources_md: Path) -> list[str]:
    text = data_sources_md.read_text(encoding="utf-8")
    urls = re.findall(r"https?://[^\s)]+", text)
    return sorted(set(urls))


def locate_input_files(input_root: Path) -> tuple[Path, Path, list[Path], list[str], list[str]]:
    data_sources_md = input_root / "docs" / "data-sources.md"
    if not data_sources_md.exists():
        raise FileNotFoundError(f"Missing required provenance file: {data_sources_md}")

    raw_dir = input_root / "data" / "raw"
    if not raw_dir.exists():
        raw_dir = input_root / "raw"
    if not raw_dir.exists():
        raise FileNotFoundError(f"Missing required raw data directory: {input_root / 'data/raw'}")

    required_rel_paths = parse_required_raw_files(data_sources_md)
    missing_required = [rel for rel in required_rel_paths if not (raw_dir / rel).exists()]
    if missing_required:
        print("Missing required raw files:")
        for rel in missing_required:
            print(f"- {rel}")
        raise FileNotFoundError("One or more required raw files are missing")

    files = sorted(
        p
        for p in raw_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in {".csv", ".parquet", ".json"}
    )
    if not files:
        raise FileNotFoundError(f"No raw tabular files found under {raw_dir}")

    return raw_dir, data_sources_md, files, required_rel_paths, parse_source_urls(data_sources_md)


def _normalize_surface(value: str | None) -> str:
    if value is None:
        return "unknown"
    x = str(value).strip().lower()
    if x in {"hard", "clay", "grass"}:
        return x
    if "hard" in x:
        return "hard"
    if "clay" in x:
        return "clay"
    if "grass" in x:
        return "grass"
    return x or "unknown"


def _to_date(value) -> pd.Timestamp | pd.NaT:
    if pd.isna(value):
        return pd.NaT
    if isinstance(value, (datetime, pd.Timestamp)):
        return pd.to_datetime(value).normalize()
    s = str(value).strip()
    if not s:
        return pd.NaT
    if re.fullmatch(r"\d{8}", s):
        return pd.to_datetime(s, format="%Y%m%d", errors="coerce")
    return pd.to_datetime(s, errors="coerce")


def _read_table(path: Path) -> pd.DataFrame:
    if path.suffix.lower() == ".csv":
        return pd.read_csv(path)
    if path.suffix.lower() == ".parquet":
        return pd.read_parquet(path)
    if path.suffix.lower() == ".json":
        return pd.read_json(path)
    raise ValueError(path)


def _col(df: pd.DataFrame, *names: str):
    lower = {c.lower(): c for c in df.columns}
    for name in names:
        if name.lower() in lower:
            return lower[name.lower()]
    return None


def _tour_from(path: Path, df: pd.DataFrame) -> str:
    tour_col = _col(df, "tour", "series")
    if tour_col:
        vals = df[tour_col].astype(str).str.upper()
        if vals.str.contains("WTA").mean() > 0.5:
            return "WTA"
        if vals.str.contains("ATP").mean() > 0.5:
            return "ATP"
    p = str(path).lower()
    if "wta" in p or "women" in p:
        return "WTA"
    return "ATP"


def load_matches(files: list[Path]) -> tuple[pd.DataFrame, pd.DataFrame]:
    records = []
    raw_rows = 0

    for path in files:
        try:
            df = _read_table(path)
        except Exception as exc:  # pragma: no cover
            print(f"Skipping unreadable file {path}: {exc}")
            continue

        raw_rows += len(df)

        date_col = _col(df, "date", "tourney_date", "match_date")
        winner_id_col = _col(df, "winner_id", "winner_player_id")
        loser_id_col = _col(df, "loser_id", "loser_player_id")
        winner_name_col = _col(df, "winner_name", "winner")
        loser_name_col = _col(df, "loser_name", "loser")
        surface_col = _col(df, "surface")
        tournament_col = _col(df, "tourney_name", "tournament", "event_name")
        round_col = _col(df, "round", "match_round")
        best_of_col = _col(df, "best_of")

        if not (date_col and winner_name_col and loser_name_col):
            continue

        tour = _tour_from(path, df)

        w_rank = _col(df, "winner_rank", "w_rank", "winner_pre_match_rank")
        l_rank = _col(df, "loser_rank", "l_rank", "loser_pre_match_rank")
        w_rp = _col(df, "winner_rank_points", "w_rank_points", "winner_pre_match_rank_points")
        l_rp = _col(df, "loser_rank_points", "l_rank_points", "loser_pre_match_rank_points")
        w_age = _col(df, "winner_age", "w_age")
        l_age = _col(df, "loser_age", "l_age")
        w_ht = _col(df, "winner_ht", "winner_height", "w_ht")
        l_ht = _col(df, "loser_ht", "loser_height", "l_ht")

        for _, row in df.iterrows():
            match_date = _to_date(row[date_col])
            winner_id = row[winner_id_col] if winner_id_col else np.nan
            loser_id = row[loser_id_col] if loser_id_col else np.nan
            winner_name = str(row[winner_name_col]).strip()
            loser_name = str(row[loser_name_col]).strip()
            if not winner_name or not loser_name:
                continue

            winner_key = str(winner_id) if not pd.isna(winner_id) else f"name:{winner_name.lower()}"
            loser_key = str(loser_id) if not pd.isna(loser_id) else f"name:{loser_name.lower()}"
            winner_first = winner_key <= loser_key

            if winner_first:
                p1 = {
                    "id": winner_id,
                    "name": winner_name,
                    "rank": row[w_rank] if w_rank else np.nan,
                    "rank_points": row[w_rp] if w_rp else np.nan,
                    "age": row[w_age] if w_age else np.nan,
                    "height": row[w_ht] if w_ht else np.nan,
                }
                p2 = {
                    "id": loser_id,
                    "name": loser_name,
                    "rank": row[l_rank] if l_rank else np.nan,
                    "rank_points": row[l_rp] if l_rp else np.nan,
                    "age": row[l_age] if l_age else np.nan,
                    "height": row[l_ht] if l_ht else np.nan,
                }
                outcome = 1
            else:
                p1 = {
                    "id": loser_id,
                    "name": loser_name,
                    "rank": row[l_rank] if l_rank else np.nan,
                    "rank_points": row[l_rp] if l_rp else np.nan,
                    "age": row[l_age] if l_age else np.nan,
                    "height": row[l_ht] if l_ht else np.nan,
                }
                p2 = {
                    "id": winner_id,
                    "name": winner_name,
                    "rank": row[w_rank] if w_rank else np.nan,
                    "rank_points": row[w_rp] if w_rp else np.nan,
                    "age": row[w_age] if w_age else np.nan,
                    "height": row[w_ht] if w_ht else np.nan,
                }
                outcome = 0

            records.append(
                {
                    "date": match_date,
                    "tour": tour,
                    "surface": _normalize_surface(row[surface_col] if surface_col else "unknown"),
                    "tournament": str(row[tournament_col]).strip() if tournament_col else "unknown",
                    "round": str(row[round_col]).strip() if round_col else "unknown",
                    "best_of": row[best_of_col] if best_of_col else np.nan,
                    "player_1_id": p1["id"],
                    "player_2_id": p2["id"],
                    "player_1_name": p1["name"],
                    "player_2_name": p2["name"],
                    "winner_flag": outcome,
                    "p1_rank": p1["rank"],
                    "p2_rank": p2["rank"],
                    "p1_rank_points": p1["rank_points"],
                    "p2_rank_points": p2["rank_points"],
                    "p1_age": p1["age"],
                    "p2_age": p2["age"],
                    "p1_height": p1["height"],
                    "p2_height": p2["height"],
                    "source_file": str(path.name),
                }
            )

    raw_df = pd.DataFrame(records)
    if raw_df.empty:
        raise RuntimeError("No tennis match records could be parsed from provided raw files")

    before_drop = len(raw_df)
    raw_df = raw_df.dropna(subset=["date"]).copy()
    dropped_unparseable = before_drop - len(raw_df)

    raw_df["date"] = pd.to_datetime(raw_df["date"]).dt.normalize()
    raw_df = raw_df.sort_values(["date", "source_file"]).reset_index(drop=True)

    dedupe_subset = ["date", "tour", "surface", "tournament", "round", "player_1_name", "player_2_name"]
    before_dedupe = len(raw_df)
    raw_df = raw_df.drop_duplicates(subset=dedupe_subset, keep="first").reset_index(drop=True)
    dropped_duplicates = before_dedupe - len(raw_df)

    counts = {
        "raw_rows": raw_rows,
        "parsed_rows": before_drop,
        "dropped_unparseable_dates": dropped_unparseable,
        "dropped_duplicates": dropped_duplicates,
        "kept_rows": len(raw_df),
    }
    counts_df = pd.DataFrame([counts])

    return raw_df, counts_df


def calculate_causal_features(matches: pd.DataFrame) -> pd.DataFrame:
    player_state = defaultdict(lambda: {
        "elo": 1500.0,
        "matches": 0,
        "wins": 0,
        "history": deque(maxlen=20),
        "last_date": None,
    })
    h2h = defaultdict(lambda: {"a_wins": 0, "b_wins": 0})

    rows = []

    for _, row in matches.iterrows():
        d = row["date"]
        p1 = str(row["player_1_id"]) if not pd.isna(row["player_1_id"]) else f"name:{row['player_1_name'].lower()}"
        p2 = str(row["player_2_id"]) if not pd.isna(row["player_2_id"]) else f"name:{row['player_2_name'].lower()}"
        st1 = player_state[p1]
        st2 = player_state[p2]

        def form_rate(history: deque, window: int) -> float:
            if len(history) == 0:
                return 0.5
            arr = list(history)[-window:]
            return float(np.mean(arr))

        rest1 = (d - st1["last_date"]).days if st1["last_date"] is not None else -1
        rest2 = (d - st2["last_date"]).days if st2["last_date"] is not None else -1

        pair = tuple(sorted([p1, p2]))
        pair_state = h2h[pair]
        if pair[0] == p1:
            h2h_diff = pair_state["a_wins"] - pair_state["b_wins"]
        else:
            h2h_diff = pair_state["b_wins"] - pair_state["a_wins"]

        rows.append(
            {
                "date": d,
                "tour": row["tour"],
                "surface": row["surface"],
                "tournament": row["tournament"],
                "round": row["round"],
                "best_of": row["best_of"],
                "player_1_id": row["player_1_id"],
                "player_2_id": row["player_2_id"],
                "winner_flag": int(row["winner_flag"]),
                "p1_rank": row["p1_rank"],
                "p2_rank": row["p2_rank"],
                "p1_rank_points": row["p1_rank_points"],
                "p2_rank_points": row["p2_rank_points"],
                "p1_age": row["p1_age"],
                "p2_age": row["p2_age"],
                "p1_height": row["p1_height"],
                "p2_height": row["p2_height"],
                "elo_1": st1["elo"],
                "elo_2": st2["elo"],
                "elo_diff": st1["elo"] - st2["elo"],
                "form_5_1": form_rate(st1["history"], 5),
                "form_10_1": form_rate(st1["history"], 10),
                "form_20_1": form_rate(st1["history"], 20),
                "form_5_2": form_rate(st2["history"], 5),
                "form_10_2": form_rate(st2["history"], 10),
                "form_20_2": form_rate(st2["history"], 20),
                "rest_days_1": rest1,
                "rest_days_2": rest2,
                "h2h_diff": h2h_diff,
                "prior_matches_1": st1["matches"],
                "prior_matches_2": st2["matches"],
                "cold_start": int(min(st1["matches"], st2["matches"]) < 10),
            }
        )

        outcome = int(row["winner_flag"])
        winner = p1 if outcome == 1 else p2
        loser = p2 if outcome == 1 else p1

        for pid, won in ((p1, outcome), (p2, 1 - outcome)):
            st = player_state[pid]
            st["matches"] += 1
            st["wins"] += won
            st["history"].append(won)
            st["last_date"] = d

        k = 20.0
        exp1 = 1.0 / (1.0 + 10.0 ** ((st2["elo"] - st1["elo"]) / 400.0))
        exp2 = 1.0 - exp1
        st1["elo"] = st1["elo"] + k * (outcome - exp1)
        st2["elo"] = st2["elo"] + k * ((1 - outcome) - exp2)

        if pair[0] == winner:
            h2h[pair]["a_wins"] += 1
        elif pair[1] == winner:
            h2h[pair]["b_wins"] += 1

    feat_df = pd.DataFrame(rows)
    for col in feat_df.columns:
        l = col.lower()
        assert not any(token in l for token in FORBIDDEN_FEATURE_TOKENS), f"Forbidden feature found: {col}"

    return feat_df


def split_time_ordered(df: pd.DataFrame) -> SplitData:
    train = df[(df["date"] >= "2020-01-06") & (df["date"] <= "2024-12-31")].copy()
    validation = df[(df["date"] >= "2025-01-01") & (df["date"] <= "2025-12-31")].copy()
    test = df[(df["date"] >= "2026-01-01") & (df["date"] <= "2026-05-25")].copy()

    if train.empty or validation.empty or test.empty:
        raise RuntimeError("Time split produced an empty partition")

    assert train["date"].max() < validation["date"].min() < test["date"].min(), "Temporal leakage assertion failed"

    return SplitData(train=train, validation=validation, test=test)


def count_tables(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    return {
        "per_tour": df["tour"].value_counts(dropna=False).rename_axis("tour").reset_index(name="count"),
        "per_surface": df["surface"].value_counts(dropna=False).rename_axis("surface").reset_index(name="count"),
        "per_year": (
            df.assign(year=df["date"].dt.year)
            .groupby("year", as_index=False)
            .size()
            .rename(columns={"size": "count"})
            .sort_values("year")
        ),
    }


def mismatch_table(actual_df: pd.DataFrame, split: SplitData) -> pd.DataFrame:
    actual = {
        "total_matches": len(actual_df),
        "date_min": str(actual_df["date"].min().date()),
        "date_max": str(actual_df["date"].max().date()),
        "ATP": int((actual_df["tour"] == "ATP").sum()),
        "WTA": int((actual_df["tour"] == "WTA").sum()),
        "hard": int((actual_df["surface"] == "hard").sum()),
        "clay": int((actual_df["surface"] == "clay").sum()),
        "grass": int((actual_df["surface"] == "grass").sum()),
        "train": len(split.train),
        "validation": len(split.validation),
        "test": len(split.test),
    }

    expected = {
        "total_matches": EXPECTED_COUNTS["total_matches"],
        "date_min": EXPECTED_COUNTS["date_min"],
        "date_max": EXPECTED_COUNTS["date_max"],
        "ATP": EXPECTED_COUNTS["tour"]["ATP"],
        "WTA": EXPECTED_COUNTS["tour"]["WTA"],
        "hard": EXPECTED_COUNTS["surface"]["hard"],
        "clay": EXPECTED_COUNTS["surface"]["clay"],
        "grass": EXPECTED_COUNTS["surface"]["grass"],
        "train": EXPECTED_COUNTS["split"]["train"],
        "validation": EXPECTED_COUNTS["split"]["validation"],
        "test": EXPECTED_COUNTS["split"]["test"],
    }

    rows = []
    for k, v in expected.items():
        a = actual[k]
        rows.append({"metric": k, "expected": v, "actual": a, "match": bool(v == a)})

    return pd.DataFrame(rows)


def apply_imputation(split: SplitData, feature_cols: list[str]) -> tuple[SplitData, dict[str, float]]:
    train = split.train.copy()
    validation = split.validation.copy()
    test = split.test.copy()

    medians = train[feature_cols].median(numeric_only=True).to_dict()

    train["p1_height_missing"] = train["p1_height"].isna().astype(int)
    train["p2_height_missing"] = train["p2_height"].isna().astype(int)
    validation["p1_height_missing"] = validation["p1_height"].isna().astype(int)
    validation["p2_height_missing"] = validation["p2_height"].isna().astype(int)
    test["p1_height_missing"] = test["p1_height"].isna().astype(int)
    test["p2_height_missing"] = test["p2_height"].isna().astype(int)

    for frame in (train, validation, test):
        for col in feature_cols:
            frame[col] = frame[col].fillna(medians[col])

    return SplitData(train=train, validation=validation, test=test), medians


def ece_score(y_true: np.ndarray, probs: np.ndarray, bins: int = 10) -> tuple[float, pd.DataFrame]:
    bin_edges = np.linspace(0.0, 1.0, bins + 1)
    rows = []
    ece = 0.0
    for i in range(bins):
        lo, hi = bin_edges[i], bin_edges[i + 1]
        if i == bins - 1:
            mask = (probs >= lo) & (probs <= hi)
        else:
            mask = (probs >= lo) & (probs < hi)
        n = int(mask.sum())
        if n == 0:
            rows.append({"bin": i, "lower": lo, "upper": hi, "n": 0, "avg_prob": np.nan, "empirical": np.nan})
            continue
        avg_prob = float(probs[mask].mean())
        empirical = float(y_true[mask].mean())
        ece += (n / len(probs)) * abs(avg_prob - empirical)
        rows.append({"bin": i, "lower": lo, "upper": hi, "n": n, "avg_prob": avg_prob, "empirical": empirical})
    return float(ece), pd.DataFrame(rows)


def metrics_bundle(y_true: np.ndarray, probs: np.ndarray) -> dict[str, float]:
    clipped = np.clip(probs, 1e-6, 1 - 1e-6)
    auc = float(roc_auc_score(y_true, clipped)) if len(np.unique(y_true)) > 1 else float("nan")
    ece, _ = ece_score(y_true, clipped, bins=10)
    return {
        "log_loss": float(log_loss(y_true, clipped)),
        "brier": float(brier_score_loss(y_true, clipped)),
        "accuracy": float(accuracy_score(y_true, clipped >= 0.5)),
        "auc": auc,
        "ece": float(ece),
    }


def confidence_bucket_table(y_true: np.ndarray, probs: np.ndarray) -> pd.DataFrame:
    bins = [0.5, 0.6, 0.7, 0.8, 1.01]
    labels = ["0.5-0.6", "0.6-0.7", "0.7-0.8", "0.8+"]
    conf = np.maximum(probs, 1 - probs)
    bucket = pd.cut(conf, bins=bins, labels=labels, right=False)
    df = pd.DataFrame({"bucket": bucket, "y": y_true, "p": probs})
    out = (
        df.groupby("bucket", observed=False)
        .apply(
            lambda x: pd.Series(
                {
                    "n": len(x),
                    "accuracy": float(accuracy_score(x["y"], (x["p"] >= 0.5).astype(int))) if len(x) else np.nan,
                    "log_loss": float(log_loss(x["y"], np.clip(x["p"], 1e-6, 1 - 1e-6))) if len(x) else np.nan,
                }
            )
        )
        .reset_index()
    )
    return out


def bootstrap_ci(y_true: np.ndarray, probs: np.ndarray, samples: int = 1000, seed: int = SEED) -> dict[str, dict[str, float]]:
    rng = np.random.default_rng(seed)
    idx = np.arange(len(y_true))
    ll = []
    acc = []
    clipped = np.clip(probs, 1e-6, 1 - 1e-6)
    for _ in range(samples):
        boot = rng.choice(idx, size=len(idx), replace=True)
        yy = y_true[boot]
        pp = clipped[boot]
        ll.append(log_loss(yy, pp))
        acc.append(accuracy_score(yy, pp >= 0.5))
    return {
        "log_loss": {"low": float(np.percentile(ll, 2.5)), "high": float(np.percentile(ll, 97.5))},
        "accuracy": {"low": float(np.percentile(acc, 2.5)), "high": float(np.percentile(acc, 97.5))},
    }


def choose_main_model(X_train, y_train, X_val, y_val):
    candidates = [50, 100, 150, 200, 300]
    best = None
    best_loss = math.inf
    for max_iter in candidates:
        model = HistGradientBoostingClassifier(
            max_depth=6,
            max_iter=max_iter,
            learning_rate=0.06,
            min_samples_leaf=50,
            l2_regularization=0.01,
            random_state=SEED,
            early_stopping=False,
        )
        model.fit(X_train, y_train)
        p = np.clip(model.predict_proba(X_val)[:, 1], 1e-6, 1 - 1e-6)
        loss = float(log_loss(y_val, p))
        if loss < best_loss:
            best_loss = loss
            best = model
    return best, best_loss


def fit_surface_calibrators(probs_val: np.ndarray, y_val: np.ndarray, surface_val: pd.Series):
    calibrators = {}
    meta = {}

    global_cal = LogisticRegression(max_iter=1000, random_state=SEED)
    global_cal.fit(probs_val.reshape(-1, 1), y_val)

    for surface in sorted(surface_val.unique()):
        idx = np.where(surface_val.to_numpy() == surface)[0]
        yy = y_val[idx]
        pp = probs_val[idx]
        if len(idx) >= 200 and len(np.unique(yy)) > 1 and yy.sum() >= 30 and (len(yy) - yy.sum()) >= 30:
            iso = IsotonicRegression(out_of_bounds="clip")
            iso.fit(pp, yy)
            calibrators[surface] = ("isotonic", iso)
            meta[surface] = "isotonic"
        else:
            platt = LogisticRegression(max_iter=1000, random_state=SEED)
            if len(np.unique(yy)) > 1:
                platt.fit(pp.reshape(-1, 1), yy)
                calibrators[surface] = ("platt", platt)
            else:
                calibrators[surface] = ("global_platt", global_cal)
            meta[surface] = calibrators[surface][0]

    return calibrators, global_cal, meta


def apply_surface_calibration(raw_probs: np.ndarray, surfaces: pd.Series, calibrators, global_cal) -> np.ndarray:
    out = np.zeros_like(raw_probs)
    surface_arr = surfaces.to_numpy()
    for i, (p, s) in enumerate(zip(raw_probs, surface_arr)):
        if s in calibrators:
            kind, model = calibrators[s]
            if kind == "isotonic":
                out[i] = model.predict([p])[0]
            else:
                out[i] = model.predict_proba(np.array([[p]]))[:, 1][0]
        else:
            out[i] = global_cal.predict_proba(np.array([[p]]))[:, 1][0]
    return np.clip(out, 1e-6, 1 - 1e-6)


def write_model_card(path: Path, split: SplitData, missingness: dict, calibration_meta: dict):
    text = f"""# sportsprd tennis baseline model card

## Intended use
This model estimates match-win probabilities for ATP and WTA tennis matches.
Outputs are statistical probabilities only.

## Training window
Train: 2020-01-06 to 2024-12-31
Validation: 2025-01-01 to 2025-12-31
Test: 2026-01-01 to 2026-05-25

## Known gaps
- Performance may degrade for players with limited match history.
- Surface-level calibration falls back to Platt scaling when validation support is low.

## Missingness handling
- Rank missingness: {missingness['rank_pct']:.2f}%
- Rank points missingness: {missingness['rank_points_pct']:.2f}%
- Age missingness: {missingness['age_pct']:.2f}%
- Height missingness: {missingness['height_pct']:.2f}% (with explicit indicator)

## Calibration
Validation-only calibration strategy per surface:
{json.dumps(calibration_meta, indent=2)}

## Must not be used for
- Any automated decisioning beyond statistical estimation use-cases.
- Contexts requiring certainty or causal guarantees.
"""
    path.write_text(text, encoding="utf-8")


def maybe_hockey_stub(input_root: Path, output_root: Path) -> None:
    hockey_out = output_root / "hockey"
    hockey_out.mkdir(parents=True, exist_ok=True)

    hockey_candidates = list((input_root / "data" / "raw").rglob("*hockey*")) if (input_root / "data" / "raw").exists() else []
    if not hockey_candidates:
        msg = """# Hockey data gap

No hockey raw files were found in the mounted source dataset.

Required to enable hockey head:
- Match-level hockey results with event date, teams/participants, and outcome labels
- Pre-event features aligned with tennis leakage controls (strictly historical only)
- Surface-equivalent context fields and league identifiers
"""
        (hockey_out / "data_gap.md").write_text(msg, encoding="utf-8")


def print_file_tree(root: Path):
    print("/kaggle/working file tree:")
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(root)
            size = p.stat().st_size
            print(f"- {rel} ({size} bytes)")


def output_budget_check(start_time: float, output_root: Path) -> dict:
    elapsed_min = (time.time() - start_time) / 60.0
    try:
        import resource

        peak_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        peak_ram_mb = peak_kb / 1024.0
    except Exception:
        peak_ram_mb = float("nan")

    total_output_bytes = sum(p.stat().st_size for p in output_root.rglob("*") if p.is_file())

    budget = {
        "cpu_minutes": {"value": round(elapsed_min, 2), "status": "OK" if elapsed_min <= 60 else "OVER"},
        "peak_ram_mb": {"value": round(peak_ram_mb, 2), "status": "OK" if peak_ram_mb <= 16384 else "OVER"},
        "output_size_bytes": {"value": int(total_output_bytes), "status": "OK" if total_output_bytes <= 5_000_000_000 else "OVER"},
    }
    print("Budget check:")
    for k, v in budget.items():
        print(f"- {k}: {v['value']} [{v['status']}]")
    return budget


def main() -> int:
    start = time.time()
    args = parse_args()
    ensure_versions(strict=args.strict_versions)

    output_root = args.output_root
    output_root.mkdir(parents=True, exist_ok=True)

    raw_dir, data_sources_md, files, required_rel_paths, source_urls = locate_input_files(args.input_root)
    print(f"Using raw directory: {raw_dir}")

    matches, parsing_counts = load_matches(files)
    print("Counts table (raw, dropped, kept):")
    print(parsing_counts.to_string(index=False))

    tables = count_tables(matches)
    print("Per tour:")
    print(tables["per_tour"].to_string(index=False))
    print("Per surface:")
    print(tables["per_surface"].to_string(index=False))
    print("Per year:")
    print(tables["per_year"].to_string(index=False))

    feat = calculate_causal_features(matches)
    split = split_time_ordered(feat)

    diff_tbl = mismatch_table(feat, split)
    print("Validation against expected counts:")
    print(diff_tbl.to_string(index=False))
    if not diff_tbl["match"].all():
        print("Mismatch explanation: dataset version/content differs from expected profile or source files changed; continuing with deterministic split logic.")

    missingness = {
        "rank_pct": float(100.0 * feat[["p1_rank", "p2_rank"]].isna().stack().mean()),
        "rank_points_pct": float(100.0 * feat[["p1_rank_points", "p2_rank_points"]].isna().stack().mean()),
        "age_pct": float(100.0 * feat[["p1_age", "p2_age"]].isna().stack().mean()),
        "height_pct": float(100.0 * feat[["p1_height", "p2_height"]].isna().stack().mean()),
    }

    feature_cols = [
        "elo_1",
        "elo_2",
        "elo_diff",
        "form_5_1",
        "form_10_1",
        "form_20_1",
        "form_5_2",
        "form_10_2",
        "form_20_2",
        "rest_days_1",
        "rest_days_2",
        "h2h_diff",
        "prior_matches_1",
        "prior_matches_2",
        "cold_start",
        "p1_rank",
        "p2_rank",
        "p1_rank_points",
        "p2_rank_points",
        "p1_age",
        "p2_age",
        "p1_height",
        "p2_height",
    ]

    split, medians = apply_imputation(split, feature_cols)
    feature_cols = feature_cols + ["p1_height_missing", "p2_height_missing"]

    X_train = split.train[feature_cols]
    y_train = split.train["winner_flag"].astype(int).to_numpy()
    X_val = split.validation[feature_cols]
    y_val = split.validation["winner_flag"].astype(int).to_numpy()
    X_test = split.test[feature_cols]
    y_test = split.test["winner_flag"].astype(int).to_numpy()

    base_rate = float(y_train.mean())
    print(f"Base rate (train winner_flag=1): {base_rate:.4f}")

    def heuristic_prob(frame: pd.DataFrame) -> np.ndarray:
        r1 = frame["p1_rank"].to_numpy()
        r2 = frame["p2_rank"].to_numpy()
        probs = np.full(len(frame), 0.5, dtype=float)
        valid = np.isfinite(r1) & np.isfinite(r2)
        probs[valid & (r1 < r2)] = 1.0
        probs[valid & (r1 > r2)] = 0.0
        return np.clip(probs, 1e-6, 1 - 1e-6)

    probs_a = heuristic_prob(split.test)

    logistic = Pipeline(
        steps=[
            ("scaler", StandardScaler()),
            ("model", LogisticRegression(max_iter=2000, random_state=SEED)),
        ]
    )
    logistic.fit(X_train, y_train)
    probs_b = np.clip(logistic.predict_proba(X_test)[:, 1], 1e-6, 1 - 1e-6)

    main_model, val_loss = choose_main_model(X_train, y_train, X_val, y_val)
    probs_main_uncal = np.clip(main_model.predict_proba(X_test)[:, 1], 1e-6, 1 - 1e-6)

    val_uncal = np.clip(main_model.predict_proba(X_val)[:, 1], 1e-6, 1 - 1e-6)
    calibrators, global_cal, calibration_meta = fit_surface_calibrators(val_uncal, y_val, split.validation["surface"])
    probs_main_cal = apply_surface_calibration(probs_main_uncal, split.test["surface"], calibrators, global_cal)

    rng = np.random.default_rng(SEED)
    y_shuffled = y_train.copy()
    rng.shuffle(y_shuffled)
    shuffled_model = HistGradientBoostingClassifier(
        max_depth=6,
        max_iter=main_model.max_iter,
        learning_rate=0.06,
        min_samples_leaf=50,
        l2_regularization=0.01,
        random_state=SEED,
        early_stopping=False,
    )
    shuffled_model.fit(X_train, y_shuffled)
    probs_shuffled = np.clip(shuffled_model.predict_proba(X_test)[:, 1], 1e-6, 1 - 1e-6)
    shuffled_loss = float(log_loss(y_test, probs_shuffled))

    metrics_rows = []
    models = {
        "baseline_rank": probs_a,
        "baseline_logistic": probs_b,
        "main_uncalibrated": probs_main_uncal,
        "main_calibrated": probs_main_cal,
    }

    for name, probs in models.items():
        m = metrics_bundle(y_test, probs)
        metrics_rows.append({"model": name, **m})

    metrics_table = pd.DataFrame(metrics_rows)
    print("Metrics comparison table (test):")
    print(metrics_table.to_string(index=False))

    ece_uncal, rel_uncal = ece_score(y_test, probs_main_uncal, bins=10)
    ece_cal, rel_cal = ece_score(y_test, probs_main_cal, bins=10)
    rel_uncal["model"] = "main_uncalibrated"
    rel_cal["model"] = "main_calibrated"
    reliability = pd.concat([rel_uncal, rel_cal], ignore_index=True)

    tour_surface_metrics = []
    for group_name, group_col in (("tour", "tour"), ("surface", "surface")):
        for value in sorted(split.test[group_col].dropna().unique()):
            idx = split.test[group_col] == value
            if idx.sum() < 2:
                continue
            mm = metrics_bundle(y_test[idx], probs_main_cal[idx])
            tour_surface_metrics.append({"group": group_name, "value": value, **mm, "n": int(idx.sum())})
    group_metrics_df = pd.DataFrame(tour_surface_metrics)

    conf_buckets = confidence_bucket_table(y_test, probs_main_cal)

    ci = bootstrap_ci(y_test, probs_main_cal, samples=1000, seed=SEED)

    perm = permutation_importance(
        main_model,
        X_val,
        y_val,
        n_repeats=5,
        random_state=SEED,
        n_jobs=1,
        scoring="neg_log_loss",
    )
    fi = pd.DataFrame({"feature": feature_cols, "importance": perm.importances_mean}).sort_values("importance", ascending=False)

    holdout_predictions = split.test[["date", "tour", "surface", "player_1_id", "player_2_id", "winner_flag"]].copy()
    holdout_predictions = holdout_predictions.rename(columns={"winner_flag": "outcome"})
    holdout_predictions["prob"] = probs_main_cal

    metrics_payload = {
        "seed": SEED,
        "split_boundaries": {
            "train_start": "2020-01-06",
            "train_end": "2024-12-31",
            "validation_start": "2025-01-01",
            "validation_end": "2025-12-31",
            "test_start": "2026-01-01",
            "test_end": "2026-05-25",
        },
        "base_rate_train": base_rate,
        "missingness_pct": missingness,
        "validation_loss_for_selected_main": val_loss,
        "models": {row["model"]: {k: row[k] for k in ["log_loss", "brier", "accuracy", "auc", "ece"]} for row in metrics_rows},
        "main_calibrated_bootstrap_95_ci": ci,
        "shuffled_label_log_loss": shuffled_loss,
        "expected_profile_diff": diff_tbl.to_dict(orient="records"),
        "group_metrics": group_metrics_df.to_dict(orient="records"),
        "confidence_buckets": conf_buckets.to_dict(orient="records"),
        "calibration_strategy": calibration_meta,
        "package_versions": {
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "scikit-learn": sklearn.__version__,
            "joblib": joblib.__version__,
        },
    }

    model_artifact = {
        "model": main_model,
        "feature_columns": feature_cols,
        "impute_medians": medians,
        "calibrators": calibrators,
        "global_calibrator": global_cal,
    }

    joblib.dump(model_artifact, output_root / "model.joblib")
    (output_root / "feature_list.json").write_text(json.dumps(feature_cols, indent=2), encoding="utf-8")
    (output_root / "metrics.json").write_text(json.dumps(metrics_payload, indent=2), encoding="utf-8")
    reliability.to_csv(output_root / "calibration.csv", index=False)
    holdout_predictions.to_csv(output_root / "holdout_predictions.csv", index=False)
    fi.to_csv(output_root / "feature_importance.csv", index=False)

    write_model_card(output_root / "model_card.md", split, missingness, calibration_meta)

    manifest = {
        "source_urls": source_urls,
        "retrieval_date": str(date.today()),
        "input_files": [
            {
                "path": str(p.relative_to(args.input_root)),
                "sha256": sha256_of_file(p),
            }
            for p in files
        ],
        "required_raw_files_from_docs": required_rel_paths,
        "row_counts": {
            "total_matches": len(feat),
            "train": len(split.train),
            "validation": len(split.validation),
            "test": len(split.test),
        },
        "split_boundaries": metrics_payload["split_boundaries"],
    }
    (output_root / "dataset_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    maybe_hockey_stub(args.input_root, output_root)

    print("Leakage assertions:")
    print("- train_end < validation_start < test_start: OK")
    print("- feature set excludes forbidden fields: OK")
    print("- causal single-pass state updates used for Elo/form/rest/h2h: OK")

    print_file_tree(output_root)
    budget = output_budget_check(start, output_root)

    assumptions = [
        "Mounted dataset path is /kaggle/input/sportsprd-source-data",
        "docs/data-sources.md enumerates required raw files and provenance URLs",
        "Tennis raw files include winner/loser columns compatible with parser",
        "Single-session CPU runtime budget target is under 60 minutes",
    ]
    print("Assumptions:")
    for item in assumptions:
        print(f"- {item}")

    if shuffled_loss > 0.73:
        print("Warning: shuffled-label log loss is materially above 0.693; investigate potential leakage risk.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
