"""Modelo Dixon-Coles (1997) para fútbol.

Extiende el modelo de Poisson independiente con:
  - un parametro de ataque (attack) y defensa (defence) por equipo,
  - una ventaja de local global (home_advantage),
  - una correccion de correlacion tau(x, y, rho) para los marcadores
    bajos 0-0, 1-0, 0-1, 1-1 (Dixon & Coles, 1997, ec. 4-5),
  - decaimiento temporal exponencial (xi) para ponderar partidos
    recientes por sobre partidos antiguos en la verosimilitud.

Referencia: Dixon, M.J. and Coles, S.G. (1997), "Modelling Association
Football Scores and Inefficiencies in the Football Betting Market",
Applied Statistics, 46(2), 265-280.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from math import exp, factorial, log

import numpy as np
from scipy.optimize import minimize
from scipy.stats import poisson

MAX_GOALS_GRID = 10  # matriz de marcadores 0..10 x 0..10 para truncar la Poisson


@dataclass(frozen=True)
class MatchResult:
    """Un partido finalizado, insumo para calibrar el modelo."""

    home_team: str
    away_team: str
    home_goals: int
    away_goals: int
    match_date: date

    def __post_init__(self) -> None:
        if self.home_goals < 0 or self.away_goals < 0:
            raise ValueError("Los goles no pueden ser negativos")
        if self.home_team == self.away_team:
            raise ValueError("home_team y away_team no pueden ser el mismo equipo")


@dataclass
class TeamParams:
    attack: float
    defence: float


@dataclass
class DixonColesModel:
    """Modelo calibrado para una liga/competencia.

    Attributes:
        home_advantage: log del multiplicador de goles esperados por
            jugar de local (gamma en el paper; aqui en escala log para
            que la optimizacion sea sencilla e ilimitada).
        rho: parametro de correlacion de marcador bajo (tau).
        team_params: attack/defence por equipo, identificado fijando
            attack del primer equipo (en orden alfabetico) en 1.0.
        xi: tasa de decaimiento temporal usada en el ultimo fit().
        fit_date: fecha de referencia ("hoy") usada para pesar partidos.
        n_matches_used: tamaño de muestra total usado en el fit.
    """

    team_params: dict[str, TeamParams] = field(default_factory=dict)
    home_advantage: float = 0.0
    rho: float = 0.0
    xi: float = 0.0018
    fit_date: date | None = None
    n_matches_used: int = 0

    # ------------------------------------------------------------------
    # Calibracion (MLE)
    # ------------------------------------------------------------------

    @staticmethod
    def _time_weight(match_date: date, fit_date: date, xi: float) -> float:
        days = (fit_date - match_date).days
        days = max(days, 0)
        return exp(-xi * days)

    @classmethod
    def fit(
        cls,
        matches: list[MatchResult],
        xi: float = 0.0018,
        fit_date: date | None = None,
        priors: dict[str, TeamParams] | None = None,
        prior_weight: float = 0.0,
    ) -> "DixonColesModel":
        """Calibra attack/defence/home_advantage/rho via maxima verosimilitud.

        Args:
            matches: historial de partidos finalizados (idealmente
                ordenados y con >= 2 partidos por equipo; con menos,
                el resultado tiene alta varianza y se recomienda usar
                `priors` para regularizar).
            xi: tasa de decaimiento temporal (ver Dixon & Coles 1997,
                sec. 4). Valores tipicos 0.0005-0.005 para ligas de
                temporada regular; usar valores mas altos para
                selecciones (Mundial) donde los partidos recientes
                importan mucho mas que los de hace 4 años.
            fit_date: fecha de referencia para el decaimiento (por
                defecto, la fecha del partido mas reciente).
            priors: parametros previos (ej. promedio de la liga, o del
                equipo en una temporada anterior) usados para
                regularizar equipos con poca muestra (ver
                `prior_weight`).
            prior_weight: cuantos "partidos virtuales" pesa el prior
                por equipo. 0 desactiva la regularizacion bayesiana.
        """
        if not matches:
            raise ValueError("Se requiere al menos un partido para calibrar")

        teams = sorted({m.home_team for m in matches} | {m.away_team for m in matches})
        if len(teams) < 2:
            raise ValueError("Se requieren al menos 2 equipos distintos")

        reference_team = teams[0]
        other_teams = teams[1:]
        n = len(other_teams)

        if fit_date is None:
            fit_date = max(m.match_date for m in matches)

        weights = np.array([cls._time_weight(m.match_date, fit_date, xi) for m in matches])

        # vector de parametros: [attack(other_teams)*n, defence(all teams)*len(teams),
        #                        home_advantage, rho]
        # attack[reference_team] fijo en 0.0 (escala log) para identificabilidad.
        x0 = np.concatenate(
            [
                np.zeros(n),  # attack (log) de todos menos el de referencia
                np.zeros(len(teams)),  # defence (log) de todos los equipos
                np.array([0.2]),  # home_advantage inicial (log)
                np.array([0.0]),  # rho inicial
            ]
        )

        team_index = {t: i for i, t in enumerate(teams)}

        def unpack(x: np.ndarray) -> tuple[np.ndarray, np.ndarray, float, float]:
            attack_others = x[:n]
            attack = np.concatenate([[0.0], attack_others])  # log-scale, ref = 0
            defence = x[n : n + len(teams)]
            home_adv = x[n + len(teams)]
            rho = x[n + len(teams) + 1]
            return attack, defence, home_adv, rho

        def neg_log_likelihood(x: np.ndarray) -> float:
            attack, defence, home_adv, rho = unpack(x)
            total = 0.0
            for w, m in zip(weights, matches):
                i = team_index[m.home_team]
                j = team_index[m.away_team]
                lam = exp(attack[i] - defence[j] + home_adv)
                mu = exp(attack[j] - defence[i])
                tau_val = _tau(m.home_goals, m.away_goals, lam, mu, rho)
                if tau_val <= 0:
                    tau_val = 1e-10
                log_lik = (
                    log(tau_val)
                    + _log_poisson_pmf(m.home_goals, lam)
                    + _log_poisson_pmf(m.away_goals, mu)
                )
                total += w * log_lik

            if prior_weight > 0 and priors:
                for t, idx in team_index.items():
                    if t not in priors:
                        continue
                    p = priors[t]
                    total -= prior_weight * ((attack[idx] - p.attack) ** 2 + (defence[idx] - p.defence) ** 2)

            return -total

        result = minimize(neg_log_likelihood, x0, method="L-BFGS-B")
        attack, defence, home_adv, rho = unpack(result.x)

        team_params = {t: TeamParams(attack=float(attack[i]), defence=float(defence[i])) for t, i in team_index.items()}

        return cls(
            team_params=team_params,
            home_advantage=float(home_adv),
            rho=float(rho),
            xi=xi,
            fit_date=fit_date,
            n_matches_used=len(matches),
        )

    # ------------------------------------------------------------------
    # Prediccion
    # ------------------------------------------------------------------

    def expected_goals(self, home_team: str, away_team: str) -> tuple[float, float]:
        """Retorna (lambda_home, mu_away): goles esperados de cada equipo."""
        h = self.team_params[home_team]
        a = self.team_params[away_team]
        lam = exp(h.attack - a.defence + self.home_advantage)
        mu = exp(a.attack - h.defence)
        return lam, mu

    def score_matrix(self, home_team: str, away_team: str, max_goals: int = MAX_GOALS_GRID) -> np.ndarray:
        """Matriz P[i, j] = P(home marca i, away marca j), con correccion tau."""
        lam, mu = self.expected_goals(home_team, away_team)
        home_probs = np.array([poisson.pmf(i, lam) for i in range(max_goals + 1)])
        away_probs = np.array([poisson.pmf(j, mu) for j in range(max_goals + 1)])
        matrix = np.outer(home_probs, away_probs)

        for i in range(min(2, max_goals + 1)):
            for j in range(min(2, max_goals + 1)):
                matrix[i, j] *= _tau(i, j, lam, mu, self.rho)

        matrix = matrix / matrix.sum()  # renormalizar tras la correccion tau
        return matrix

    def match_probabilities(self, home_team: str, away_team: str) -> dict:
        """Deriva 1X2, Over/Under y BTTS de la matriz de marcadores."""
        matrix = self.score_matrix(home_team, away_team)
        n = matrix.shape[0]

        p_home = float(np.tril(matrix, -1).sum())
        p_draw = float(np.trace(matrix))
        p_away = float(np.triu(matrix, 1).sum())

        goals_grid = np.add.outer(np.arange(n), np.arange(n))
        over_under = {}
        for line in (0.5, 1.5, 2.5, 3.5):
            over = float(matrix[goals_grid > line].sum())
            over_under[line] = {"over": over, "under": 1.0 - over}

        btts_yes = float(matrix[1:, 1:].sum())

        return {
            "1x2": {"home": p_home, "draw": p_draw, "away": p_away},
            "over_under": over_under,
            "btts": {"yes": btts_yes, "no": 1.0 - btts_yes},
        }

    def combo_probability(self, home_team: str, away_team: str, conditions: list[callable]) -> float:
        """Probabilidad conjunta de multiples condiciones sobre el marcador exacto.

        Cada condicion es una funcion (home_goals, away_goals) -> bool.
        Suma las celdas de la matriz de marcadores que cumplen TODAS las
        condiciones simultaneamente, en vez de multiplicar probabilidades
        marginales como si los mercados fueran independientes (ver seccion
        4 del prompt del proyecto sobre combinadas correlacionadas).
        """
        matrix = self.score_matrix(home_team, away_team)
        total = 0.0
        for i in range(matrix.shape[0]):
            for j in range(matrix.shape[1]):
                if all(cond(i, j) for cond in conditions):
                    total += matrix[i, j]
        return total


def _tau(x: int, y: int, lam: float, mu: float, rho: float) -> float:
    """Correccion de Dixon-Coles para marcadores bajos (ec. 4 del paper)."""
    if x == 0 and y == 0:
        return 1.0 - lam * mu * rho
    if x == 0 and y == 1:
        return 1.0 + lam * rho
    if x == 1 and y == 0:
        return 1.0 + mu * rho
    if x == 1 and y == 1:
        return 1.0 - rho
    return 1.0


def _log_poisson_pmf(k: int, lam: float) -> float:
    if lam <= 0:
        lam = 1e-10
    return k * log(lam) - lam - _log_factorial(k)


def _log_factorial(k: int) -> float:
    return log(factorial(k))


def fair_odds(probability: float) -> float:
    """Cuota justa = 1 / probabilidad. Sin margen aplicado."""
    if probability <= 0:
        raise ValueError("La probabilidad debe ser > 0 para calcular una cuota")
    return 1.0 / probability


def expected_value(model_probability: float, market_odds: float) -> float:
    """EV = (probabilidad_modelo * cuota_mercado) - 1, como fraccion (no %)."""
    return model_probability * market_odds - 1.0
