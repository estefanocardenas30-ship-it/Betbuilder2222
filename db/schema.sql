-- Betbuilder2222 — schema Postgres (Neon / Supabase, free tier)
-- Ejecutar una vez en la DB nueva. Idempotente vía IF NOT EXISTS.

CREATE TABLE IF NOT EXISTS leagues (
    id                      SERIAL PRIMARY KEY,
    slug                    TEXT NOT NULL UNIQUE,           -- 'chile-primera', 'epl', 'libertadores', 'wc2026'
    name                    TEXT NOT NULL,
    country                 TEXT,
    competition_type        TEXT NOT NULL CHECK (competition_type IN ('league', 'cup', 'worldcup')),
    sofascore_tournament_id INTEGER,
    sofascore_season_id     INTEGER,
    active                  BOOLEAN NOT NULL DEFAULT TRUE,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS teams (
    id              SERIAL PRIMARY KEY,
    name            TEXT NOT NULL,
    short_name      TEXT,
    country         TEXT,
    sofascore_id    INTEGER UNIQUE,
    logo_url        TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS team_aliases (
    id          SERIAL PRIMARY KEY,
    team_id     INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
    alias       TEXT NOT NULL,
    source      TEXT NOT NULL DEFAULT 'manual',  -- 'sofascore' | 'betano' | 'manual'
    confirmed   BOOLEAN NOT NULL DEFAULT FALSE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (alias, source)
);

CREATE TABLE IF NOT EXISTS players (
    id              SERIAL PRIMARY KEY,
    team_id         INTEGER REFERENCES teams(id) ON DELETE SET NULL,
    name            TEXT NOT NULL,
    sofascore_id    INTEGER UNIQUE,
    position        TEXT,
    birth_date      DATE,
    photo_url       TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS player_aliases (
    id          SERIAL PRIMARY KEY,
    player_id   INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    alias       TEXT NOT NULL,
    source      TEXT NOT NULL DEFAULT 'manual',
    confirmed   BOOLEAN NOT NULL DEFAULT FALSE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (alias, source)
);

CREATE TABLE IF NOT EXISTS matches (
    id              SERIAL PRIMARY KEY,
    league_id       INTEGER NOT NULL REFERENCES leagues(id) ON DELETE CASCADE,
    home_team_id    INTEGER NOT NULL REFERENCES teams(id),
    away_team_id    INTEGER NOT NULL REFERENCES teams(id),
    sofascore_id    INTEGER UNIQUE,
    kickoff_utc     TIMESTAMPTZ NOT NULL,
    status          TEXT NOT NULL DEFAULT 'scheduled' CHECK (status IN ('scheduled', 'live', 'finished', 'postponed', 'cancelled')),
    round           TEXT,
    stage           TEXT,                 -- solo cup/worldcup: 'group', 'round_of_16', 'quarterfinal', 'semifinal', 'final'
    home_score      INTEGER,
    away_score      INTEGER,
    home_score_ht   INTEGER,
    away_score_ht   INTEGER,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (home_team_id <> away_team_id),
    CHECK (home_score IS NULL OR home_score >= 0),
    CHECK (away_score IS NULL OR away_score >= 0)
);

CREATE INDEX IF NOT EXISTS idx_matches_league_kickoff ON matches (league_id, kickoff_utc);
CREATE INDEX IF NOT EXISTS idx_matches_status ON matches (status);
CREATE INDEX IF NOT EXISTS idx_matches_teams ON matches (home_team_id, away_team_id);

CREATE TABLE IF NOT EXISTS match_stats (
    id                  SERIAL PRIMARY KEY,
    match_id            INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    team_id             INTEGER NOT NULL REFERENCES teams(id),
    shots_total         INTEGER,
    shots_on_target     INTEGER,
    shots_off_target    INTEGER,
    shots_blocked       INTEGER,
    goals               INTEGER,
    assists             INTEGER,
    xg                  NUMERIC(5,2),
    xga                 NUMERIC(5,2),
    possession_pct      NUMERIC(5,2),
    passes_completed    INTEGER,
    passes_attempted    INTEGER,
    pass_accuracy_pct   NUMERIC(5,2),
    corners             INTEGER,
    fouls               INTEGER,
    yellow_cards        INTEGER,
    red_cards           INTEGER,
    UNIQUE (match_id, team_id),
    CHECK (possession_pct IS NULL OR (possession_pct >= 0 AND possession_pct <= 100))
);

CREATE INDEX IF NOT EXISTS idx_match_stats_team ON match_stats (team_id);

CREATE TABLE IF NOT EXISTS player_season_stats (
    id                  SERIAL PRIMARY KEY,
    player_id           INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    league_id           INTEGER NOT NULL REFERENCES leagues(id) ON DELETE CASCADE,
    season_year         INTEGER NOT NULL,
    minutes_played      INTEGER DEFAULT 0,
    goals               INTEGER DEFAULT 0,
    assists             INTEGER DEFAULT 0,
    shots_total         INTEGER DEFAULT 0,
    shots_on_target     INTEGER DEFAULT 0,
    yellow_cards        INTEGER DEFAULT 0,
    red_cards           INTEGER DEFAULT 0,
    injured             BOOLEAN NOT NULL DEFAULT FALSE,
    suspended           BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (player_id, league_id, season_year)
);

CREATE TABLE IF NOT EXISTS model_params_history (
    id                  SERIAL PRIMARY KEY,
    league_id           INTEGER NOT NULL REFERENCES leagues(id) ON DELETE CASCADE,
    team_id             INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
    attack              NUMERIC(8,5) NOT NULL,
    defence             NUMERIC(8,5) NOT NULL,
    home_advantage      NUMERIC(8,5) NOT NULL,
    rho                 NUMERIC(8,5) NOT NULL,
    calibrated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    data_window_start   DATE,
    data_window_end     DATE,
    n_matches_used      INTEGER NOT NULL DEFAULT 0,
    is_prior_fallback   BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS idx_model_params_lookup ON model_params_history (league_id, team_id, calibrated_at DESC);

CREATE TABLE IF NOT EXISTS manual_odds_log (
    id                      SERIAL PRIMARY KEY,
    match_id                INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    market                  TEXT NOT NULL,   -- '1x2' | 'ou_2_5' | 'btts' | ...
    selection               TEXT NOT NULL,   -- 'home' | 'draw' | 'away' | 'over' | 'under' | 'yes' | 'no'
    odds_value              NUMERIC(6,3) NOT NULL CHECK (odds_value > 1),
    model_probability       NUMERIC(6,5) NOT NULL,
    fair_odds               NUMERIC(6,3) NOT NULL,
    ev_pct                  NUMERIC(6,2) NOT NULL,
    confidence_n_matches    INTEGER NOT NULL DEFAULT 0,
    entered_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    notes                   TEXT
);

CREATE INDEX IF NOT EXISTS idx_manual_odds_match ON manual_odds_log (match_id);

CREATE TABLE IF NOT EXISTS sync_runs (
    id              SERIAL PRIMARY KEY,
    source          TEXT NOT NULL DEFAULT 'sofascore',
    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at     TIMESTAMPTZ,
    status          TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'success', 'failed', 'partial')),
    records_new     INTEGER DEFAULT 0,
    records_updated INTEGER DEFAULT 0,
    error_message   TEXT
);
