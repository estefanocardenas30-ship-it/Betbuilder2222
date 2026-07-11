"""Repositorio Postgres: unico modulo con SQL. `sync.py` no escribe SQL
directamente, siempre pasa por aqui — asi el resto del pipeline no sabe
si la DB detras es Neon, Supabase o cualquier otro Postgres compatible.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from datetime import date, datetime

import psycopg2
import psycopg2.extras

import config
from data_access_layer import RawMatch, RawMatchStats, RawTeam
from entity_resolution import CanonicalEntity, resolve

logger = logging.getLogger("data_sync.db")


class Repository:
    def __init__(self, dsn: str = config.DATABASE_URL) -> None:
        if not dsn:
            raise RuntimeError("DATABASE_URL no esta configurado")
        self._conn = psycopg2.connect(dsn)
        self._conn.autocommit = False

    def close(self) -> None:
        self._conn.close()

    @contextmanager
    def cursor(self):
        cur = self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        try:
            yield cur
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cur.close()

    # ------------------------------------------------------------------
    # leagues
    # ------------------------------------------------------------------

    def get_or_create_league(self, slug: str, name: str, country: str | None, competition_type: str,
                              tournament_id: int, season_id: int) -> int:
        with self.cursor() as cur:
            cur.execute("SELECT id FROM leagues WHERE slug = %s", (slug,))
            row = cur.fetchone()
            if row:
                cur.execute(
                    "UPDATE leagues SET sofascore_tournament_id=%s, sofascore_season_id=%s WHERE id=%s",
                    (tournament_id, season_id, row["id"]),
                )
                return row["id"]
            cur.execute(
                """INSERT INTO leagues (slug, name, country, competition_type,
                        sofascore_tournament_id, sofascore_season_id)
                   VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
                (slug, name, country, competition_type, tournament_id, season_id),
            )
            return cur.fetchone()["id"]

    # ------------------------------------------------------------------
    # teams (con resolucion de entidades)
    # ------------------------------------------------------------------

    def _team_catalog(self, cur) -> list[CanonicalEntity]:
        cur.execute(
            """SELECT t.id, t.name, COALESCE(array_agg(a.alias) FILTER (WHERE a.confirmed), '{}') AS aliases
               FROM teams t LEFT JOIN team_aliases a ON a.team_id = t.id
               GROUP BY t.id, t.name"""
        )
        return [CanonicalEntity(id=r["id"], name=r["name"], aliases=tuple(r["aliases"])) for r in cur.fetchall()]

    def upsert_team(self, raw: RawTeam) -> tuple[int, bool]:
        """Retorna (team_id, created). Resuelve por sofascore_id primero
        (match exacto de fuente), y si no existe usa fuzzy matching contra
        el catalogo canonico antes de crear un equipo nuevo."""
        with self.cursor() as cur:
            cur.execute("SELECT id FROM teams WHERE sofascore_id = %s", (raw.source_id,))
            row = cur.fetchone()
            if row:
                return row["id"], False

            catalog = self._team_catalog(cur)
            result = resolve(raw.name, catalog)

            if result.status == "confirmed" and result.matched_entity_id is not None:
                cur.execute("UPDATE teams SET sofascore_id = %s WHERE id = %s", (raw.source_id, result.matched_entity_id))
                return result.matched_entity_id, False

            if result.status == "pending_review" and result.matched_entity_id is not None:
                cur.execute(
                    """INSERT INTO team_aliases (team_id, alias, source, confirmed)
                       VALUES (%s, %s, 'sofascore', FALSE)
                       ON CONFLICT (alias, source) DO NOTHING""",
                    (result.matched_entity_id, raw.name),
                )
                logger.warning(
                    "Alias pendiente de revision: '%s' podria ser '%s' (score=%.1f)",
                    raw.name, result.matched_name, result.score,
                )
                # No se vincula automaticamente: se crea el equipo como
                # nuevo hasta que un humano confirme el alias.

            cur.execute(
                """INSERT INTO teams (name, short_name, country, sofascore_id, logo_url)
                   VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                (raw.name, raw.short_name, raw.country, raw.source_id, raw.logo_url),
            )
            return cur.fetchone()["id"], True

    # ------------------------------------------------------------------
    # matches / stats
    # ------------------------------------------------------------------

    def upsert_match(self, raw: RawMatch, league_id: int, home_team_id: int, away_team_id: int) -> tuple[int, bool]:
        with self.cursor() as cur:
            cur.execute("SELECT id FROM matches WHERE sofascore_id = %s", (raw.source_id,))
            row = cur.fetchone()
            if row:
                cur.execute(
                    """UPDATE matches SET status=%s, home_score=%s, away_score=%s,
                            home_score_ht=%s, away_score_ht=%s, kickoff_utc=%s, updated_at=now()
                       WHERE id=%s""",
                    (raw.status, raw.home_score, raw.away_score, raw.home_score_ht, raw.away_score_ht,
                     raw.kickoff_utc, row["id"]),
                )
                return row["id"], False

            cur.execute(
                """INSERT INTO matches (league_id, home_team_id, away_team_id, sofascore_id,
                        kickoff_utc, status, round, stage, home_score, away_score,
                        home_score_ht, away_score_ht)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (league_id, home_team_id, away_team_id, raw.source_id, raw.kickoff_utc, raw.status,
                 raw.round, raw.stage, raw.home_score, raw.away_score, raw.home_score_ht, raw.away_score_ht),
            )
            return cur.fetchone()["id"], True

    def upsert_match_stats(self, match_id: int, team_id: int, raw: RawMatchStats) -> None:
        with self.cursor() as cur:
            cur.execute(
                """INSERT INTO match_stats (match_id, team_id, shots_total, shots_on_target,
                        shots_off_target, shots_blocked, goals, assists, xg, xga,
                        possession_pct, passes_completed, passes_attempted, pass_accuracy_pct,
                        corners, fouls, yellow_cards, red_cards)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (match_id, team_id) DO UPDATE SET
                        shots_total = EXCLUDED.shots_total,
                        shots_on_target = EXCLUDED.shots_on_target,
                        shots_off_target = EXCLUDED.shots_off_target,
                        shots_blocked = EXCLUDED.shots_blocked,
                        goals = EXCLUDED.goals,
                        assists = EXCLUDED.assists,
                        xg = EXCLUDED.xg,
                        xga = EXCLUDED.xga,
                        possession_pct = EXCLUDED.possession_pct,
                        passes_completed = EXCLUDED.passes_completed,
                        passes_attempted = EXCLUDED.passes_attempted,
                        pass_accuracy_pct = EXCLUDED.pass_accuracy_pct,
                        corners = EXCLUDED.corners,
                        fouls = EXCLUDED.fouls,
                        yellow_cards = EXCLUDED.yellow_cards,
                        red_cards = EXCLUDED.red_cards""",
                (match_id, team_id, raw.shots_total, raw.shots_on_target, raw.shots_off_target,
                 raw.shots_blocked, raw.goals, raw.assists, raw.xg, raw.xga, raw.possession_pct,
                 raw.passes_completed, raw.passes_attempted, raw.pass_accuracy_pct, raw.corners,
                 raw.fouls, raw.yellow_cards, raw.red_cards),
            )

    def finished_matches_for_league(self, league_id: int) -> list[dict]:
        with self.cursor() as cur:
            cur.execute(
                """SELECT m.id, ht.name AS home_team, at.name AS away_team,
                          m.home_score, m.away_score, m.kickoff_utc
                   FROM matches m
                   JOIN teams ht ON ht.id = m.home_team_id
                   JOIN teams at ON at.id = m.away_team_id
                   WHERE m.league_id = %s AND m.status = 'finished'
                         AND m.home_score IS NOT NULL AND m.away_score IS NOT NULL
                   ORDER BY m.kickoff_utc""",
                (league_id,),
            )
            return list(cur.fetchall())

    # ------------------------------------------------------------------
    # model params history
    # ------------------------------------------------------------------

    def save_model_params(self, league_id: int, team_name_to_id: dict[str, int], model, window_start: date,
                           window_end: date) -> None:
        with self.cursor() as cur:
            for team_name, params in model.team_params.items():
                team_id = team_name_to_id.get(team_name)
                if team_id is None:
                    continue
                cur.execute(
                    """INSERT INTO model_params_history (league_id, team_id, attack, defence,
                            home_advantage, rho, data_window_start, data_window_end, n_matches_used)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (league_id, team_id, params.attack, params.defence, model.home_advantage,
                     model.rho, window_start, window_end, model.n_matches_used),
                )

    # ------------------------------------------------------------------
    # sync_runs (logging/monitoreo)
    # ------------------------------------------------------------------

    def start_sync_run(self, source: str = "sofascore") -> int:
        with self.cursor() as cur:
            cur.execute("INSERT INTO sync_runs (source, status) VALUES (%s, 'running') RETURNING id", (source,))
            return cur.fetchone()["id"]

    def finish_sync_run(self, run_id: int, status: str, records_new: int, records_updated: int,
                         error_message: str | None = None) -> None:
        with self.cursor() as cur:
            cur.execute(
                """UPDATE sync_runs SET status=%s, records_new=%s, records_updated=%s,
                        error_message=%s, finished_at=now() WHERE id=%s""",
                (status, records_new, records_updated, error_message, run_id),
            )
