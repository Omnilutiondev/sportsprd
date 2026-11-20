"""Build as-of team injury features from Wayback snapshots of ESPN injury pages.

Pilot scope: NBA. The same parser handles NFL and MLB injury pages. Every
snapshot carries its capture time; features are only joined to games that start
at least one hour after that capture.
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path("/var/lib/sports-prediction/wayback")
ARCHIVE = "https://web.archive.org"
REPORTS = ROOT / "reports"
DATA = Path("/tmp/kaggle-multisport-v2/basketball.csv")

SOURCES = {
    "nba": "espn.com/nba/injuries",
    "nfl": "espn.com/nfl/injuries",
    "mlb": "espn.com/mlb/injuries",
}
TEAMS = {
    "nba": {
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
}
STATUS = {
    "out": "out",
    "injured reserve": "ir",
    "day-to-day": "dtd",
    "doubtful": "dtd",
    "questionable": "dtd",
}
UA = {"User-Agent": "sportsprd-research/1.0"}


def _cdx(sport: str, start: str, end: str) -> list[dict]:
    cache = CACHE / sport / "cdx.json"
    if cache.exists():
        return json.loads(cache.read_text())
    url = (
        f"{ARCHIVE}/cdx/search/cdx"
        f"?url={SOURCES[sport]}&from={start}&to={end}"
        "&output=json&filter=statuscode:200&collapse=timestamp:8&limit=5000"
    )
    resp = requests.get(url, headers=UA, timeout=120)
    resp.raise_for_status()
    rows = resp.json()
    items = [
        {"timestamp": row[1], "url": row[2], "digest": row[5]}
        for row in rows[1:]
    ]
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(items))
    return items


def _snapshot(sport: str, item: dict) -> Path | None:
    path = CACHE / sport / f"{item['timestamp']}.html"
    if path.exists() and path.stat().st_size > 0:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    url = f"{ARCHIVE}/web/{item['timestamp']}id_/{item['url']}"
    time.sleep(0.5)
    for attempt in range(4):
        try:
            resp = requests.get(url, headers=UA, timeout=90)
            if resp.status_code == 200 and resp.content:
                path.write_bytes(resp.content)
                return path
            if resp.status_code in (429, 503):
                time.sleep(10 * (attempt + 1))
        except requests.RequestException:
            time.sleep(5 * (attempt + 1))
    return None


def _parse(path: Path) -> list[dict]:
    soup = BeautifulSoup(path.read_text(encoding="utf-8", errors="ignore"), "lxml")
    rows = []
    for box in soup.select(".ResponsiveTable.Table__league-injuries"):
        title = box.select_one(".Table__Title")
        team = title.get_text(" ", strip=True) if title else ""
        for tr in box.select("tbody tr"):
            cells = [c.get_text(" ", strip=True) for c in tr.find_all("td")]
            if len(cells) < 4:
                continue
            player, position, est_return, status = cells[:4]
            rows.append(
                {
                    "team": team,
                    "player": player,
                    "position": position,
                    "est_return": est_return,
                    "status": STATUS.get(status.lower(), status.lower()),
                }
            )
    return rows


def build(sport: str, start: str, end: str, every: int = 1) -> dict:
    items = _cdx(sport, start, end)[::every]
    print(f"{sport}: {len(items)} snapshots")
    paths = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for item, path in zip(items, pool.map(lambda i: _snapshot(sport, i), items)):
            if path:
                paths.append((item, path))
    rows = []
    for item, path in paths:
        captured = datetime.strptime(item["timestamp"], "%Y%m%d%H%M%S").replace(
            tzinfo=timezone.utc
        ).isoformat()
        for row in _parse(path):
            row["captured_at"] = captured
            row["sport"] = sport
            rows.append(row)
    REPORTS.mkdir(parents=True, exist_ok=True)
    csv_path = REPORTS / f"wayback_{sport}_injuries.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["sport", "captured_at", "team", "player", "position", "status", "est_return"],
        )
        writer.writeheader()
        writer.writerows(rows)
    coverage = {
        "sport": sport,
        "source": SOURCES[sport],
        "snapshots_listed": len(items),
        "snapshots_parsed": len(paths),
        "player_rows": len(rows),
        "teams": sorted({row["team"] for row in rows}),
        "captured_min": rows[0]["captured_at"] if rows else None,
        "captured_max": rows[-1]["captured_at"] if rows else None,
        "status_counts": pd.Series([row["status"] for row in rows]).value_counts().to_dict(),
    }
    (REPORTS / f"wayback_{sport}_coverage.json").write_text(json.dumps(coverage, indent=2))
    return coverage


def _burden(rows: pd.DataFrame) -> pd.DataFrame:
    counts = (
        rows.assign(
            out=rows["status"].eq("out").astype(int),
            ir=rows["status"].eq("ir").astype(int),
            dtd=rows["status"].eq("dtd").astype(int),
        )
        .groupby(["team", "captured_at"])[["out", "ir", "dtd"]]
        .sum()
        .reset_index()
    )
    counts["burden"] = counts["out"] + counts["ir"] + 0.5 * counts["dtd"]
    return counts


def experiment(sport: str = "nba") -> dict:
    injuries = pd.read_csv(REPORTS / f"wayback_{sport}_injuries.csv")
    injuries["abbr"] = injuries["team"].map(TEAMS[sport])
    injuries = injuries.dropna(subset=["abbr"])
    burden = _burden(injuries)
    burden["captured_at"] = pd.to_datetime(burden["captured_at"], utc=True)

    games = pd.read_csv(DATA)
    games["start"] = pd.to_datetime(games["date"], utc=True)
    games["home_abbr"] = games["home_team"].str.upper()
    games["away_abbr"] = games["away_team"].str.upper()

    def as_of(abbr: str, start: pd.Timestamp) -> dict | None:
        cutoff = start - pd.Timedelta(hours=1)
        rows = burden[(burden["abbr"] == abbr) & (burden["captured_at"] <= cutoff)]
        if rows.empty:
            return None
        latest = rows.sort_values("captured_at").iloc[-1]
        if cutoff - latest["captured_at"] > pd.Timedelta(days=7):
            return None
        return {"burden": latest["burden"], "out": latest["out"], "ir": latest["ir"], "dtd": latest["dtd"]}

    features = []
    for _, game in games.iterrows():
        home = as_of(game["home_abbr"], game["start"])
        away = as_of(game["away_abbr"], game["start"])
        if not home or not away:
            features.append((np.nan, np.nan, np.nan, np.nan))
            continue
        features.append(
            (
                home["burden"] - away["burden"],
                home["out"] - away["out"],
                home["ir"] - away["ir"],
                home["dtd"] - away["dtd"],
            )
        )
    games[["injury_burden_diff", "injury_out_diff", "injury_ir_diff", "injury_dtd_diff"]] = pd.DataFrame(
        features, index=games.index
    )

    base = [
        "elo_diff", "elo_home", "elo_away", "form5_diff", "form10_diff",
        "win_rate_diff", "rest_diff", "matches_diff", "month",
    ]
    injury = ["injury_burden_diff", "injury_out_diff", "injury_ir_diff", "injury_dtd_diff"]
    train = games[games["start"] < "2024-07-01"].dropna(subset=injury)
    test = games[(games["start"] >= "2024-10-01") & (games["start"] < "2025-07-01")].dropna(subset=injury)
    if len(train) < 300 or len(test) < 100:
        return {
            "sport": sport,
            "status": "insufficient_coverage",
            "train_rows": int(len(train)),
            "test_rows": int(len(test)),
        }

    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

    y_train = train["target_home_win"].to_numpy()
    y_test = test["target_home_win"].to_numpy()

    def fit(cols):
        model = HistGradientBoostingClassifier(
            max_iter=300, learning_rate=0.05, max_leaf_nodes=31,
            l2_regularization=1.0, min_samples_leaf=40, random_state=42,
        )
        model.fit(train[cols], y_train)
        return model.predict_proba(test[cols])[:, 1]

    base_probs = fit(base)
    injury_probs = fit(base + injury)
    rng = np.random.default_rng(42)
    deltas = []
    for _ in range(1000):
        idx = rng.integers(0, len(y_test), len(y_test))
        if y_test[idx].min() == y_test[idx].max():
            continue
        deltas.append(log_loss(y_test[idx], injury_probs[idx]) - log_loss(y_test[idx], base_probs[idx]))

    def slope(probs):
        logits = np.log(np.clip(probs, 1e-6, 1 - 1e-6) / (1 - np.clip(probs, 1e-6, 1 - 1e-6)))
        m = LogisticRegression(C=1e6, solver="lbfgs")
        m.fit(logits.reshape(-1, 1), y_test)
        return float(m.coef_[0][0])

    return {
        "sport": sport,
        "status": "ok",
        "train_rows": int(len(train)),
        "test_rows": int(len(test)),
        "base_log_loss": round(float(log_loss(y_test, base_probs)), 4),
        "injury_log_loss": round(float(log_loss(y_test, injury_probs)), 4),
        "delta_ci95": [round(float(np.percentile(deltas, 2.5)), 4), round(float(np.percentile(deltas, 97.5)), 4)],
        "base_auc": round(float(roc_auc_score(y_test, base_probs)), 4),
        "injury_auc": round(float(roc_auc_score(y_test, injury_probs)), 4),
        "base_brier": round(float(brier_score_loss(y_test, base_probs)), 4),
        "injury_brier": round(float(brier_score_loss(y_test, injury_probs)), 4),
        "base_slope": round(slope(base_probs), 3),
        "injury_slope": round(slope(injury_probs), 3),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sport", default="nba", choices=sorted(SOURCES))
    parser.add_argument("--from", dest="start", default="2023-10-01")
    parser.add_argument("--to", dest="end", default="2025-06-30")
    parser.add_argument("--every", type=int, default=1, help="use every Nth daily snapshot")
    parser.add_argument("--experiment", action="store_true")
    args = parser.parse_args()
    start = args.start.replace("-", "")
    end = args.end.replace("-", "")
    if not args.experiment:
        print(json.dumps(build(args.sport, start, end, max(1, args.every)), indent=2))
    else:
        print(json.dumps(experiment(args.sport), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
