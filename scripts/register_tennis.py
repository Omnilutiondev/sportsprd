from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.config import settings  # noqa: E402
from app.services import model_registry  # noqa: E402


def main() -> int:
    metrics_path = settings.reports_dir / "tennis_baseline_metrics.json"
    artifact = settings.model_dir / "tennis_baseline.joblib"
    if not metrics_path.exists() or not artifact.exists():
        print("tennis metrics or artifact missing; skipping registration")
        return 1

    raw = json.loads(metrics_path.read_text())
    metrics = {
        "test_calibrated": raw["model"]["test_final"],
        "validation_calibrated": raw["model"]["validation"],
        "baselines": {"rank_favourite": raw["baseline"]["rank_favourite"]},
    }

    card = settings.reports_dir / "model_card_tennis_moneyline.md"
    card.write_text(
        "\n".join(
            [
                "# Model card — tennis moneyline (shadow)",
                "",
                f"Training window: {raw['data']['date_min']} to {raw['data']['date_max']}",
                f"Matches: {raw['data']['rows']} (train {raw['data']['train_rows']}, "
                f"validation {raw['data']['validation_rows']}, test {raw['data']['test_rows']})",
                "Model: HistGradientBoostingClassifier with causal Elo, form and ranking features",
                "",
                "## Held-out metrics",
                "```json",
                json.dumps(metrics["test_calibrated"], indent=2),
                "```",
                "",
                "## Status",
                "Shadow. Results are shown in coverage and metrics only; no live tennis estimates are published",
                "until future fixtures and a passing publish gate exist.",
                "",
                "Not betting advice. No odds are used as inputs.",
                "",
            ]
        )
    )

    db.init_db()
    conn = db.connect()
    try:
        model_registry.register(
            conn,
            version="tennis-moneyline-2026-11-15",
            sport="tennis",
            market="moneyline",
            artifact=artifact,
            metrics=metrics,
            train_start=raw["data"]["date_min"],
            train_end=raw["data"]["date_max"],
            card=card,
            status="shadow",
        )
    finally:
        conn.close()
    print("registered tennis model as shadow", metrics["test_calibrated"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
