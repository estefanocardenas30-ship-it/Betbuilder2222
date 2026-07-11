"""Validaciones de integridad de datos entrantes.

Corren antes de aceptar un lote de datos como fuente para recalibrar el
modelo (ver seccion 5 del prompt del proyecto: "tests de integridad de
datos"). Nunca lanzan excepciones para datos individuales invalidos —
devuelven la lista de problemas encontrados para que `sync.py` decida
(descartar el registro, marcar el sync_run como `partial`, etc.), de modo
que un solo partido con datos corruptos no tumbe la corrida completa.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from data_access_layer import RawMatch, RawMatchStats

POSSESSION_TOLERANCE_PCT = 3.0
MAX_REASONABLE_KICKOFF_SKEW_DAYS = 400  # partidos programados muy lejos en el futuro son sospechosos


def validate_match(match: RawMatch) -> list[str]:
    issues: list[str] = []

    if match.home_team_source_id == match.away_team_source_id:
        issues.append(f"partido {match.source_id}: home y away son el mismo equipo")

    if match.status == "finished":
        if match.home_score is None or match.away_score is None:
            issues.append(f"partido {match.source_id}: status=finished pero falta el marcador")
        else:
            if match.home_score < 0 or match.away_score < 0:
                issues.append(f"partido {match.source_id}: goles negativos")
            if match.home_score_ht is not None and match.home_score_ht > match.home_score:
                issues.append(f"partido {match.source_id}: goles al entretiempo (local) > goles finales")
            if match.away_score_ht is not None and match.away_score_ht > match.away_score:
                issues.append(f"partido {match.source_id}: goles al entretiempo (visita) > goles finales")

    now = datetime.now(tz=timezone.utc)
    if match.kickoff_utc > now + timedelta(days=MAX_REASONABLE_KICKOFF_SKEW_DAYS):
        issues.append(f"partido {match.source_id}: kickoff programado sospechosamente lejos en el futuro")

    return issues


def validate_match_stats_pair(home: RawMatchStats, away: RawMatchStats) -> list[str]:
    issues: list[str] = []

    for stats, side in ((home, "local"), (away, "visita")):
        for field_name in ("shots_total", "shots_on_target", "corners", "fouls"):
            value = getattr(stats, field_name)
            if value is not None and value < 0:
                issues.append(f"partido {stats.match_source_id} ({side}): {field_name} negativo ({value})")

    if home.possession_pct is not None and away.possession_pct is not None:
        total = home.possession_pct + away.possession_pct
        if abs(total - 100.0) > POSSESSION_TOLERANCE_PCT:
            issues.append(
                f"partido {home.match_source_id}: posesion local+visita = {total:.1f}% "
                f"(fuera de tolerancia +/-{POSSESSION_TOLERANCE_PCT}%)"
            )

    return issues
