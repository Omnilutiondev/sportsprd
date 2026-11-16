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
    search_max_queries_per_event: int = int(os.environ.get("SEARCH_MAX_QUERIES_PER_EVENT", "3"))
    search_daily_query_budget: int = int(os.environ.get("SEARCH_DAILY_QUERY_BUDGET", "30"))
    nhl_api_base: str = os.environ.get("NHL_API_BASE", "https://api-web.nhle.com")
    odds_api_key: str = os.environ.get("ODDS_API_KEY", "")
    odds_api_base: str = os.environ.get("ODDS_API_BASE", "https://api.the-odds-api.com/v4")
    odds_regions: str = os.environ.get("ODDS_API_REGIONS", "us")
    odds_markets: str = os.environ.get("ODDS_API_MARKETS", "h2h,spreads,totals")
    therundown_api_key: str = os.environ.get("THERUNDOWN_API_KEY", "")
    pandascore_api_key: str = os.environ.get("PANDASCORE_API_KEY", "")
    subq_api_key: str = os.environ.get("SUBQ_API_KEY", "")
    subq_api_base: str = os.environ.get("SUBQ_API_BASE", "https://api.subq.ai/v1")
    subq_model: str = os.environ.get("SUBQ_MODEL", "subq-snap-latest")
    subq_mode: str = os.environ.get("SUBQ_MODE", "flag")
    subq_max_per_cycle: int = int(os.environ.get("SUBQ_MAX_PER_CYCLE", "5"))
    subq_publish_threshold: float = float(os.environ.get("SUBQ_PUBLISH_THRESHOLD", "0.9"))
    subq_abstain_threshold: float = float(os.environ.get("SUBQ_ABSTAIN_THRESHOLD", "0.45"))


settings = Settings()
