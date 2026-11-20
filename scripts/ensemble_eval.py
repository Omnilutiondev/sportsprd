"""Blend the CPU and GPU model families per sport.

Both kernels write validation and test predictions. The blend weight is tuned
on validation; the test seasons stay untouched. Linear and logit averaging are
both tried, and the better validation blend is reported.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "ensemble_cpu_gpu.json"
MD = ROOT / "reports" / "ensemble_cpu_gpu.md"
SPORTS = [
    "soccer", "baseball", "americanfootball", "basketball", "rugby", "handball",
    "hockey", "tennis", "volleyball", "esports_dota2", "esports_cs2", "esports_lol",
]


def _clip(p):
    return np.clip(np.asarray(p, dtype=float), 1e-6, 1 - 1e-6)


def _logit(p):
    p = _clip(p)
    return np.log(p / (1 - p))


def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.asarray(z, dtype=float)))


def _score(y, p):
    return {
        "n": int(len(y)),
        "log_loss": round(float(log_loss(y, _clip(p))), 4),
        "brier": round(float(brier_score_loss(y, _clip(p))), 4),
        "accuracy": round(float(accuracy_score(y, (p >= 0.5).astype(int))), 4),
        "auc": round(float(roc_auc_score(y, p)), 4),
    }


def _bootstrap(y, candidate, baseline, seed=42):
    rng = np.random.default_rng(seed)
    deltas = []
    for _ in range(1000):
        idx = rng.integers(0, len(y), len(y))
        if y[idx].min() == y[idx].max():
            continue
        deltas.append(log_loss(y[idx], _clip(candidate[idx])) - log_loss(y[idx], _clip(baseline[idx])))
    return [round(float(np.percentile(deltas, 2.5)), 4), round(float(np.percentile(deltas, 97.5)), 4)]


def _load(directory: Path, sport: str) -> pd.DataFrame:
    path = directory / "preds" / f"{sport}.csv"
    return pd.read_csv(path) if path.exists() else pd.DataFrame()


def run(cpu_dir: Path, gpu_dir: Path) -> dict:
    results = {}
    for sport in SPORTS:
        cpu = _load(cpu_dir, sport)
        gpu = _load(gpu_dir, sport)
        if cpu.empty or gpu.empty:
            continue
        merged = cpu.merge(gpu, on=["event_id", "split", "target"], suffixes=("_cpu", "_gpu"))
        val = merged[merged["split"] == "val"]
        test = merged[merged["split"] == "test"]
        if len(val) < 100 or len(test) < 100:
            continue
        y_val = val["target"].to_numpy()
        y_test = test["target"].to_numpy()
        cpu_val, gpu_val = val["p_cpu"].to_numpy(), val["p_gpu"].to_numpy()
        cpu_test, gpu_test = test["p_cpu"].to_numpy(), test["p_gpu"].to_numpy()

        weights = np.linspace(0.0, 1.0, 21)
        linear = [(1 - w) * cpu_val + w * gpu_val for w in weights]
        logit = [_sigmoid((1 - w) * _logit(cpu_val) + w * _logit(gpu_val)) for w in weights]
        linear_loss = [float(log_loss(y_val, _clip(p))) for p in linear]
        logit_loss = [float(log_loss(y_val, _clip(p))) for p in logit]
        lin_w = float(weights[int(np.argmin(linear_loss))])
        log_w = float(weights[int(np.argmin(logit_loss))])
        if min(linear_loss) <= min(logit_loss):
            method, weight = "linear", lin_w
            test_blend = (1 - weight) * cpu_test + weight * gpu_test
        else:
            method, weight = "logit", log_w
            test_blend = _sigmoid((1 - weight) * _logit(cpu_test) + weight * _logit(gpu_test))

        results[sport] = {
            "rows": {"val": len(val), "test": len(test)},
            "cpu": _score(y_test, cpu_test),
            "gpu": _score(y_test, gpu_test),
            "blend": {"method": method, "weight": round(weight, 2), **_score(y_test, test_blend)},
            "blend_minus_cpu_ci95": _bootstrap(y_test, test_blend, cpu_test),
            "blend_minus_gpu_ci95": _bootstrap(y_test, test_blend, gpu_test),
        }
    return results


def main() -> int:
    cpu_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/k-cpu5")
    gpu_dir = Path(sys.argv[2] if len(sys.argv) > 2 else "/tmp/k-gpu5")
    results = run(cpu_dir, gpu_dir)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(results, indent=2))
    lines = [
        "# CPU + GPU ensemble",
        "",
        "Blend weight tuned on validation; test seasons untouched. Delta CI is the",
        "blended model minus the CPU model on the same test events.",
        "",
        "| Sport | Method | Weight | CPU LL | GPU LL | Blend LL | Δ vs CPU CI95 | Blend acc |",
        "|---|---|---:|---:|---:|---:|---|---:|",
    ]
    for sport, r in results.items():
        ci = r["blend_minus_cpu_ci95"]
        lines.append(
            f"| {sport} | {r['blend']['method']} | {r['blend']['weight']} | "
            f"{r['cpu']['log_loss']} | {r['gpu']['log_loss']} | {r['blend']['log_loss']} | "
            f"[{ci[0]}, {ci[1]}] | {r['blend']['accuracy']} |"
        )
    MD.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
