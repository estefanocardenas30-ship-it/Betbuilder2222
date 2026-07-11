# ERD — Betbuilder2222

Diagrama entidad-relación (Mermaid). Ver `db/schema.sql` para el DDL completo
(Postgres, compatible con Neon y Supabase).

```mermaid
erDiagram
    LEAGUES ||--o{ TEAMS : "participa en"
    LEAGUES ||--o{ MATCHES : "programa"
    LEAGUES ||--o{ MODEL_PARAMS_HISTORY : "calibra"
    TEAMS ||--o{ TEAM_ALIASES : "tiene"
    TEAMS ||--o{ PLAYERS : "contrata"
    TEAMS ||--o{ MODEL_PARAMS_HISTORY : "parametros de"
    PLAYERS ||--o{ PLAYER_ALIASES : "tiene"
    PLAYERS ||--o{ PLAYER_SEASON_STATS : "acumula"
    MATCHES ||--o{ MATCH_STATS : "genera"
    MATCHES ||--o{ MANUAL_ODDS_LOG : "referencia"
    TEAMS ||--o{ MATCHES : "local"
    TEAMS ||--o{ MATCHES : "visitante"
    MATCH_STATS }o--|| TEAMS : "pertenece a"

    LEAGUES {
        int id PK
        string slug UK "chile-primera, epl, libertadores, wc2026"
        string name
        string country
        string competition_type "league|cup|worldcup"
        int sofascore_tournament_id
        int sofascore_season_id
        boolean active
    }

    TEAMS {
        int id PK
        string name
        string short_name
        string country
        int sofascore_id UK
        string logo_url
    }

    TEAM_ALIASES {
        int id PK
        int team_id FK
        string alias
        string source "sofascore|betano|manual"
        boolean confirmed
    }

    PLAYERS {
        int id PK
        int team_id FK
        string name
        int sofascore_id UK
        string position
        date birth_date
        string photo_url
    }

    PLAYER_ALIASES {
        int id PK
        int player_id FK
        string alias
        string source
        boolean confirmed
    }

    MATCHES {
        int id PK
        int league_id FK
        int home_team_id FK
        int away_team_id FK
        int sofascore_id UK
        timestamptz kickoff_utc
        string status "scheduled|live|finished|postponed"
        string round
        string stage "group|round_of_16|final... (solo cup/worldcup)"
        int home_score
        int away_score
        int home_score_ht
        int away_score_ht
    }

    MATCH_STATS {
        int id PK
        int match_id FK
        int team_id FK
        int shots_total
        int shots_on_target
        int shots_off_target
        int shots_blocked
        int goals
        int assists
        numeric xg
        numeric xga
        numeric possession_pct
        int passes_completed
        int passes_attempted
        numeric pass_accuracy_pct
        int corners
        int fouls
        int yellow_cards
        int red_cards
    }

    PLAYER_SEASON_STATS {
        int id PK
        int player_id FK
        int league_id FK
        int season_year
        int minutes_played
        int goals
        int assists
        int shots_total
        int shots_on_target
        int yellow_cards
        int red_cards
        boolean injured
        boolean suspended
        timestamptz updated_at
    }

    MODEL_PARAMS_HISTORY {
        int id PK
        int league_id FK
        int team_id FK
        numeric attack
        numeric defence
        numeric home_advantage
        numeric rho
        timestamptz calibrated_at
        date data_window_start
        date data_window_end
        int n_matches_used
        boolean is_prior_fallback
    }

    MANUAL_ODDS_LOG {
        int id PK
        int match_id FK
        string market "1x2|ou_2_5|btts|..."
        string selection "home|draw|away|over|under|yes|no"
        numeric odds_value
        numeric model_probability
        numeric fair_odds
        numeric ev_pct
        int confidence_n_matches
        timestamptz entered_at
        string notes
    }

    SYNC_RUNS {
        int id PK
        string source "sofascore"
        timestamptz started_at
        timestamptz finished_at
        string status "running|success|failed|partial"
        int records_new
        int records_updated
        string error_message
    }
```

## Notas de diseño

- `team_aliases`/`player_aliases` con `confirmed=false` permiten que el
  fuzzy matching (rapidfuzz) proponga candidatos sin auto-aceptarlos: un
  paso de revisión (script `data-sync/entity_resolution.py --review`)
  lista los pendientes antes de que se usen para vincular datos.
- `model_params_history` no tiene una fila "vigente" especial: la última
  fila por `(league_id, team_id)` ordenada por `calibrated_at` **es** la
  vigente. Esto da auditoría completa de qué parámetros hubieran aplicado
  en cualquier fecha pasada (para backtesting en Fase 3).
- `manual_odds_log` es append-only: nunca se actualiza una fila, cada
  cuota ingresada crea un nuevo registro con su propio timestamp, de
  modo que sirve como historial de decisiones sin necesitar una tabla
  separada de "journaling".
- `matches.stage` es nulo para ligas de todos-contra-todos (Chile, EPL) y
  se usa solo para Copa Libertadores / Mundial 2026 (fases de grupos y
  eliminación directa).
