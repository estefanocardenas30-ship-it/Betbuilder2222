"""Resolucion de entidades: matchea nombres de equipos/jugadores de
distintas fuentes (Sofascore, y a futuro Betano/FBref/API-Football) contra
el catalogo canonico en `teams`/`players`, usando alias exactos primero y
fuzzy matching (rapidfuzz) como respaldo.

Regla de decision (ver seccion 5 del prompt del proyecto):
  - score >= ALIAS_FUZZY_AUTO_ACCEPT_THRESHOLD: se acepta automaticamente
    y se guarda como alias `confirmed=True`.
  - ALIAS_FUZZY_SUGGEST_THRESHOLD <= score < AUTO_ACCEPT: se guarda como
    alias `confirmed=False` (pendiente de revision manual) y NO se usa
    todavia para vincular datos entrantes a ese equipo.
  - score < SUGGEST_THRESHOLD: se trata como equipo nuevo (candidato a
    crear), nunca se fuerza un match de baja confianza.
"""

from __future__ import annotations

from dataclasses import dataclass

from rapidfuzz import fuzz, process

import config


@dataclass(frozen=True)
class CanonicalEntity:
    id: int
    name: str
    aliases: tuple[str, ...] = ()

    def all_names(self) -> list[str]:
        return [self.name, *self.aliases]


@dataclass(frozen=True)
class ResolutionResult:
    matched_entity_id: int | None
    matched_name: str | None
    score: float
    status: str  # 'confirmed' | 'pending_review' | 'no_match'


_PREFIXES_TO_STRIP = ("cd ", "cf ", "csd ", "club ", "sc ", "fc ", "afc ", "cd. ")


def normalize(name: str) -> str:
    n = name.strip().lower()
    for prefix in _PREFIXES_TO_STRIP:
        if n.startswith(prefix):
            n = n[len(prefix) :]
    return " ".join(n.split())


def resolve(name: str, catalog: list[CanonicalEntity]) -> ResolutionResult:
    """Intenta resolver `name` (proveniente de una fuente externa) contra
    el catalogo canonico existente."""
    if not catalog:
        return ResolutionResult(None, None, 0.0, "no_match")

    normalized_target = normalize(name)

    # 1) match exacto normalizado contra nombre canonico o algun alias
    for entity in catalog:
        for candidate_name in entity.all_names():
            if normalize(candidate_name) == normalized_target:
                return ResolutionResult(entity.id, candidate_name, 100.0, "confirmed")

    # 2) fuzzy matching contra todos los (nombre-o-alias) del catalogo
    choices: dict[str, CanonicalEntity] = {}
    for entity in catalog:
        for candidate_name in entity.all_names():
            choices[candidate_name] = entity

    best = process.extractOne(name, list(choices.keys()), scorer=fuzz.WRatio)
    if best is None:
        return ResolutionResult(None, None, 0.0, "no_match")

    best_name, score, _ = best
    entity = choices[best_name]

    if score >= config.ALIAS_FUZZY_AUTO_ACCEPT_THRESHOLD:
        return ResolutionResult(entity.id, best_name, score, "confirmed")
    if score >= config.ALIAS_FUZZY_SUGGEST_THRESHOLD:
        return ResolutionResult(entity.id, best_name, score, "pending_review")
    return ResolutionResult(None, None, score, "no_match")
