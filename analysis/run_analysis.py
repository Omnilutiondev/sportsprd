from __future__ import annotations

import json
import os
from collections import defaultdict, deque
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
KAGGLE_INPUT = Path("/kaggle/input/sportsprd-tennis-core")
KAGGLE_WORKING = Path("/kaggle/working")
TENNIS_DIR = (
    KAGGLE_INPUT
    if KAGGLE_INPUT.exists()
    else Path(os.getenv("TENNIS_DIR", ROOT / "data" / "temp" / "github" / "tennis_sackmann"))
)
DATAVERSE_DIR = Path(os.getenv("DATAVERSE_DIR", ROOT / "data" / "temp" / "dataverse"))
REPORTS = (
    KAGGLE_WORKING
    if KAGGLE_WORKING.exists()
    else Path(os.getenv("REPORTS_DIR", ROOT / "reports"))
)
ARTIFACTS = (
    KAGGLE_WORKING
    if KAGGLE_WORKING.exists()
    else Path(os.getenv("ARTIFACTS_DIR", ROOT / "models" / "artifacts"))
)

FEATURES = [
    "rank_diff",
    "rank_points_diff",
    "age_diff",
    "height_diff",
    "elo_diff",
    "surface_elo_diff",
    "form10_diff",
    "surface_form10_diff",
    "matches_diff",
    "surface_matches_diff",
    "rest_diff",
    "elo_avg",
    "surface_elo_avg",
    "rank_avg_log",
    "form10_avg",
    "rank_missing_a",
    "rank_missing_b",
    "points_missing_a",
    "points_missing_b",
    "age_missing_a",
    "age_missing_b",
    "height_missing_a",
    "height_missing_b",
    "rest_missing_a",
    "rest_missing_b",
    "tour_atp",
    "surface_hard",
    "surface_clay",
    "surface_grass",
    "surface_carpet",
    "best_of_5",
    "round_ord",
    "a_left",
    "b_left",
    "lefty_matchup",
]

ROUND_ORD = {
    "RR": 0,
    "R128": 1,
    "R64": 2,
    "R32": 3,
    "R16": 4,
    "QF": 5,
    "SF": 6,
    "F": 7,
}


def parse_num(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


def build_tennis_frame() -> pd.DataFrame:
    rows: list[dict] = []
    elo: dict[str, float] = defaultdict(lambda: 1500.0)
    surface_elo: dict[tuple[str, str], float] = defaultdict(lambda: 1500.0)
    form: dict[str, deque] = defaultdict(lambda: deque(maxlen=10))
    surface_form: dict[tuple[str, str], deque] = defaultdict(lambda: deque(maxlen=10))
    matches: dict[str, int] = defaultdict(int)
    surface_matches: dict[tuple[str, str], int] = defaultdict(int)
    last_match: dict[str, pd.Timestamp] = {}

    files = sorted(TENNIS_DIR.glob("atp/atp_matches_*.csv")) + sorted(
        TENNIS_DIR.glob("wta/wta_matches_*.csv")
    )
    for path in files:
        tour = "ATP" if "/atp/" in str(path) else "WTA"
        df = pd.read_csv(path, low_memory=False)
        df["tour"] = tour
        df["date"] = pd.to_datetime(df["tourney_date"].astype(str), format="%Y%m%d", errors="coerce")
        df = df.dropna(subset=["date", "winner_id", "loser_id", "surface"])
        df = df.sort_values(["date", "match_num"])
        for _, m in df.iterrows():
            wid = str(m["winner_id"]).strip()
            lid = str(m["loser_id"]).strip()
            if wid == lid:
                continue
            a_id, b_id = (wid, lid) if wid < lid else (lid, wid)
            a_wins = 1 if wid == a_id else 0
            surface = str(m["surface"]).strip().lower()

            def side(prefix: str, other: str) -> object:
                return m[f"winner_{prefix}"] if a_wins else m[f"loser_{prefix}"]

            a_name = side("name", "loser_name")
            b_name = m["loser_name"] if a_wins else m["winner_name"]
            a_rank = pd.to_numeric(side("rank", "loser_rank"), errors="coerce")
            b_rank = pd.to_numeric(m["loser_rank"] if a_wins else m["winner_rank"], errors="coerce")
            a_points = pd.to_numeric(side("rank_points", "loser_rank_points"), errors="coerce")
            b_points = pd.to_numeric(m["loser_rank_points"] if a_wins else m["winner_rank_points"], errors="coerce")
            a_age = pd.to_numeric(side("age", "loser_age"), errors="coerce")
            b_age = pd.to_numeric(m["loser_age"] if a_wins else m["winner_age"], errors="coerce")
            a_ht = pd.to_numeric(side("ht", "loser_ht"), errors="coerce")
            b_ht = pd.to_numeric(m["loser_ht"] if a_wins else m["winner_ht"], errors="coerce")
            a_hand = str(side("hand", "loser_hand") or "U").strip().upper()
            b_hand = str(m["loser_hand"] if a_wins else m["winner_hand"] or "U").strip().upper()

            a_elo = elo[a_id]
            b_elo = elo[b_id]
            a_surface_elo = surface_elo[(a_id, surface)]
            b_surface_elo = surface_elo[(b_id, surface)]
            a_form = float(np.mean(form[a_id])) if form[a_id] else 0.5
            b_form = float(np.mean(form[b_id])) if form[b_id] else 0.5
            a_surface_form = (
                float(np.mean(surface_form[(a_id, surface)]))
                if surface_form[(a_id, surface)]
                else 0.5
            )
            b_surface_form = (
                float(np.mean(surface_form[(b_id, surface)]))
                if surface_form[(b_id, surface)]
                else 0.5
            )
            a_matches = matches[a_id]
            b_matches = matches[b_id]
            a_surface_matches = surface_matches[(a_id, surface)]
            b_surface_matches = surface_matches[(b_id, surface)]
            a_rest = (
                min((m["date"] - last_match[a_id]).days, 60)
                if a_id in last_match
                else 30
            )
            b_rest = (
                min((m["date"] - last_match[b_id]).days, 60)
                if b_id in last_match
                else 30
            )

            rows.append(
                {
                    "date": m["date"],
                    "tour": tour,
                    "surface": surface,
                    "player_a": a_name,
                    "player_b": b_name,
                    "a_wins": a_wins,
                    "rank_a": a_rank,
                    "rank_b": b_rank,
                    "rank_diff": b_rank - a_rank,
                    "rank_points_diff": a_points - b_points,
                    "age_diff": a_age - b_age,
                    "height_diff": a_ht - b_ht,
                    "elo_a": a_elo,
                    "elo_b": b_elo,
                    "elo_diff": a_elo - b_elo,
                    "surface_elo_diff": a_surface_elo - b_surface_elo,
                    "form10_diff": a_form - b_form,
                    "surface_form10_diff": a_surface_form - b_surface_form,
                    "matches_diff": a_matches - b_matches,
                    "surface_matches_diff": a_surface_matches - b_surface_matches,
                    "rest_diff": a_rest - b_rest,
                    "elo_avg": (a_elo + b_elo) / 2,
                    "surface_elo_avg": (a_surface_elo + b_surface_elo) / 2,
                    "rank_avg_log": (
                        np.log1p(a_rank) + np.log1p(b_rank)
                    ) / 2 if pd.notna(a_rank) and pd.notna(b_rank) else np.nan,
                    "form10_avg": (a_form + b_form) / 2,
                    "rank_missing_a": int(pd.isna(a_rank)),
                    "rank_missing_b": int(pd.isna(b_rank)),
                    "points_missing_a": int(pd.isna(a_points)),
                    "points_missing_b": int(pd.isna(b_points)),
                    "age_missing_a": int(pd.isna(a_age)),
                    "age_missing_b": int(pd.isna(b_age)),
                    "height_missing_a": int(pd.isna(a_ht)),
                    "height_missing_b": int(pd.isna(b_ht)),
                    "rest_missing_a": int(a_id not in last_match),
                    "rest_missing_b": int(b_id not in last_match),
                    "tour_atp": 1 if tour == "ATP" else 0,
                    "surface_hard": 1 if surface == "hard" else 0,
                    "surface_clay": 1 if surface == "clay" else 0,
                    "surface_grass": 1 if surface == "grass" else 0,
                    "surface_carpet": 1 if surface == "carpet" else 0,
                    "best_of_5": 1 if pd.to_numeric(m.get("best_of"), errors="coerce") == 5 else 0,
                    "round_ord": ROUND_ORD.get(str(m.get("round", "")).strip().upper(), -1),
                    "a_left": 1 if a_hand == "L" else 0,
                    "b_left": 1 if b_hand == "L" else 0,
                    "lefty_matchup": 1 if (a_hand == "L") != (b_hand == "L") else 0,
                }
            )

            expected_a = 1.0 / (1.0 + 10.0 ** ((b_elo - a_elo) / 400.0))
            expected_a_surface = 1.0 / (
                1.0 + 10.0 ** ((b_surface_elo - a_surface_elo) / 400.0)
            )
            score_a = float(a_wins)
            k = 32.0
            elo[a_id] = a_elo + k * (score_a - expected_a)
            elo[b_id] = b_elo + k * ((1.0 - score_a) - (1.0 - expected_a))
            surface_elo[(a_id, surface)] = a_surface_elo + k * (
                score_a - expected_a_surface
            )
            surface_elo[(b_id, surface)] = b_surface_elo + k * (
                (1.0 - score_a) - (1.0 - expected_a_surface)
            )
            form[a_id].append(score_a)
            form[b_id].append(1.0 - score_a)
            surface_form[(a_id, surface)].append(score_a)
            surface_form[(b_id, surface)].append(1.0 - score_a)
            matches[a_id] += 1
            matches[b_id] += 1
            surface_matches[(a_id, surface)] += 1
            surface_matches[(b_id, surface)] += 1
            last_match[a_id] = m["date"]
            last_match[b_id] = m["date"]

    return pd.DataFrame(rows).sort_values("date").reset_index(drop=True)


def ece(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    edges = np.linspace(0.0, 1.0, bins + 1)
    idx = np.clip(np.digitize(p, edges) - 1, 0, bins - 1)
    total = 0.0
    for b in range(bins):
        mask = idx == b
        if not mask.any():
            continue
        total += mask.mean() * abs(float(y[mask].mean()) - float(p[mask].mean()))
    return float(total)


def metrics(y: np.ndarray, p: np.ndarray) -> dict:
    p = np.clip(np.asarray(p, dtype=float), 1e-6, 1 - 1e-6)
    out = {
        "n": int(len(y)),
        "accuracy": float(accuracy_score(y, p >= 0.5)),
        "brier": float(brier_score_loss(y, p)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "ece": ece(np.asarray(y), p),
    }
    out["auc"] = float(roc_auc_score(y, p)) if len(set(y)) > 1 else None
    return out


def calibration_table(y: np.ndarray, p: np.ndarray) -> pd.DataFrame:
    edges = np.linspace(0.0, 1.0, 11)
    idx = np.clip(np.digitize(p, edges) - 1, 0, 9)
    rows = []
    for b in range(10):
        mask = idx == b
        rows.append(
            {
                "bin": b,
                "lower": edges[b],
                "upper": edges[b + 1],
                "n": int(mask.sum()),
                "mean_pred": float(p[mask].mean()) if mask.any() else None,
                "observed": float(y[mask].mean()) if mask.any() else None,
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    REPORTS.mkdir(parents=True, exist_ok=True)
    ARTIFACTS.mkdir(parents=True, exist_ok=True)

    df = build_tennis_frame()
    df["year"] = df["date"].dt.year

    train = df[df["date"] < "2024-01-01"].copy()
    val = df[(df["date"] >= "2024-01-01") & (df["date"] < "2025-01-01")].copy()
    test = df[df["date"] >= "2025-01-01"].copy()

    model = HistGradientBoostingClassifier(
        max_iter=180,
        learning_rate=0.05,
        max_leaf_nodes=31,
        l2_regularization=0.1,
        random_state=42,
    )
    model.fit(train[FEATURES], train["a_wins"])
    val_p = model.predict_proba(val[FEATURES])[:, 1]
    test_p = model.predict_proba(test[FEATURES])[:, 1]

    final_model = HistGradientBoostingClassifier(
        max_iter=180,
        learning_rate=0.05,
        max_leaf_nodes=31,
        l2_regularization=0.1,
        random_state=42,
    )
    final_model.fit(pd.concat([train, val])[FEATURES], pd.concat([train, val])["a_wins"])
    final_test_p = final_model.predict_proba(test[FEATURES])[:, 1]

    ranked_train = train[train["rank_a"].notna() & train["rank_b"].notna()]
    favourite_rate = float(
        ranked_train.loc[ranked_train["rank_a"] < ranked_train["rank_b"], "a_wins"].mean()
    )
    rank_p = np.where(
        test["rank_a"].notna() & test["rank_b"].notna(),
        np.where(
            test["rank_a"] < test["rank_b"],
            favourite_rate,
            1.0 - favourite_rate,
        ),
        0.5,
    )

    result = {
        "data": {
            "rows": int(len(df)),
            "date_min": str(df["date"].min().date()),
            "date_max": str(df["date"].max().date()),
            "train_rows": int(len(train)),
            "validation_rows": int(len(val)),
            "test_rows": int(len(test)),
            "tours": df["tour"].value_counts().to_dict(),
            "surfaces": df["surface"].value_counts().to_dict(),
            "years": df["year"].value_counts().sort_index().to_dict(),
        },
        "features": FEATURES,
        "baseline": {
            "coin_flip": metrics(test["a_wins"].to_numpy(), np.full(len(test), 0.5)),
            "rank_favourite": metrics(test["a_wins"].to_numpy(), rank_p),
            "rank_favourite_rate": favourite_rate,
        },
        "model": {
            "validation": metrics(val["a_wins"].to_numpy(), val_p),
            "test_train_only": metrics(test["a_wins"].to_numpy(), test_p),
            "test_final": metrics(test["a_wins"].to_numpy(), final_test_p),
        },
    }

    calibration_table(test["a_wins"].to_numpy(), final_test_p).to_csv(
        REPORTS / "tennis_calibration.csv", index=False
    )
    sample = test.copy()
    sample["prob_a_wins"] = final_test_p
    sample[
        [
            "date",
            "tour",
            "surface",
            "player_a",
            "player_b",
            "prob_a_wins",
            "a_wins",
            "rank_a",
            "rank_b",
            "elo_a",
            "elo_b",
        ]
    ].tail(200).to_csv(REPORTS / "tennis_test_predictions_sample.csv", index=False)

    joblib.dump({"model": final_model, "features": FEATURES}, ARTIFACTS / "tennis_baseline.joblib")
    (REPORTS / "tennis_baseline_metrics.json").write_text(json.dumps(result, indent=2))

    # Data analysis report
    top_winners = (
        pd.concat(
            [
                pd.read_csv(p, usecols=["winner_name"], low_memory=False)
                for p in sorted(TENNIS_DIR.glob("atp/atp_matches_*.csv"))
                + sorted(TENNIS_DIR.glob("wta/wta_matches_*.csv"))
            ],
            ignore_index=True,
        )["winner_name"]
        .value_counts()
        .head(15)
    )
    missing = {
        "rank": float(df["rank_a"].isna().mean()),
        "rank_points": float(df["rank_diff"].isna().mean()),
        "age": float(df["age_diff"].isna().mean()),
        "height": float(df["height_diff"].isna().mean()),
    }
    dv = []
    for p in sorted(DATAVERSE_DIR.glob("**/*.csv")):
        d = pd.read_csv(p)
        dv.append(
            {
                "file": str(p.relative_to(ROOT)),
                "rows": int(len(d)),
                "sports": d["sport"].value_counts().to_dict() if "sport" in d else {},
            }
        )

    lines = [
        "# Sportsprd Data Analysis",
        "",
        f"Generated: {pd.Timestamp.utcnow().isoformat()}",
        "",
        "## Temporary tennis base",
        "",
        f"- Matches: **{len(df):,}**",
        f"- Date range: **{df['date'].min().date()} to {df['date'].max().date()}**",
        f"- Train: **{len(train):,}**; validation: **{len(val):,}**; test: **{len(test):,}**",
        f"- Tours: {result['data']['tours']}",
        f"- Surfaces: {result['data']['surfaces']}",
        "",
        "### Missingness",
        "",
        "| Field | Missing |",
        "|---|---:|",
        *[f"| {k} | {v:.1%} |" for k, v in missing.items()],
        "",
        "### Top winners",
        "",
        "| Player | Wins |",
        "|---|---:|",
        *[f"| {name} | {int(count):,} |" for name, count in top_winners.items()],
        "",
        "## Baseline metrics",
        "",
        "| Model | Split | Accuracy | Brier | Log loss | ECE | AUC |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for label, split, m in [
        ("Coin flip", "test", result["baseline"]["coin_flip"]),
        ("Rank favourite", "test", result["baseline"]["rank_favourite"]),
        ("HGB", "validation", result["model"]["validation"]),
        ("HGB train-only", "test", result["model"]["test_train_only"]),
        ("HGB final", "test", result["model"]["test_final"]),
    ]:
        lines.append(
            f"| {label} | {split} | {m['accuracy']:.4f} | {m['brier']:.4f} | "
            f"{m['log_loss']:.4f} | {m['ece']:.4f} | {m['auc'] or 0:.4f} |"
        )
    lines += [
        "",
        "## Dataverse priors",
        "",
        "| File | Rows | Sports |",
        "|---|---:|---|",
        *[f"| {x['file']} | {x['rows']:,} | {', '.join(x['sports'].keys())} |" for x in dv],
        "",
        "## Limitations",
        "",
        "- Tennis data has no betting odds.",
        "- Dataverse files are aggregate priors, not event-level odds.",
        "- No volleyball or esports data is present in this temporary base.",
        "- Current-game predictions require live fixtures and authorized odds APIs.",
        "- This is a baseline, not a production model.",
    ]
    (REPORTS / "data_analysis.md").write_text("\n".join(lines) + "\n")
    (REPORTS / "data_analysis.json").write_text(
        json.dumps({"tennis": result["data"], "missing": missing, "dataverse": dv}, indent=2)
    )

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
