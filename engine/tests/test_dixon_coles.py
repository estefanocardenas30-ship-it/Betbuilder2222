"""Tests unitarios para engine/dixon_coles.py.

Cubren: la formula de correccion tau contra el paper original, que las
probabilidades derivadas sumen 1, que el modelo recupere una ventaja de
local y una jerarquia de equipos razonable desde datos sinteticos con
estructura conocida, el decaimiento temporal, y el calculo de EV/cuota
justa/combinadas correlacionadas.
"""

from datetime import date, timedelta

import numpy as np
import pytest

from engine.dixon_coles import (
    DixonColesModel,
    MatchResult,
    _tau,
    expected_value,
    fair_odds,
)


# ----------------------------------------------------------------------
# MatchResult validation
# ----------------------------------------------------------------------


def test_match_result_rejects_negative_goals():
    with pytest.raises(ValueError):
        MatchResult("A", "B", -1, 0, date(2024, 1, 1))


def test_match_result_rejects_same_team():
    with pytest.raises(ValueError):
        MatchResult("A", "A", 1, 0, date(2024, 1, 1))


# ----------------------------------------------------------------------
# tau() contra la formula del paper (Dixon & Coles 1997, ec. 4)
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "x,y,lam,mu,rho,expected",
    [
        (0, 0, 1.5, 1.2, 0.1, 1.0 - 1.5 * 1.2 * 0.1),
        (0, 1, 1.5, 1.2, 0.1, 1.0 + 1.5 * 0.1),
        (1, 0, 1.5, 1.2, 0.1, 1.0 + 1.2 * 0.1),
        (1, 1, 1.5, 1.2, 0.1, 1.0 - 0.1),
        (2, 2, 1.5, 1.2, 0.1, 1.0),  # fuera del rango corregido -> sin cambio
        (0, 2, 1.5, 1.2, 0.1, 1.0),
    ],
)
def test_tau_matches_paper_formula(x, y, lam, mu, rho, expected):
    assert _tau(x, y, lam, mu, rho) == pytest.approx(expected)


def test_tau_zero_rho_is_neutral():
    """Con rho=0 el modelo colapsa a Poisson independiente (tau siempre 1)."""
    for x, y in [(0, 0), (0, 1), (1, 0), (1, 1), (3, 2)]:
        assert _tau(x, y, 1.4, 1.1, 0.0) == pytest.approx(1.0)


# ----------------------------------------------------------------------
# Cuota justa y EV
# ----------------------------------------------------------------------


def test_fair_odds_is_inverse_of_probability():
    assert fair_odds(0.5) == pytest.approx(2.0)
    assert fair_odds(0.25) == pytest.approx(4.0)


def test_fair_odds_rejects_non_positive_probability():
    with pytest.raises(ValueError):
        fair_odds(0.0)


def test_expected_value_formula():
    # EV = prob_modelo * cuota_mercado - 1
    assert expected_value(0.5, 2.2) == pytest.approx(0.5 * 2.2 - 1)
    assert expected_value(0.4, 2.0) == pytest.approx(-0.2)
    assert expected_value(0.6, 2.0) == pytest.approx(0.2)


# ----------------------------------------------------------------------
# Datos sinteticos con estructura conocida
# ----------------------------------------------------------------------


def _round_robin_matches(
    teams: list[str],
    true_attack: dict[str, float],
    true_defence: dict[str, float],
    home_adv: float,
    n_rounds: int,
    start_date: date,
    rng: np.random.Generator,
) -> list[MatchResult]:
    """Genera partidos Poisson (sin correlacion tau) desde parametros verdaderos."""
    matches = []
    current_date = start_date
    for r in range(n_rounds):
        for i, home in enumerate(teams):
            for away in teams:
                if home == away:
                    continue
                lam = np.exp(true_attack[home] - true_defence[away] + home_adv)
                mu = np.exp(true_attack[away] - true_defence[home])
                hg = rng.poisson(lam)
                ag = rng.poisson(mu)
                matches.append(MatchResult(home, away, int(hg), int(ag), current_date))
        current_date += timedelta(days=7)
    return matches


@pytest.fixture(scope="module")
def synthetic_league():
    rng = np.random.default_rng(42)
    teams = ["Alpha", "Bravo", "Charlie", "Delta"]
    true_attack = {"Alpha": 0.6, "Bravo": 0.3, "Charlie": 0.0, "Delta": -0.3}
    true_defence = {"Alpha": 0.3, "Bravo": 0.1, "Charlie": 0.0, "Delta": -0.2}
    home_adv = 0.25
    matches = _round_robin_matches(
        teams, true_attack, true_defence, home_adv, n_rounds=12, start_date=date(2023, 1, 1), rng=rng
    )
    model = DixonColesModel.fit(matches, xi=0.0005)
    return model, true_attack


def test_model_recovers_relative_attack_ordering(synthetic_league):
    """El equipo mas ofensivo en los datos verdaderos debe quedar con mayor
    'attack' relativo en el modelo ajustado (orden, no valor exacto)."""
    model, true_attack = synthetic_league
    fitted_order = sorted(model.team_params, key=lambda t: model.team_params[t].attack, reverse=True)
    true_order = sorted(true_attack, key=lambda t: true_attack[t], reverse=True)
    assert fitted_order == true_order


def test_model_recovers_positive_home_advantage(synthetic_league):
    model, _ = synthetic_league
    assert model.home_advantage > 0


def test_1x2_probabilities_sum_to_one(synthetic_league):
    model, _ = synthetic_league
    probs = model.match_probabilities("Alpha", "Delta")
    total = sum(probs["1x2"].values())
    assert total == pytest.approx(1.0, abs=1e-6)


def test_over_under_probabilities_sum_to_one(synthetic_league):
    model, _ = synthetic_league
    probs = model.match_probabilities("Alpha", "Delta")
    for line, ou in probs["over_under"].items():
        assert ou["over"] + ou["under"] == pytest.approx(1.0, abs=1e-6)


def test_btts_probabilities_sum_to_one(synthetic_league):
    model, _ = synthetic_league
    probs = model.match_probabilities("Alpha", "Delta")
    assert probs["btts"]["yes"] + probs["btts"]["no"] == pytest.approx(1.0, abs=1e-6)


def test_score_matrix_sums_to_one(synthetic_league):
    model, _ = synthetic_league
    matrix = model.score_matrix("Alpha", "Delta")
    assert matrix.sum() == pytest.approx(1.0, abs=1e-6)


def test_stronger_team_favored_over_weaker(synthetic_league):
    """Alpha (ataque alto) de local vs Delta (ataque bajo) de visita debiera
    tener P(home) claramente mayor que P(away)."""
    model, _ = synthetic_league
    probs = model.match_probabilities("Alpha", "Delta")
    assert probs["1x2"]["home"] > probs["1x2"]["away"]


def test_over_under_monotonic_in_line(synthetic_league):
    """A mayor linea de goles, mayor probabilidad de 'under' (monotonia)."""
    model, _ = synthetic_league
    probs = model.match_probabilities("Alpha", "Delta")
    lines = [0.5, 1.5, 2.5, 3.5]
    unders = [probs["over_under"][ln]["under"] for ln in lines]
    assert all(unders[i] <= unders[i + 1] for i in range(len(unders) - 1))


# ----------------------------------------------------------------------
# Combinadas correlacionadas
# ----------------------------------------------------------------------


def test_combo_probability_matches_manual_matrix_sum(synthetic_league):
    model, _ = synthetic_league
    matrix = model.score_matrix("Alpha", "Delta")

    def home_win(h, a):
        return h > a

    def over_1_5(h, a):
        return (h + a) > 1.5

    combo = model.combo_probability("Alpha", "Delta", [home_win, over_1_5])

    manual = 0.0
    for i in range(matrix.shape[0]):
        for j in range(matrix.shape[1]):
            if i > j and (i + j) > 1.5:
                manual += matrix[i, j]

    assert combo == pytest.approx(manual, abs=1e-9)


def test_combo_probability_not_naive_independent_product(synthetic_league):
    """La probabilidad conjunta correlacionada NO debe ser igual al producto
    naive de probabilidades marginales (eso es precisamente lo que Dixon-Coles
    corrige para eventos de bajo marcador)."""
    model, _ = synthetic_league
    probs = model.match_probabilities("Alpha", "Delta")
    p_home = probs["1x2"]["home"]
    p_over_1_5 = probs["over_under"][1.5]["over"]
    naive_product = p_home * p_over_1_5

    def home_win(h, a):
        return h > a

    def over_1_5(h, a):
        return (h + a) > 1.5

    combo = model.combo_probability("Alpha", "Delta", [home_win, over_1_5])

    # No exigimos una direccion especifica, solo que no coincidan (excepto
    # coincidencia de punto flotante extremadamente improbable).
    assert combo != pytest.approx(naive_product, rel=1e-3)


# ----------------------------------------------------------------------
# Decaimiento temporal (xi)
# ----------------------------------------------------------------------


def test_time_decay_prioritizes_recent_form():
    """Construye un historial donde un equipo era debil hace tiempo y fuerte
    recientemente (o viceversa). Un xi alto debe hacer que el modelo refleje
    la forma reciente; xi=0 (sin decaimiento) debe pesar todo el historial por
    igual y quedar mas cerca del promedio."""
    old_date = date(2020, 1, 1)
    recent_date = date(2024, 1, 1)

    matches = []
    # Historial antiguo: Zeta goleaba a Eta (Zeta muy fuerte)
    for _ in range(20):
        matches.append(MatchResult("Zeta", "Eta", 4, 0, old_date))
        matches.append(MatchResult("Eta", "Zeta", 0, 4, old_date))
    # Historial reciente: los roles se invirtieron (Eta ahora es el fuerte)
    for _ in range(6):
        matches.append(MatchResult("Zeta", "Eta", 0, 3, recent_date))
        matches.append(MatchResult("Eta", "Zeta", 3, 0, recent_date))

    model_no_decay = DixonColesModel.fit(matches, xi=0.0, fit_date=recent_date)
    model_high_decay = DixonColesModel.fit(matches, xi=0.02, fit_date=recent_date)

    # Sin decaimiento, el gran volumen de historial antiguo (40 partidos)
    # domina sobre el reciente (12 partidos): Zeta deberia seguir viendose
    # como el equipo mas ofensivo.
    assert model_no_decay.team_params["Zeta"].attack > model_no_decay.team_params["Eta"].attack

    # Con decaimiento fuerte, los partidos recientes (donde Eta domina)
    # deben pesar mucho mas y revertir la conclusion.
    assert model_high_decay.team_params["Eta"].attack > model_high_decay.team_params["Zeta"].attack


def test_fit_requires_at_least_one_match():
    with pytest.raises(ValueError):
        DixonColesModel.fit([])
