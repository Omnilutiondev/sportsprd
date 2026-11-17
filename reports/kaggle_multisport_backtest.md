# Kaggle multi-sport backtest

Kaggle-hosted MLP versus a gradient-boosted baseline on the same splits.
Deltas are paired bootstrap log-loss differences; negative means the first model is better.

| Sport | Rows | Baseline | MLP | App | Δ MLP vs baseline | Δ MLP vs app |
|---|---:|---:|---:|---:|---:|---:|
| hockey | 1195 | 0.6824 | 0.6771 | 0.6772 | -0.0053 [-0.0124, +0.0019] | -0.0001 [-0.0044, +0.0046] |
| tennis | 2541 | 0.6236 | 0.6160 | 0.6116 | -0.0076 [-0.0123, -0.0032] | +0.0043 [-0.0006, +0.0094] |
| volleyball | 2393 | 0.5106 | 0.5081 | 0.4927 | -0.0024 [-0.0135, +0.0082] | +0.0155 [+0.0086, +0.0224] |
| esports | 335 | 0.7078 | 0.6770 | 0.6614 | -0.0309 [-0.0746, +0.0086] | +0.0155 [-0.0288, +0.0568] |