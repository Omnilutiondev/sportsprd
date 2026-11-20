from __future__ import annotations

import pytest

from scripts import backtest


def test_row_stores_selected_side_probability_for_home():
    row = backtest._row("hockey", "moneyline", None, "e1", "v1", "2026-01-01T00:00:00Z", 0.70, 1, "holdout", "now")
    assert row[6] == 0.70
    assert row[7] == 1
    assert row[8] == 1
    assert row[10] == pytest.approx(0.3567, abs=1e-4)


def test_row_stores_selected_side_probability_for_away():
    row = backtest._row("hockey", "moneyline", None, "e1", "v1", "2026-01-01T00:00:00Z", 0.30, 1, "holdout", "now")
    assert row[6] == 0.70
    assert row[7] == 1
    assert row[8] == 0
    assert row[10] == pytest.approx(1.2040, abs=1e-4)


def test_fixed_split_uses_training_boundaries():
    records = [
        {"start_time_utc": "2024-06-30T12:00:00Z"},
        {"start_time_utc": "2025-06-30T12:00:00Z"},
        {"start_time_utc": "2026-01-01T12:00:00Z"},
    ]
    train, val, test = backtest._split(records, "hockey")
    assert train == [records[0]]
    assert val == [records[1]]
    assert test == [records[2]]


def test_walk_forward_split_holds_out_the_tail():
    records = [{"start_time_utc": f"2026-01-{day:02d}T12:00:00Z"} for day in range(1, 21)]
    train, val, test = backtest._split(records, "volleyball")
    assert len(train) == 13
    assert len(val) == 3
    assert len(test) == 4
    assert train[-1]["start_time_utc"] < val[0]["start_time_utc"] < test[0]["start_time_utc"]


def test_rows_for_sport_rejects_thin_history(conn):
    with pytest.raises(RuntimeError, match="usable completed rows"):
        backtest.rows_for_sport(conn, "volleyball", "now")
