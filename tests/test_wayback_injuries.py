from __future__ import annotations

import pandas as pd

from scripts import wayback_injuries as wayback

HTML = """
<div class="ResponsiveTable Table__league-injuries">
  <div class="Table__Title">Atlanta Hawks</div>
  <table><tbody>
    <tr><td>Player One</td><td>SG</td><td>Dec 2</td><td>Day-To-Day</td><td>note</td></tr>
    <tr><td>Player Two</td><td>C</td><td>Dec 6</td><td>Out</td><td></td></tr>
  </tbody></table>
</div>
<div class="ResponsiveTable Table__league-injuries">
  <div class="Table__Title">Boston Celtics</div>
  <table><tbody>
    <tr><td>Player Three</td><td>PG</td><td>Jan 4</td><td>Injured Reserve</td><td></td></tr>
  </tbody></table>
</div>
"""


def test_parse_injury_boxes(tmp_path):
    path = tmp_path / "page.html"
    path.write_text(HTML, encoding="utf-8")
    rows = wayback._parse(path)
    assert [row["team"] for row in rows] == ["Atlanta Hawks", "Atlanta Hawks", "Boston Celtics"]
    assert [row["status"] for row in rows] == ["dtd", "out", "ir"]
    assert rows[0]["player"] == "Player One"


def test_burden_aggregates_statuses():
    rows = pd.DataFrame(
        [
            {"team": "A", "captured_at": "2024-12-01T10:00:00+00:00", "status": "out"},
            {"team": "A", "captured_at": "2024-12-01T10:00:00+00:00", "status": "dtd"},
            {"team": "A", "captured_at": "2024-12-01T10:00:00+00:00", "status": "dtd"},
        ]
    )
    burden = wayback._burden(rows)
    row = burden.iloc[0]
    assert row["out"] == 1
    assert row["dtd"] == 2
    assert row["burden"] == 2.0
