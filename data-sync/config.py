"""Configuracion de competencias y parametros del pipeline.

Los IDs de torneo/temporada de Sofascore se resuelven navegando
`https://www.sofascore.com/<competencia>` y leyendo el `uniqueTournament.id`
y `season.id` que expone la propia pagina (vienen embebidos en el JSON de
Next.js del sitio, sin necesidad de credenciales). Se listan aqui como
constantes para poder actualizarlos sin tocar el codigo del cliente.

IMPORTANTE: estos IDs deben confirmarse/actualizarse manualmente por
temporada; Sofascore no garantiza que se mantengan estables entre
temporadas o si reestructuran su catalogo.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class LeagueConfig:
    slug: str
    name: str
    country: str | None
    competition_type: str  # 'league' | 'cup' | 'worldcup'
    sofascore_tournament_id: int
    sofascore_season_id: int
    xi_decay: float  # tasa de decaimiento temporal para Dixon-Coles
    active_phase1: bool  # True si esta cubierta desde la Fase 1 (MVP)


# Fase 1 (MVP): Chile Primera Division + Mundial 2026.
# Fase 2: se habilitan Premier League y Libertadores (marcar active_phase1=True
# cuando corresponda, o simplemente remover el filtro en sync.py).
LEAGUES: list[LeagueConfig] = [
    LeagueConfig(
        slug="chile-primera",
        name="Liga de Primera de Chile",
        country="Chile",
        competition_type="league",
        sofascore_tournament_id=11653,
        sofascore_season_id=58766,
        xi_decay=0.0018,
        active_phase1=True,
    ),
    LeagueConfig(
        slug="wc2026",
        name="Copa Mundial de la FIFA 2026",
        country=None,
        competition_type="worldcup",
        sofascore_tournament_id=16,
        sofascore_season_id=77127,
        # Las selecciones juegan pocos partidos entre si: se calibra con
        # historial de selecciones de ~3 anios (amistosos, eliminatorias,
        # copas continentales), por eso un xi mucho mas bajo que en ligas
        # de clubes (los partidos "antiguos" siguen siendo informativos).
        xi_decay=0.0006,
        active_phase1=True,
    ),
    LeagueConfig(
        slug="epl",
        name="Premier League",
        country="Inglaterra",
        competition_type="league",
        sofascore_tournament_id=17,
        sofascore_season_id=61627,
        xi_decay=0.0018,
        active_phase1=False,
    ),
    LeagueConfig(
        slug="libertadores",
        name="CONMEBOL Copa Libertadores",
        country=None,
        competition_type="cup",
        sofascore_tournament_id=384,
        sofascore_season_id=61644,
        xi_decay=0.0012,
        active_phase1=False,
    ),
]


def active_leagues(phase1_only: bool = True) -> list[LeagueConfig]:
    if phase1_only:
        return [lg for lg in LEAGUES if lg.active_phase1]
    return list(LEAGUES)


# --- Conexion a la base de datos -------------------------------------------

DATABASE_URL = os.environ.get("DATABASE_URL", "")

# --- Rate limiting / red -----------------------------------------------------

SOFASCORE_BASE_URL = "https://api.sofascore.com/api/v1"
REQUEST_MIN_INTERVAL_SECONDS = float(os.environ.get("SOFASCORE_MIN_INTERVAL", "1.0"))
REQUEST_TIMEOUT_SECONDS = 15
MAX_RETRIES = 4
BACKOFF_BASE_SECONDS = 2.0
USER_AGENT = "Betbuilder2222-personal-stats-bot/1.0 (+uso personal, no comercial)"

# --- Resolucion de entidades --------------------------------------------------

ALIAS_FUZZY_AUTO_ACCEPT_THRESHOLD = 92  # >= esto se auto-confirma
ALIAS_FUZZY_SUGGEST_THRESHOLD = 75  # entre suggest y auto-accept -> queda pendiente de revision
