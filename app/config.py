from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_dotenv(path: Path) -> None:
    try:
        text = path.read_text()
    except OSError:
        return
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(ROOT / ".env")


def _path(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value).expanduser() if value else default


@dataclass(frozen=True)
class Settings:
    app_env: str = os.environ.get("APP_ENV", "development")
    database_path: Path = _path("DATABASE_PATH", Path("/var/lib/sports-prediction/sports.sqlite"))
    data_dir: Path = _path("DATA_DIR", ROOT / "data")
    model_dir: Path = _path("MODEL_DIR", ROOT / "models" / "artifacts")
    frontend_dir: Path = _path("FRONTEND_DIR", ROOT / "frontend")
    reports_dir: Path = _path("REPORTS_DIR", ROOT / "reports")
    log_level: str = os.environ.get("LOG_LEVEL", "INFO")
    search_max_queries_per_event: int = int(os.environ.get("SEARCH_MAX_QUERIES_PER_EVENT", "4"))
    search_daily_query_budget: int = int(os.environ.get("SEARCH_DAILY_QUERY_BUDGET", "30"))
    nhl_api_base: str = os.environ.get("NHL_API_BASE", "https://api-web.nhle.com")
    odds_api_key: str = os.environ.get("ODDS_API_KEY", "")
    odds_api_base: str = os.environ.get("ODDS_API_BASE", "https://api.the-odds-api.com/v4")
    odds_regions: str = os.environ.get("ODDS_API_REGIONS", "us,eu,au")
    odds_markets: str = os.environ.get("ODDS_API_MARKETS", "h2h,spreads,totals")
    therundown_api_key: str = os.environ.get("THERUNDOWN_API_KEY", "")
    livetennis_api_key: str = os.environ.get("LIVETENNIS_API_KEY", "")
    livetennis_history_mode: str = os.environ.get("LIVETENNIS_HISTORY_MODE", "off")
    pandascore_api_key: str = os.environ.get("PANDASCORE_API_KEY", "")
    subq_api_key: str = os.environ.get("SUBQ_API_KEY", "")
    subq_api_base: str = os.environ.get("SUBQ_API_BASE", "https://api.subq.ai/v1")
    subq_model: str = os.environ.get("SUBQ_MODEL", "subq-snap-latest")
    subq_mode: str = os.environ.get("SUBQ_MODE", "flag")
    subq_max_per_cycle: int = int(os.environ.get("SUBQ_MAX_PER_CYCLE", "5"))
    subq_publish_threshold: float = float(os.environ.get("SUBQ_PUBLISH_THRESHOLD", "0.9"))
    subq_abstain_threshold: float = float(os.environ.get("SUBQ_ABSTAIN_THRESHOLD", "0.45"))
    subq_context_daily_token_budget: int = int(
        os.environ.get("SUBQ_CONTEXT_DAILY_TOKEN_BUDGET", "4000000")
    )
    subq_context_max_events_per_day: int = int(
        os.environ.get("SUBQ_CONTEXT_MAX_EVENTS_PER_DAY", "600")
    )
    subq_context_max_tokens_per_request: int = int(
        os.environ.get("SUBQ_CONTEXT_MAX_TOKENS_PER_REQUEST", "8000")
    )
    subq_context_tokens_per_event: int = int(
        os.environ.get("SUBQ_CONTEXT_TOKENS_PER_EVENT", "12000")
    )
    subq_context_tokens_per_sport: int = int(
        os.environ.get("SUBQ_CONTEXT_TOKENS_PER_SPORT", "250000")
    )
    subq_context_tokens_per_retrain: int = int(
        os.environ.get("SUBQ_CONTEXT_TOKENS_PER_RETRAIN", "100000")
    )
    subq_context_daily_token_ceiling: int = int(
        os.environ.get("SUBQ_CONTEXT_DAILY_TOKEN_CEILING", "24000000")
    )
    subq_context_max_events_ceiling: int = int(
        os.environ.get("SUBQ_CONTEXT_MAX_EVENTS_CEILING", "3000")
    )
    subq_context_batch_size: int = int(os.environ.get("SUBQ_CONTEXT_BATCH_SIZE", "50"))
    agnos_mode: str = os.environ.get("AGNOS_MODE", "shadow")
    context_signals_mode: str = os.environ.get("CONTEXT_SIGNALS_MODE", "off")
    market_consensus_mode: str = os.environ.get("MARKET_CONSENSUS_MODE", "off")
    auto_retrain_mode: str = os.environ.get("AUTO_RETRAIN_MODE", "shadow")
    retrain_cooldown_hours: int = int(os.environ.get("RETRAIN_COOLDOWN_HOURS", "12"))
    retrain_min_settled: int = int(os.environ.get("RETRAIN_MIN_SETTLED", "50"))
    retrain_min_new_settled: int = int(os.environ.get("RETRAIN_MIN_NEW_SETTLED", "30"))
    retrain_bootstrap_samples: int = int(os.environ.get("RETRAIN_BOOTSTRAP_SAMPLES", "2000"))
    retrain_significance_alpha: float = float(os.environ.get("RETRAIN_SIGNIFICANCE_ALPHA", "0.05"))
    live_calibration_mode: str = os.environ.get("LIVE_CALIBRATION_MODE", "shadow")
    live_calibration_min_rows: int = int(os.environ.get("LIVE_CALIBRATION_MIN_ROWS", "150"))
    live_calibration_min_new: int = int(os.environ.get("LIVE_CALIBRATION_MIN_NEW", "25"))
    outlier_watch_percentile: float = float(os.environ.get("OUTLIER_WATCH_PERCENTILE", "0.90"))
    outlier_volatile_percentile: float = float(os.environ.get("OUTLIER_VOLATILE_PERCENTILE", "0.95"))
    outlier_abstain_percentile: float = float(os.environ.get("OUTLIER_ABSTAIN_PERCENTILE", "0.99"))


settings = Settings()
