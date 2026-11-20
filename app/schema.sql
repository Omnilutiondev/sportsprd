PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS competitions (
    id TEXT PRIMARY KEY,
    sport TEXT NOT NULL,
    name TEXT NOT NULL,
    region TEXT NOT NULL DEFAULT 'Global',
    country TEXT,
    tier TEXT,
    gender TEXT,
    season_format TEXT,
    source TEXT,
    license TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_competitions_sport ON competitions (sport, region, active);

CREATE TABLE IF NOT EXISTS teams (
    id TEXT PRIMARY KEY,
    sport TEXT NOT NULL,
    league TEXT NOT NULL,
    name TEXT NOT NULL,
    abbreviation TEXT,
    hand TEXT,
    source TEXT NOT NULL,
    source_url TEXT,
    license TEXT,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_teams_lookup ON teams (sport, league, lower(name));

CREATE TABLE IF NOT EXISTS players (
    id TEXT PRIMARY KEY,
    sport TEXT NOT NULL,
    team_id TEXT,
    name TEXT NOT NULL,
    position TEXT,
    shoots TEXT,
    source TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    sport TEXT NOT NULL,
    league TEXT NOT NULL,
    title TEXT,
    competition_id TEXT,
    region TEXT,
    country TEXT,
    season TEXT,
    start_time_utc TEXT NOT NULL,
    home_team_id TEXT NOT NULL,
    away_team_id TEXT NOT NULL,
    venue TEXT,
    status TEXT NOT NULL,
    home_score INTEGER,
    away_score INTEGER,
    is_final INTEGER NOT NULL DEFAULT 0,
    score_detail TEXT,
    surface TEXT,
    duration_minutes INTEGER,
    round TEXT,
    home_entry TEXT,
    away_entry TEXT,
    merged_into TEXT,
    source TEXT NOT NULL,
    source_url TEXT,
    license TEXT,
    ingested_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_start ON events (sport, start_time_utc);
CREATE INDEX IF NOT EXISTS idx_events_competition ON events (sport, competition_id, start_time_utc);
CREATE INDEX IF NOT EXISTS idx_events_region ON events (sport, region, start_time_utc);
CREATE INDEX IF NOT EXISTS idx_events_final ON events (sport, is_final, start_time_utc);
CREATE INDEX IF NOT EXISTS idx_events_teams ON events (sport, home_team_id, away_team_id);
CREATE INDEX IF NOT EXISTS idx_events_teams_rev ON events (sport, away_team_id, home_team_id);

CREATE TABLE IF NOT EXISTS research_requests (
    event_id TEXT PRIMARY KEY,
    requested_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS hockey_team_seasons (
    season INTEGER NOT NULL,
    team TEXT NOT NULL,
    xgoals_pct REAL,
    corsi_pct REAL,
    goals_for REAL,
    goals_against REAL,
    gsae REAL,
    save_pct REAL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (season, team)
);

CREATE TABLE IF NOT EXISTS hockey_game_stats (
    event_id TEXT PRIMARY KEY,
    period_scores TEXT,
    first_goal_team_id TEXT,
    home_shots INTEGER,
    away_shots INTEGER,
    regulation_home_score INTEGER,
    regulation_away_score INTEGER,
    last_period_type TEXT,
    source TEXT NOT NULL,
    source_url TEXT,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_hockey_game_stats_first_goal ON hockey_game_stats (first_goal_team_id);

CREATE TABLE IF NOT EXISTS tennis_tournaments (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    tour TEXT,
    city TEXT,
    country TEXT,
    surface TEXT,
    tier TEXT,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tennis_tournaments_name ON tennis_tournaments (lower(name));

CREATE TABLE IF NOT EXISTS tennis_match_stats (
    event_id TEXT NOT NULL,
    player_id TEXT NOT NULL,
    aces INTEGER,
    double_faults INTEGER,
    serve_points INTEGER,
    first_in INTEGER,
    first_won INTEGER,
    second_won INTEGER,
    service_games INTEGER,
    bp_saved INTEGER,
    bp_faced INTEGER,
    PRIMARY KEY (event_id, player_id)
);

CREATE TABLE IF NOT EXISTS odds_raw (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    market TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    captured_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_odds_raw_event ON odds_raw (event_id, market);

CREATE TABLE IF NOT EXISTS odds_normalized (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    market TEXT NOT NULL,
    side TEXT NOT NULL,
    line REAL,
    decimal_odds REAL NOT NULL,
    captured_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_odds_norm_event ON odds_normalized (event_id, market);

CREATE TABLE IF NOT EXISTS odds_validated (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    market TEXT NOT NULL,
    side TEXT NOT NULL,
    line REAL,
    decimal_odds REAL NOT NULL,
    captured_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS odds_quarantine (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT,
    provider TEXT,
    market TEXT,
    reason TEXT NOT NULL,
    payload_json TEXT,
    captured_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feature_snapshots (
    id TEXT PRIMARY KEY,
    event_id TEXT NOT NULL,
    sport TEXT NOT NULL,
    model_version TEXT NOT NULL,
    features_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_feature_event ON feature_snapshots (event_id);

CREATE TABLE IF NOT EXISTS model_versions (
    version TEXT PRIMARY KEY,
    sport TEXT NOT NULL,
    market TEXT NOT NULL,
    title TEXT,
    artifact_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    trained_at TEXT NOT NULL,
    train_start TEXT,
    train_end TEXT,
    metrics_json TEXT NOT NULL,
    status TEXT NOT NULL,
    card_path TEXT
);

CREATE TABLE IF NOT EXISTS model_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    model_version TEXT NOT NULL,
    dataset TEXT NOT NULL,
    metric TEXT NOT NULL,
    value REAL NOT NULL,
    n INTEGER,
    recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_metrics_version ON model_metrics (model_version, dataset);

CREATE TABLE IF NOT EXISTS predictions (
    id TEXT PRIMARY KEY,
    event_id TEXT NOT NULL,
    sport TEXT NOT NULL,
    market TEXT NOT NULL,
    selection TEXT NOT NULL,
    line REAL,
    probability REAL NOT NULL,
    raw_probability REAL,
    reasoning_lean TEXT,
    factor_lean TEXT,
    lean TEXT,
    confidence REAL NOT NULL,
    model_version TEXT NOT NULL,
    feature_snapshot_id TEXT,
    data_freshness_seconds INTEGER,
    status TEXT NOT NULL,
    abstain_reason TEXT,
    evidence_json TEXT,
    created_at TEXT NOT NULL,
    published_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_predictions_event ON predictions (event_id, market);
CREATE INDEX IF NOT EXISTS idx_predictions_published ON predictions (published_at);

CREATE TABLE IF NOT EXISTS outcomes (
    event_id TEXT PRIMARY KEY,
    sport TEXT NOT NULL,
    home_score INTEGER NOT NULL,
    away_score INTEGER NOT NULL,
    total_goals INTEGER NOT NULL,
    winner TEXT NOT NULL,
    settled_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settlements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prediction_id TEXT NOT NULL UNIQUE,
    outcome TEXT NOT NULL,
    correct INTEGER NOT NULL,
    brier_component REAL NOT NULL,
    log_loss_component REAL NOT NULL,
    settled_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evidence (
    id TEXT PRIMARY KEY,
    event_id TEXT,
    sport TEXT NOT NULL,
    source TEXT NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    snippet TEXT,
    published_at TEXT,
    retrieved_at TEXT NOT NULL,
    reliability REAL NOT NULL DEFAULT 0.5,
    flags TEXT
);
CREATE INDEX IF NOT EXISTS idx_evidence_event ON evidence (event_id);

CREATE TABLE IF NOT EXISTS source_reliability (
    source TEXT PRIMARY KEY,
    score REAL NOT NULL,
    notes TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vetting_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prediction_id TEXT NOT NULL,
    risk TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS debriefs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prediction_id TEXT NOT NULL,
    taxonomy TEXT NOT NULL,
    notes TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    run_after TEXT NOT NULL,
    lease_until TEXT,
    last_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs (status, run_after);

CREATE TABLE IF NOT EXISTS run_journal (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    meta_json TEXT
);

CREATE TABLE IF NOT EXISTS run_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    step TEXT NOT NULL,
    status TEXT NOT NULL,
    detail TEXT,
    recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS run_checkpoints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    checkpoint TEXT NOT NULL,
    payload_json TEXT,
    recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS provider_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider TEXT NOT NULL,
    operation TEXT NOT NULL,
    status TEXT NOT NULL,
    latency_ms INTEGER,
    detail TEXT,
    attempted_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS data_quality_checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    check_name TEXT NOT NULL,
    status TEXT NOT NULL,
    detail TEXT,
    recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS drift_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    model_version TEXT NOT NULL,
    metric TEXT NOT NULL,
    value REAL NOT NULL,
    recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS backtest_predictions (
    id TEXT PRIMARY KEY,
    sport TEXT NOT NULL,
    market TEXT NOT NULL,
    title TEXT,
    model_version TEXT NOT NULL,
    start_time_utc TEXT NOT NULL,
    probability REAL NOT NULL,
    outcome INTEGER NOT NULL,
    correct INTEGER NOT NULL,
    brier REAL NOT NULL,
    log_loss REAL NOT NULL,
    split TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_backtest_sport ON backtest_predictions (sport, market);

CREATE TABLE IF NOT EXISTS clocks (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    subject TEXT NOT NULL,
    due_at TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_clocks_status ON clocks (status, due_at);

CREATE TABLE IF NOT EXISTS claims (
    resource TEXT PRIMARY KEY,
    holder TEXT NOT NULL,
    leased_until TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS board_facts (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subq_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prediction_id TEXT NOT NULL UNIQUE,
    decision TEXT NOT NULL,
    risk TEXT,
    reason TEXT,
    model TEXT,
    model_version TEXT,
    noul REAL,
    latency_ms INTEGER,
    fallback TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS prediction_diagnostics (
    prediction_id TEXT PRIMARY KEY,
    event_id TEXT NOT NULL,
    sport TEXT NOT NULL,
    market TEXT NOT NULL,
    selection TEXT,
    model_version TEXT,
    baseline_family TEXT,
    baseline_probability REAL,
    champion_probability REAL,
    disagreement REAL,
    conformal_lower REAL,
    conformal_upper REAL,
    flag TEXT NOT NULL,
    lean TEXT,
    confidence_score REAL,
    data_quality REAL,
    uncertainty REAL,
    lean_score REAL,
    lean_confidence REAL,
    lean_coverage REAL,
    lean_contributions_json TEXT,
    components_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_diagnostics_sport ON prediction_diagnostics (sport, market, created_at);

CREATE TABLE IF NOT EXISTS closing_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL,
    sport TEXT NOT NULL,
    market TEXT NOT NULL,
    provider TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    lock_time TEXT,
    consensus_probability REAL NOT NULL,
    raw_json TEXT,
    UNIQUE(event_id, market, provider, captured_at)
);
CREATE INDEX IF NOT EXISTS idx_closing_event ON closing_snapshots (event_id, market, captured_at);

CREATE TABLE IF NOT EXISTS context_signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL,
    sport TEXT NOT NULL,
    source TEXT NOT NULL,
    signal TEXT NOT NULL,
    value REAL NOT NULL,
    confidence REAL NOT NULL,
    evidence_json TEXT,
    content_hash TEXT,
    fetched_at TEXT NOT NULL,
    UNIQUE(event_id, source, signal, content_hash)
);
CREATE INDEX IF NOT EXISTS idx_context_event ON context_signals (event_id, fetched_at);

CREATE TABLE IF NOT EXISTS live_calibrators (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sport TEXT NOT NULL,
    market TEXT NOT NULL,
    model_version TEXT NOT NULL,
    method TEXT NOT NULL,
    artifact_path TEXT NOT NULL,
    n INTEGER NOT NULL,
    trained_at TEXT NOT NULL,
    status TEXT NOT NULL,
    UNIQUE(sport, market, model_version)
);
CREATE INDEX IF NOT EXISTS idx_live_calibrator_model ON live_calibrators (sport, market, model_version);

CREATE TABLE IF NOT EXISTS model_monitor_windows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sport TEXT NOT NULL,
    market TEXT NOT NULL,
    title TEXT,
    model_version TEXT,
    window_end TEXT NOT NULL,
    n INTEGER NOT NULL,
    log_loss REAL,
    brier REAL,
    calibration_slope REAL,
    calibration_intercept REAL,
    ece REAL,
    flag_rate REAL,
    new_settled INTEGER,
    log_loss_lower REAL,
    log_loss_upper REAL,
    significant INTEGER,
    status TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_monitor_sport ON model_monitor_windows (sport, market, window_end);

CREATE TABLE IF NOT EXISTS retraining_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sport TEXT NOT NULL,
    market TEXT NOT NULL,
    title TEXT,
    trigger TEXT NOT NULL,
    status TEXT NOT NULL,
    detail TEXT,
    champion_version TEXT,
    challenger_version TEXT,
    metrics_json TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    UNIQUE(sport, market, started_at)
);
CREATE INDEX IF NOT EXISTS idx_retraining_sport ON retraining_runs (sport, market, started_at);

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);
