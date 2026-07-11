/**
 * Puerto en TypeScript de la parte de PREDICCION del modelo Dixon-Coles
 * (engine/dixon_coles.py). La calibracion (MLE via scipy) solo corre en
 * Python dentro del job de GitHub Actions; el dashboard nunca reajusta el
 * modelo, solo lee los parametros ya calibrados (attack/defence/gamma/rho)
 * desde `model_params_history` y deriva probabilidades bajo demanda — por
 * eso este archivo no necesita scipy ni ninguna libreria de optimizacion.
 */

const MAX_GOALS_GRID = 10;

export interface TeamModelParams {
  attack: number;
  defence: number;
}

function poissonPmf(k: number, lambda: number): number {
  if (lambda <= 0) return k === 0 ? 1 : 0;
  let logPmf = k * Math.log(lambda) - lambda;
  for (let i = 2; i <= k; i++) logPmf -= Math.log(i);
  return Math.exp(logPmf);
}

function tau(x: number, y: number, lambda: number, mu: number, rho: number): number {
  if (x === 0 && y === 0) return 1 - lambda * mu * rho;
  if (x === 0 && y === 1) return 1 + lambda * rho;
  if (x === 1 && y === 0) return 1 + mu * rho;
  if (x === 1 && y === 1) return 1 - rho;
  return 1;
}

export function expectedGoals(
  home: TeamModelParams,
  away: TeamModelParams,
  homeAdvantage: number
): { lambda: number; mu: number } {
  const lambda = Math.exp(home.attack - away.defence + homeAdvantage);
  const mu = Math.exp(away.attack - home.defence);
  return { lambda, mu };
}

export function scoreMatrix(
  home: TeamModelParams,
  away: TeamModelParams,
  homeAdvantage: number,
  rho: number,
  maxGoals: number = MAX_GOALS_GRID
): number[][] {
  const { lambda, mu } = expectedGoals(home, away, homeAdvantage);

  const homeProbs = Array.from({ length: maxGoals + 1 }, (_, i) => poissonPmf(i, lambda));
  const awayProbs = Array.from({ length: maxGoals + 1 }, (_, j) => poissonPmf(j, mu));

  const matrix: number[][] = homeProbs.map((hp) => awayProbs.map((ap) => hp * ap));

  for (let i = 0; i < Math.min(2, maxGoals + 1); i++) {
    for (let j = 0; j < Math.min(2, maxGoals + 1); j++) {
      matrix[i][j] *= tau(i, j, lambda, mu, rho);
    }
  }

  let total = 0;
  for (const row of matrix) for (const v of row) total += v;
  for (let i = 0; i < matrix.length; i++) for (let j = 0; j < matrix[i].length; j++) matrix[i][j] /= total;

  return matrix;
}

export interface MatchProbabilities {
  oneXTwo: { home: number; draw: number; away: number };
  overUnder: Record<string, { over: number; under: number }>;
  btts: { yes: number; no: number };
}

export function matchProbabilities(matrix: number[][]): MatchProbabilities {
  const n = matrix.length;
  let pHome = 0;
  let pDraw = 0;
  let pAway = 0;
  const lines = [0.5, 1.5, 2.5, 3.5];
  const overByLine: Record<string, number> = {};
  for (const line of lines) overByLine[line.toString()] = 0;
  let bttsYes = 0;

  for (let i = 0; i < n; i++) {
    for (let j = 0; j < n; j++) {
      const p = matrix[i][j];
      if (i > j) pHome += p;
      else if (i === j) pDraw += p;
      else pAway += p;

      const totalGoals = i + j;
      for (const line of lines) {
        if (totalGoals > line) overByLine[line.toString()] += p;
      }
      if (i >= 1 && j >= 1) bttsYes += p;
    }
  }

  const overUnder: MatchProbabilities["overUnder"] = {};
  for (const line of lines) {
    const over = overByLine[line.toString()];
    overUnder[line.toString()] = { over, under: 1 - over };
  }

  return {
    oneXTwo: { home: pHome, draw: pDraw, away: pAway },
    overUnder,
    btts: { yes: bttsYes, no: 1 - bttsYes },
  };
}

/** Cuota justa = 1 / probabilidad. Sin margen aplicado. */
export function fairOdds(probability: number): number {
  if (probability <= 0) throw new Error("La probabilidad debe ser > 0");
  return 1 / probability;
}

/** EV = (probabilidad_modelo * cuota_mercado) - 1, retornado como fraccion. */
export function expectedValue(modelProbability: number, marketOdds: number): number {
  return modelProbability * marketOdds - 1;
}
