"""Cliente para los endpoints publicos de la API interna de Sofascore.

Antes de usar este cliente en produccion (cron real), confirma que el
`robots.txt` y los Terminos de Servicio vigentes de sofascore.com no
prohiban el consumo automatizado de `api.sofascore.com`. Este cliente:

  - Solo lee endpoints publicos (sin login, sin credenciales).
  - Respeta un intervalo minimo entre requests (rate limiting propio).
  - Usa un User-Agent identificable en vez de simular un navegador.
  - Reintenta con backoff exponencial ante 429/5xx, y se rinde (en vez de
    insistir indefinidamente) para no presionar el servidor si algo esta
    mal de forma persistente.
  - No intenta eludir Cloudflare, captchas ni ninguna otra proteccion: si
    el sitio empieza a bloquear este trafico, la respuesta correcta es
    dejar de operar el conector, no evadir el bloqueo.

Los paths de endpoints (`/event/{id}`, `/team/{id}/players`, etc.) siguen
el patron documentado informalmente por la comunidad de analitica
deportiva de codigo abierto para la API v1 de Sofascore. Sofascore puede
cambiar su esquema sin aviso — `sync.py` valida la forma de la respuesta
(`validation.py`) antes de aceptarla, y registra el fallo en `sync_runs`
en vez de fallar silenciosamente.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

import requests

from data_access_layer import DataSource, RawMatch, RawMatchStats, RawPlayer, RawTeam
import config

logger = logging.getLogger("data_sync.sofascore")


class SofascoreAPIError(Exception):
    """Error irrecuperable al consultar la API de Sofascore (tras agotar reintentos)."""


class _RateLimiter:
    """Garantiza un intervalo minimo entre requests consecutivos."""

    def __init__(self, min_interval_seconds: float) -> None:
        self._min_interval = min_interval_seconds
        self._last_request_ts: float | None = None

    def wait(self) -> None:
        if self._last_request_ts is not None:
            elapsed = time.monotonic() - self._last_request_ts
            remaining = self._min_interval - elapsed
            if remaining > 0:
                time.sleep(remaining)
        self._last_request_ts = time.monotonic()


class SofascoreClient(DataSource):
    def __init__(
        self,
        base_url: str = config.SOFASCORE_BASE_URL,
        min_interval_seconds: float = config.REQUEST_MIN_INTERVAL_SECONDS,
        max_retries: int = config.MAX_RETRIES,
        session: requests.Session | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._rate_limiter = _RateLimiter(min_interval_seconds)
        self._max_retries = max_retries
        self._session = session or requests.Session()
        self._session.headers.update({"User-Agent": config.USER_AGENT, "Accept": "application/json"})

    def _get(self, path: str, params: dict | None = None) -> dict:
        url = f"{self._base_url}{path}"
        last_error: Exception | None = None

        for attempt in range(1, self._max_retries + 1):
            self._rate_limiter.wait()
            try:
                response = self._session.get(url, params=params, timeout=config.REQUEST_TIMEOUT_SECONDS)
            except requests.RequestException as exc:
                last_error = exc
                logger.warning("Error de red en %s (intento %d/%d): %s", url, attempt, self._max_retries, exc)
                self._sleep_backoff(attempt)
                continue

            if response.status_code == 200:
                try:
                    return response.json()
                except ValueError as exc:
                    raise SofascoreAPIError(f"Respuesta no-JSON de {url}: {exc}") from exc

            if response.status_code == 404:
                raise SofascoreAPIError(f"404 Not Found: {url}")

            if response.status_code == 429 or response.status_code >= 500:
                last_error = SofascoreAPIError(f"HTTP {response.status_code} en {url}")
                logger.warning(
                    "HTTP %d en %s (intento %d/%d), aplicando backoff",
                    response.status_code,
                    url,
                    attempt,
                    self._max_retries,
                )
                self._sleep_backoff(attempt)
                continue

            raise SofascoreAPIError(f"HTTP {response.status_code} inesperado en {url}: {response.text[:300]}")

        raise SofascoreAPIError(f"Se agotaron los reintentos ({self._max_retries}) para {url}") from last_error

    def _sleep_backoff(self, attempt: int) -> None:
        time.sleep(config.BACKOFF_BASE_SECONDS**attempt)

    # ------------------------------------------------------------------
    # DataSource
    # ------------------------------------------------------------------

    def fetch_teams(self, tournament_id: int, season_id: int) -> list[RawTeam]:
        data = self._get(f"/unique-tournament/{tournament_id}/season/{season_id}/standings/total")
        teams: dict[str, RawTeam] = {}
        for group in data.get("standings", []):
            for row in group.get("rows", []):
                t = row.get("team", {})
                tid = str(t.get("id"))
                if tid in teams:
                    continue
                teams[tid] = RawTeam(
                    source_id=tid,
                    name=t.get("name", ""),
                    short_name=t.get("shortName"),
                    country=(t.get("country") or {}).get("name"),
                    logo_url=f"{self._base_url}/team/{tid}/image" if tid else None,
                )
        return list(teams.values())

    def fetch_matches(self, tournament_id: int, season_id: int) -> list[RawMatch]:
        matches: list[RawMatch] = []
        for kind in ("last", "next"):
            page = 0
            while True:
                try:
                    data = self._get(
                        f"/unique-tournament/{tournament_id}/season/{season_id}/events/{kind}/{page}"
                    )
                except SofascoreAPIError:
                    break
                events = data.get("events", [])
                if not events:
                    break
                for e in events:
                    matches.append(self._parse_event(e))
                if not data.get("hasNextPage", False):
                    break
                page += 1
        return matches

    def _parse_event(self, e: dict) -> RawMatch:
        status_code = (e.get("status") or {}).get("type", "")
        status_map = {
            "notstarted": "scheduled",
            "inprogress": "live",
            "finished": "finished",
            "postponed": "postponed",
            "canceled": "cancelled",
        }
        home_score = ((e.get("homeScore") or {}).get("current"))
        away_score = ((e.get("awayScore") or {}).get("current"))
        home_score_ht = ((e.get("homeScore") or {}).get("period1"))
        away_score_ht = ((e.get("awayScore") or {}).get("period1"))

        return RawMatch(
            source_id=str(e.get("id")),
            home_team_source_id=str((e.get("homeTeam") or {}).get("id")),
            away_team_source_id=str((e.get("awayTeam") or {}).get("id")),
            kickoff_utc=datetime.fromtimestamp(e.get("startTimestamp", 0), tz=timezone.utc),
            status=status_map.get(status_code, "scheduled"),
            round=str((e.get("roundInfo") or {}).get("round")) if e.get("roundInfo") else None,
            stage=(e.get("tournament") or {}).get("uniqueTournament", {}).get("name") if e.get("groupName") else None,
            home_score=home_score,
            away_score=away_score,
            home_score_ht=home_score_ht,
            away_score_ht=away_score_ht,
        )

    def fetch_match_stats(self, match_source_id: str) -> list[RawMatchStats]:
        try:
            data = self._get(f"/event/{match_source_id}/statistics")
        except SofascoreAPIError:
            logger.info("Sin estadisticas disponibles para el partido %s", match_source_id)
            return []

        stats_by_team: dict[str, dict] = {"home": {}, "away": {}}
        for period in data.get("statistics", []):
            if period.get("period") != "ALL":
                continue
            for group in period.get("groups", []):
                for item in group.get("statisticsItems", []):
                    key = item.get("key")
                    stats_by_team["home"][key] = item.get("homeValue")
                    stats_by_team["away"][key] = item.get("awayValue")

        # Los ids de equipo reales se resuelven en sync.py cruzando con
        # el evento; aqui homeTeamId/awayTeamId se completan externamente.
        results = []
        for side in ("home", "away"):
            s = stats_by_team[side]
            results.append(
                RawMatchStats(
                    match_source_id=match_source_id,
                    team_source_id=side,  # placeholder, resuelto por el caller
                    shots_total=s.get("totalShotsOnGoal") or s.get("shotsTotal"),
                    shots_on_target=s.get("shotsOnGoal") or s.get("onTargetScoringAttempt"),
                    shots_off_target=s.get("shotsOffGoal") or s.get("shotOffTarget"),
                    shots_blocked=s.get("blockedScoringAttempt"),
                    goals=s.get("goals"),
                    assists=s.get("assists"),
                    xg=_to_float(s.get("expectedGoals")),
                    xga=None,
                    possession_pct=_to_float(s.get("ballPossession")),
                    passes_completed=s.get("accuratePasses"),
                    passes_attempted=s.get("totalPasses"),
                    pass_accuracy_pct=_to_float(s.get("passAccuracy") or s.get("accuratePassesPercentage")),
                    corners=s.get("cornerKicks"),
                    fouls=s.get("fouls"),
                    yellow_cards=s.get("yellowCards"),
                    red_cards=s.get("redCards"),
                )
            )
        return results

    def fetch_squad(self, team_source_id: str) -> list[RawPlayer]:
        data = self._get(f"/team/{team_source_id}/players")
        players = []
        for p in data.get("players", []):
            player = p.get("player", {})
            players.append(
                RawPlayer(
                    source_id=str(player.get("id")),
                    name=player.get("name", ""),
                    team_source_id=team_source_id,
                    position=player.get("position"),
                    birth_date=None,
                    photo_url=f"{self._base_url}/player/{player.get('id')}/image" if player.get("id") else None,
                )
            )
        return players

    def fetch_national_team_history(self, team_source_id: str, years: int = 3) -> list[RawMatch]:
        matches: list[RawMatch] = []
        page = 0
        cutoff = datetime.now(tz=timezone.utc).timestamp() - years * 365 * 86400
        while True:
            try:
                data = self._get(f"/team/{team_source_id}/events/last/{page}")
            except SofascoreAPIError:
                break
            events = data.get("events", [])
            if not events:
                break
            stop = False
            for e in events:
                if e.get("startTimestamp", 0) < cutoff:
                    stop = True
                    continue
                matches.append(self._parse_event(e))
            if stop or not data.get("hasNextPage", False):
                break
            page += 1
        return matches


def _to_float(value) -> float | None:
    if value is None:
        return None
    if isinstance(value, str):
        value = value.replace("%", "").strip()
        if not value:
            return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
