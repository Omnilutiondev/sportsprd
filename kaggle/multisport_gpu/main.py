"""GPU MLP experiment for the private sportsprd multisport v2 dataset."""

import json
import os

import numpy as np
import pandas as pd
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from torch import nn

OUT = "/kaggle/working"
FEATURES = [
    "elo_diff",
    "elo_home",
    "elo_away",
    "form5_diff",
    "form10_diff",
    "win_rate_diff",
    "rest_diff",
    "matches_diff",
    "month",
]
BOOTSTRAP = 1000
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"


def _data_dir():
    for root, _dirs, files in os.walk("/kaggle/input"):
        if "soccer.csv" in files:
            return root
    return "/kaggle/input/sportsprd-multisport-v2"


DATA = _data_dir()


class MLP(nn.Module):
    def __init__(self, width: int):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(width, 64),
            nn.ReLU(),
            nn.Dropout(0.1),
            nn.Linear(64, 32),
            nn.ReLU(),
            nn.Dropout(0.1),
            nn.Linear(32, 1),
        )

    def forward(self, x):
        return self.net(x).squeeze(-1)


def _prepare(train, val, test):
    medians = train[FEATURES].median()
    means = train[FEATURES].fillna(medians).mean()
    stds = train[FEATURES].fillna(medians).std().replace(0, 1)

    def frame(part):
        filled = part[FEATURES].fillna(medians)
        return torch.tensor(((filled - means) / stds).to_numpy(), dtype=torch.float32)

    return frame(train), frame(val), frame(test)


def _calibration(y, probs):
    logits = np.log(np.clip(probs, 1e-6, 1 - 1e-6) / (1 - np.clip(probs, 1e-6, 1 - 1e-6)))
    model = LogisticRegression(C=1e6, solver="lbfgs")
    model.fit(logits.reshape(-1, 1), y)
    return float(model.coef_[0][0]), float(model.intercept_[0])


def _bootstrap_delta(y, model_probs, base_probs, seed):
    rng = np.random.default_rng(seed)
    deltas = []
    n = len(y)
    for _ in range(BOOTSTRAP):
        idx = rng.integers(0, n, n)
        if y[idx].min() == y[idx].max():
            continue
        deltas.append(log_loss(y[idx], model_probs[idx]) - log_loss(y[idx], base_probs[idx]))
    return float(np.percentile(deltas, 2.5)), float(np.percentile(deltas, 97.5))


def _train(train_x, train_y, val_x, val_y):
    torch.manual_seed(42)
    model = MLP(train_x.shape[1]).to(DEVICE)
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3, weight_decay=1e-4)
    loss_fn = nn.BCEWithLogitsLoss()
    x = train_x.to(DEVICE)
    y = torch.tensor(train_y, dtype=torch.float32, device=DEVICE)
    vx = val_x.to(DEVICE)
    vy = torch.tensor(val_y, dtype=torch.float32, device=DEVICE)
    best = float("inf")
    best_state = None
    patience = 0
    for _epoch in range(40):
        model.train()
        order = torch.randperm(len(x), device=DEVICE)
        for start in range(0, len(x), 1024):
            idx = order[start:start + 1024]
            optimizer.zero_grad()
            loss = loss_fn(model(x[idx]), y[idx])
            loss.backward()
            optimizer.step()
        model.eval()
        with torch.no_grad():
            val_loss = float(loss_fn(model(vx), vy))
        if val_loss < best - 1e-5:
            best = val_loss
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
            patience = 0
        else:
            patience += 1
            if patience >= 5:
                break
    if best_state is not None:
        model.load_state_dict(best_state)
    model.eval()
    return model


def _predict(model, x):
    with torch.no_grad():
        return torch.sigmoid(model(x.to(DEVICE))).cpu().numpy()


def evaluate(sport):
    frame = pd.read_csv(f"{DATA}/{sport}.csv")
    train = frame[frame["split"] == "train"]
    val = frame[frame["split"] == "val"]
    test = frame[frame["split"] == "test"]
    y_train = train["target_home_win"].to_numpy()
    y_val = val["target_home_win"].to_numpy()
    y_test = test["target_home_win"].to_numpy()
    train_x, val_x, test_x = _prepare(train, val, test)

    elo = LogisticRegression(C=1.0, solver="lbfgs")
    elo.fit(train[["elo_diff"]], y_train)
    elo_test = elo.predict_proba(test[["elo_diff"]])[:, 1]

    model = _train(train_x, y_train, val_x, y_val)
    val_probs = _predict(model, val_x)
    test_probs = _predict(model, test_x)
    slope, intercept = _calibration(y_test, test_probs)
    lo, hi = _bootstrap_delta(y_test, test_probs, elo_test, 42)

    return {
        "sport": sport,
        "device": DEVICE,
        "rows": {"train": len(train), "val": len(val), "test": len(test)},
        "log_loss": {
            "elo": round(float(log_loss(y_test, elo_test)), 4),
            "mlp": round(float(log_loss(y_test, test_probs)), 4),
        },
        "brier": {
            "elo": round(float(brier_score_loss(y_test, elo_test)), 4),
            "mlp": round(float(brier_score_loss(y_test, test_probs)), 4),
        },
        "auc": {
            "elo": round(float(roc_auc_score(y_test, elo_test)), 4),
            "mlp": round(float(roc_auc_score(y_test, test_probs)), 4),
        },
        "val_log_loss": {
            "elo": round(float(log_loss(y_val, elo.predict_proba(val[["elo_diff"]])[:, 1])), 4),
            "mlp": round(float(log_loss(y_val, val_probs)), 4),
        },
        "calibration_slope": round(slope, 3),
        "calibration_intercept": round(intercept, 3),
        "mlp_minus_elo_log_loss_ci95": [round(lo, 4), round(hi, 4)],
    }


def main():
    print("torch", torch.__version__, "device", DEVICE)
    results = []
    for sport in ("soccer", "baseball", "americanfootball", "basketball", "rugby", "handball"):
        result = evaluate(sport)
        results.append(result)
        print(json.dumps(result, indent=2))

    with open(f"{OUT}/multisport_gpu_results.json", "w") as handle:
        json.dump(results, handle, indent=2)

    lines = [
        "# sportsprd multisport v2 — GPU MLP",
        "",
        f"Device: {DEVICE}. Walk-forward split; test seasons only.",
        "",
        "| Sport | Elo LL | MLP LL | MLP−Elo CI95 | MLP AUC | Elo AUC | MLP slope |",
        "|---|---:|---:|---|---:|---:|---:|",
    ]
    for r in results:
        ci = r["mlp_minus_elo_log_loss_ci95"]
        lines.append(
            f"| {r['sport']} | {r['log_loss']['elo']} | {r['log_loss']['mlp']} | "
            f"[{ci[0]}, {ci[1]}] | {r['auc']['mlp']} | {r['auc']['elo']} | "
            f"{r['calibration_slope']} |"
        )
    with open(f"{OUT}/multisport_gpu_results.md", "w") as handle:
        handle.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
