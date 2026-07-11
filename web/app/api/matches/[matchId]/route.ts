import { NextResponse } from "next/server";
import { query } from "@/lib/db";
import { matchProbabilities, scoreMatrix } from "@/lib/dixonColes";
import type { MatchSummary, ModelParamsRow } from "@/lib/types";

export const dynamic = "force-dynamic";

async function latestParamsForTeam(leagueId: number, teamId: number): Promise<ModelParamsRow | null> {
  const rows = await query<ModelParamsRow>(
    `SELECT mph.team_id, t.name AS team_name, mph.attack, mph.defence,
            mph.home_advantage, mph.rho, mph.calibrated_at, mph.n_matches_used
     FROM model_params_history mph
     JOIN teams t ON t.id = mph.team_id
     WHERE mph.league_id = $1 AND mph.team_id = $2
     ORDER BY mph.calibrated_at DESC
     LIMIT 1`,
    [leagueId, teamId]
  );
  return rows[0] ?? null;
}

export async function GET(_request: Request, { params }: { params: { matchId: string } }) {
  const matchId = Number(params.matchId);
  if (!Number.isInteger(matchId)) {
    return NextResponse.json({ error: "matchId invalido" }, { status: 400 });
  }

  const matches = await query<MatchSummary>(
    `SELECT m.id, m.league_id, m.home_team_id, ht.name AS home_team_name,
            m.away_team_id, at.name AS away_team_name, m.kickoff_utc, m.status,
            m.round, m.stage, m.home_score, m.away_score
     FROM matches m
     JOIN teams ht ON ht.id = m.home_team_id
     JOIN teams at ON at.id = m.away_team_id
     WHERE m.id = $1`,
    [matchId]
  );
  const match = matches[0];
  if (!match) {
    return NextResponse.json({ error: "Partido no encontrado" }, { status: 404 });
  }

  const [homeParams, awayParams] = await Promise.all([
    latestParamsForTeam(match.league_id, match.home_team_id),
    latestParamsForTeam(match.league_id, match.away_team_id),
  ]);

  if (!homeParams || !awayParams) {
    return NextResponse.json({
      match,
      model: null,
      message:
        "Todavia no hay parametros del modelo calibrados para uno o ambos equipos " +
        "(el job de data-sync recalibra tras cada corrida, una vez que haya suficiente historial).",
    });
  }

  // Se usa el minimo entre ambos equipos como el "tamano de muestra" que
  // respalda esta prediccion especifica (ver seccion 3 del proyecto:
  // el EV siempre debe mostrarse junto a su nivel de confianza).
  const confidenceNMatches = Math.min(homeParams.n_matches_used, awayParams.n_matches_used);

  const matrix = scoreMatrix(homeParams, awayParams, homeParams.home_advantage, homeParams.rho);
  const probabilities = matchProbabilities(matrix);

  return NextResponse.json({
    match,
    model: {
      probabilities,
      confidence_n_matches: confidenceNMatches,
      home_calibrated_at: homeParams.calibrated_at,
      away_calibrated_at: awayParams.calibrated_at,
    },
  });
}
