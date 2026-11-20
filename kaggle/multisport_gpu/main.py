"""GPU MLP experiment for the private sportsprd multisport v3 dataset."""

import json
import os

import numpy as np
import pandas as pd
import torch
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score
from torch import nn

OUT = "/kaggle/working"
BOOTSTRAP = 1000
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
META = {
    "event_id", "sport", "league", "country", "date", "season",
    "home_team_id", "away_team_id", "home_team", "away_team",
    "home_score", "away_score", "target_home_win", "target_result", "split",
}


def _data_dir():
    for root, _dirs, files in os.walk("/kaggle/input"):
        if "soccer.csv" in files:
            return root
    return "/kaggle/input/sportsprd-multisport-v3"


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


def _features(frame):
    selected = []
    for column in frame.columns:
        if column in META or not pd.api.types.is_numeric_dtype(frame[column]):
            continue
        if frame[column].notna().mean() < 0.2 or frame[column].nunique(dropna=True) < 2:
            continue
        selected.append(column)
    return selected


def _prepare(train, val, test, features):
    medians = train[features].median()
    means = train[features].fillna(medians).mean()
    stds = train[features].fillna(medians).std().replace(0, 1)

    def frame(part):
        filled = part[features].fillna(medians)
        return torch.tensor(((filled - means) / stds).to_numpy(), dtype=torch.float32)

    return frame(train), frame(val), frame(test)


def _fit_calibrator(y, probs, method):
    raw = np.clip(probs, 1e-6, 1 - 1e-6)
    if method == "isotonic":
        return IsotonicRegression(out_of_bounds="clip").fit(raw, y)
    logits = np.log(raw / (1 - raw))
    return LogisticRegression(C=1e6, solver="lbfgs").fit(logits.reshape(-1, 1), y)


def _apply_calibrator(estimator, probs, method):
    raw = np.clip(probs, 1e-6, 1 - 1e-6)
    if method == "isotonic":
        return np.clip(estimator.predict(raw), 1e-4, 1 - 1e-4)
    logits = np.log(raw / (1 - raw))
    return estimator.predict_proba(logits.reshape(-1, 1))[:, 1]


def _threshold(y, p):
    best_t, best_acc = 0.5, -1.0
    for value in np.linspace(0.3, 0.7, 81):
        acc = float(np.mean((p >= value).astype(int) == y))
        if acc > best_acc:
            best_t, best_acc = float(value), acc
    return best_t, best_acc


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
    features = _features(frame)
    y_train = train["target_home_win"].to_numpy()
    y_val = val["target_home_win"].to_numpy()
    y_test = test["target_home_win"].to_numpy()
    train_x, val_x, test_x = _prepare(train, val, test, features)

    elo = LogisticRegression(C=1.0, solver="lbfgs")
    elo.fit(train[["elo_diff"]], y_train)
    elo_test = elo.predict_proba(test[["elo_diff"]])[:, 1]

    model = _train(train_x, y_train, val_x, y_val)
    val_probs = _predict(model, val_x)
    test_raw = _predict(model, test_x)

    cut = max(30, int(len(val) * 0.6))
    if len(val) - cut >= 20:
        fit_idx, check_idx = np.arange(cut), np.arange(cut, len(val))
    else:
        fit_idx = check_idx = np.arange(len(val))
    best_method, best_loss = "isotonic", float("inf")
    for method in ("isotonic", "platt"):
        estimator = _fit_calibrator(y_val[fit_idx], val_probs[fit_idx], method)
        loss = float(log_loss(y_val[check_idx], _apply_calibrator(estimator, val_probs[check_idx], method)))
        if loss < best_loss:
            best_method, best_loss = method, loss
    calibrator = _fit_calibrator(y_val, val_probs, best_method)
    test_probs = _apply_calibrator(calibrator, test_raw, best_method)
    val_probs_cal = _apply_calibrator(calibrator, val_probs, best_method)
    os.makedirs(f"{OUT}/preds", exist_ok=True)
    pd.DataFrame({
        "event_id": pd.concat([val["event_id"], test["event_id"]]).to_numpy(),
        "split": ["val"] * len(val) + ["test"] * len(test),
        "target": np.concatenate([y_val, y_test]),
        "p": np.concatenate([val_probs_cal, test_probs]),
    }).to_csv(f"{OUT}/preds/{sport}.csv", index=False)
    slope, intercept = _calibration(y_test, test_probs)
    lo, hi = _bootstrap_delta(y_test, test_probs, elo_test, 42)
    threshold, val_acc = _threshold(y_val, _apply_calibrator(calibrator, val_probs, best_method))
    test_acc = float(np.mean((test_probs >= threshold).astype(int) == y_test))

    return {
        "sport": sport,
        "device": DEVICE,
        "rows": {"train": len(train), "val": len(val), "test": len(test)},
        "features": features,
        "calibration": {"method": best_method, "validation_log_loss": round(best_loss, 4)},
        "log_loss": {
            "elo": round(float(log_loss(y_test, elo_test)), 4),
            "mlp_raw": round(float(log_loss(y_test, test_raw)), 4),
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
        "accuracy": {
            "at_half": round(float(accuracy_score(y_test, (test_probs >= 0.5).astype(int))), 4),
            "threshold": round(threshold, 3),
            "tuned": round(test_acc, 4),
            "validation_tuned": round(val_acc, 4),
        },
        "calibration_slope": round(slope, 3),
        "calibration_intercept": round(intercept, 3),
        "mlp_minus_elo_log_loss_ci95": [round(lo, 4), round(hi, 4)],
    }


def main():
    print("torch", torch.__version__, "device", DEVICE)
    results = []
    sports = (
        "soccer", "baseball", "americanfootball", "basketball", "rugby", "handball",
        "hockey", "tennis", "volleyball",
        "esports_dota2", "esports_cs2", "esports_lol",
    )
    for sport in sports:
        if not os.path.exists(f"{DATA}/{sport}.csv"):
            print(f"skip {sport}: no file")
            continue
        result = evaluate(sport)
        results.append(result)
        print(json.dumps(result, indent=2))

    with open(f"{OUT}/multisport_gpu_results.json", "w") as handle:
        json.dump(results, handle, indent=2)

    lines = [
        "# sportsprd multisport v4 — GPU MLP",
        "",
        f"Device: {DEVICE}. Walk-forward split; test seasons only.",
        "",
        "| Sport | Cal | Elo LL | MLP raw | MLP cal | MLP−Elo CI95 | MLP AUC | Acc@0.5 | Acc@T | T | Slope |",
        "|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        ci = r["mlp_minus_elo_log_loss_ci95"]
        lines.append(
            f"| {r['sport']} | {r['calibration']['method']} | {r['log_loss']['elo']} | "
            f"{r['log_loss']['mlp_raw']} | {r['log_loss']['mlp']} | [{ci[0]}, {ci[1]}] | "
            f"{r['auc']['mlp']} | {r['accuracy']['at_half']} | {r['accuracy']['tuned']} | "
            f"{r['accuracy']['threshold']} | {r['calibration_slope']} |"
        )
    with open(f"{OUT}/multisport_gpu_results.md", "w") as handle:
        handle.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
