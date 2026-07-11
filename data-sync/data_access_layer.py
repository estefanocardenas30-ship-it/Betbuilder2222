"""Capa de abstraccion de datos (DAL).

`sync.py` y `engine/` solo deben depender de estas interfaces, nunca de
`sources.sofascore_client` directamente. Si Sofascore bloquea el acceso o
se agrega otra fuente (FBref, Understat, API-Football), basta con escribir
una nueva clase que implemente `DataSource` y cambiar una linea en
`sync.py` — el resto del pipeline (resolucion de entidades, escritura en
DB, recalibracion del modelo) no cambia.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class RawTeam:
    source_id: str
    name: str
    short_name: str | None
    country: str | None
    logo_url: str | None


@dataclass(frozen=True)
class RawPlayer:
    source_id: str
    name: str
    team_source_id: str
    position: str | None
    birth_date: str | None
    photo_url: str | None


@dataclass(frozen=True)
class RawMatch:
    source_id: str
    home_team_source_id: str
    away_team_source_id: str
    kickoff_utc: datetime
    status: str  # 'scheduled' | 'live' | 'finished' | 'postponed' | 'cancelled'
    round: str | None
    stage: str | None
    home_score: int | None
    away_score: int | None
    home_score_ht: int | None
    away_score_ht: int | None


@dataclass(frozen=True)
class RawMatchStats:
    match_source_id: str
    team_source_id: str
    shots_total: int | None
    shots_on_target: int | None
    shots_off_target: int | None
    shots_blocked: int | None
    goals: int | None
    assists: int | None
    xg: float | None
    xga: float | None
    possession_pct: float | None
    passes_completed: int | None
    passes_attempted: int | None
    pass_accuracy_pct: float | None
    corners: int | None
    fouls: int | None
    yellow_cards: int | None
    red_cards: int | None


class DataSource(ABC):
    """Interfaz que toda fuente de datos de futbol debe implementar."""

    @abstractmethod
    def fetch_teams(self, tournament_id: int, season_id: int) -> list[RawTeam]:
        """Equipos participantes de una liga/temporada."""

    @abstractmethod
    def fetch_matches(self, tournament_id: int, season_id: int) -> list[RawMatch]:
        """Todos los partidos (jugados y programados) de la temporada."""

    @abstractmethod
    def fetch_match_stats(self, match_source_id: str) -> list[RawMatchStats]:
        """Estadisticas de equipo para un partido finalizado (2 filas: local/visita)."""

    @abstractmethod
    def fetch_squad(self, team_source_id: str) -> list[RawPlayer]:
        """Plantilla actual de un equipo."""

    @abstractmethod
    def fetch_national_team_history(self, team_source_id: str, years: int) -> list[RawMatch]:
        """Historial de partidos de una seleccion en los ultimos N anios
        (amistosos, eliminatorias, copas continentales), usado para
        calibrar el Mundial 2026 con muestra suficiente (ver seccion 3 del
        prompt del proyecto)."""
