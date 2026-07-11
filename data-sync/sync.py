#!/usr/bin/env python3
"""Orquestador del pipeline de datos. Este es el script invocado por el
cron de GitHub Actions (`.github/workflows/data-sync.yml`).

Uso:
    python data-sync/sync.py                  # solo ligas de Fase 1
    python data-sync/sync.py --all-phases      # incluye Fase 2 (EPL, Libertadores)
    python data-sync/sync.py --leagues chile-primera wc2026
    python data-sync/sync.py --dry-run         # no escribe en la DB, solo loguea

No lanza excepciones sin capturar hacia GitHub Actions salvo errores de
configuracion (DATABASE_URL faltante): un fallo en UNA liga se registra y
se continua con las demas, para que un problema puntual (ej. Sofascore
cambio el esquema de un endpoint) no deje sin actualizar competencias que
si funcionaron.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import config
from data_access_layer import RawMatch
from db import Repository
from sources.sofascore_client import SofascoreAPIError, SofascoreClient
from validation import validate_match, validate_match_stats_pair

from engine.dixon_coles import DixonColesModel, MatchResult

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("data_sync.sync")

MIN_MATCHES_TO_CALIBRATE = 20


def sync_league(client: SofascoreClient, repo: Repository, league_cfg: config.LeagueConfig) -> dict:
    """Sincroniza una competencia. Retorna un resumen de metricas."""
    summary = {"new": 0, "updated": 0, "skipped_invalid": 0, "errors": []}

    league_id = repo.get_or_create_league(
        slug=league_cfg.slug,
        name=league_cfg.name,
        country=league_cfg.country,
        competition_type=league_cfg.competition_type,
        tournament_id=league_cfg.sofascore_tournament_id,
        season_id=league_cfg.sofascore_season_id,
    )

    raw_teams = client.fetch_teams(league_cfg.sofascore_tournament_id, league_cfg.sofascore_season_id)
    team_id_by_source: dict[str, int] = {}
    for raw_team in raw_teams:
        team_id, created = repo.upsert_team(raw_team)
        team_id_by_source[raw_team.source_id] = team_id
        summary["new" if created else "updated"] += 1

    raw_matches = client.fetch_matches(league_cfg.sofascore_tournament_id, league_cfg.sofascore_season_id)
    for raw_match in raw_matches:
        issues = validate_match(raw_match)
        if issues:
            for issue in issues:
                logger.warning(issue)
            summary["skipped_invalid"] += 1
            summary["errors"].extend(issues)
            continue

        home_id = team_id_by_source.get(raw_match.home_team_source_id)
        away_id = team_id_by_source.get(raw_match.away_team_source_id)
        if home_id is None or away_id is None:
            logger.warning("partido %s referencia un equipo no listado en standings, se omite", raw_match.source_id)
            summary["skipped_invalid"] += 1
            continue

        match_id, created = repo.upsert_match(raw_match, league_id, home_id, away_id)
        summary["new" if created else "updated"] += 1

        if raw_match.status == "finished":
            try:
                stats_pair = client.fetch_match_stats(raw_match.source_id)
            except SofascoreAPIError as exc:
                logger.warning("no se pudieron obtener estadisticas de %s: %s", raw_match.source_id, exc)
                continue
            if len(stats_pair) != 2:
                continue
            home_stats, away_stats = stats_pair
            stat_issues = validate_match_stats_pair(home_stats, away_stats)
            if stat_issues:
                for issue in stat_issues:
                    logger.warning(issue)
                summary["errors"].extend(stat_issues)
                continue
            repo.upsert_match_stats(match_id, home_id, home_stats)
            repo.upsert_match_stats(match_id, away_id, away_stats)

    _recalibrate(repo, league_id, league_cfg, team_id_by_source)
    return summary


def _recalibrate(repo: Repository, league_id: int, league_cfg: config.LeagueConfig, team_id_by_source: dict[str, int]) -> None:
    rows = repo.finished_matches_for_league(league_id)
    if len(rows) < MIN_MATCHES_TO_CALIBRATE:
        logger.info(
            "liga %s: solo %d partidos finalizados (< %d), se omite recalibracion esta corrida",
            league_cfg.slug, len(rows), MIN_MATCHES_TO_CALIBRATE,
        )
        return

    matches = [
        MatchResult(
            home_team=r["home_team"],
            away_team=r["away_team"],
            home_goals=r["home_score"],
            away_goals=r["away_score"],
            match_date=r["kickoff_utc"].date(),
        )
        for r in rows
    ]

    model = DixonColesModel.fit(matches, xi=league_cfg.xi_decay)

    team_name_to_id = {}
    with repo.cursor() as cur:
        cur.execute("SELECT id, name FROM teams")
        for row in cur.fetchall():
            team_name_to_id[row["name"]] = row["id"]

    window_start = min(m.match_date for m in matches)
    window_end = max(m.match_date for m in matches)
    repo.save_model_params(league_id, team_name_to_id, model, window_start, window_end)
    logger.info(
        "liga %s: modelo recalibrado con %d partidos (ventana %s a %s), home_advantage=%.3f, rho=%.3f",
        league_cfg.slug, len(matches), window_start, window_end, model.home_advantage, model.rho,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all-phases", action="store_true", help="incluye ligas de Fase 2 (EPL, Libertadores)")
    parser.add_argument("--leagues", nargs="*", default=None, help="slugs especificos a sincronizar")
    parser.add_argument("--dry-run", action="store_true", help="no escribe en la base de datos")
    args = parser.parse_args()

    leagues = config.active_leagues(phase1_only=not args.all_phases)
    if args.leagues:
        leagues = [lg for lg in leagues if lg.slug in args.leagues]

    if not leagues:
        logger.error("no hay ligas para sincronizar con los filtros dados")
        return 1

    if args.dry_run:
        logger.info("dry-run: se listarian %d liga(s): %s", len(leagues), [lg.slug for lg in leagues])
        return 0

    client = SofascoreClient()
    repo = Repository()
    run_id = repo.start_sync_run()

    total_new = 0
    total_updated = 0
    all_errors: list[str] = []
    overall_status = "success"

    for league_cfg in leagues:
        logger.info("sincronizando %s ...", league_cfg.slug)
        try:
            summary = sync_league(client, repo, league_cfg)
            total_new += summary["new"]
            total_updated += summary["updated"]
            all_errors.extend(summary["errors"])
            if summary["errors"]:
                overall_status = "partial"
        except Exception as exc:  # noqa: BLE001 - se registra y se continua con las demas ligas
            logger.exception("fallo sincronizando %s", league_cfg.slug)
            all_errors.append(f"{league_cfg.slug}: {exc}")
            overall_status = "partial"

    repo.finish_sync_run(
        run_id,
        status=overall_status,
        records_new=total_new,
        records_updated=total_updated,
        error_message="; ".join(all_errors[:20]) if all_errors else None,
    )
    repo.close()

    logger.info("sync run #%d finalizado: status=%s new=%d updated=%d errores=%d",
                run_id, overall_status, total_new, total_updated, len(all_errors))
    return 0 if overall_status == "success" else 0  # partial no es fallo duro del job


if __name__ == "__main__":
    raise SystemExit(main())
