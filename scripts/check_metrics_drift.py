#!/usr/bin/env python3
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score


def parse_args():
    p = argparse.ArgumentParser(description="Fail when holdout-derived metrics drift from metrics.json")
    p.add_argument("--metrics", type=Path, default=Path("artifacts/tennis/metrics.json"))
    p.add_argument("--holdout", type=Path, default=Path("artifacts/tennis/holdout_predictions.csv"))
    p.add_argument("--model-key", default="main_calibrated")
    p.add_argument("--tolerance", type=float, default=1e-6)
    return p.parse_args()


def metric_bundle(y_true: np.ndarray, probs: np.ndarray) -> dict[str, float]:
    clipped = np.clip(probs, 1e-6, 1 - 1e-6)
    return {
        "log_loss": float(log_loss(y_true, clipped)),
        "brier": float(brier_score_loss(y_true, clipped)),
        "accuracy": float(accuracy_score(y_true, clipped >= 0.5)),
        "auc": float(roc_auc_score(y_true, clipped)) if len(np.unique(y_true)) > 1 else float("nan"),
    }


def main() -> int:
    args = parse_args()
    if not args.metrics.exists() or not args.holdout.exists():
        print(f"Missing required artifacts: metrics={args.metrics.exists()} holdout={args.holdout.exists()}")
        return 2

    payload = json.loads(args.metrics.read_text(encoding="utf-8"))
    expected = payload["models"].get(args.model_key)
    if expected is None:
        print(f"Model key '{args.model_key}' not found in metrics payload")
        return 2

    holdout = pd.read_csv(args.holdout)
    required_cols = {"prob", "outcome"}
    missing_cols = required_cols.difference(holdout.columns)
    if missing_cols:
        print(f"holdout missing columns: {sorted(missing_cols)}")
        return 2

    observed = metric_bundle(holdout["outcome"].astype(int).to_numpy(), holdout["prob"].to_numpy())

    drift_rows = []
    failed = False
    for k in ["log_loss", "brier", "accuracy", "auc"]:
        exp = float(expected[k])
        obs = float(observed[k])
        delta = abs(exp - obs)
        ok = delta <= args.tolerance
        drift_rows.append({"metric": k, "expected": exp, "observed": obs, "delta": delta, "ok": ok})
        failed = failed or not ok

    print("Metric drift check")
    for row in drift_rows:
        status = "OK" if row["ok"] else "DRIFT"
        print(f"- {row['metric']}: expected={row['expected']:.10f} observed={row['observed']:.10f} delta={row['delta']:.10g} [{status}]")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
