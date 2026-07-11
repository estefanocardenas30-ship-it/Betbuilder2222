import { NextResponse } from "next/server";
import { query } from "@/lib/db";
import { expectedValue, fairOdds, matchProbabilities, scoreMatrix } from "@/lib/dixonColes";
import { extractProbability } from "@/lib/markets";
import type { ManualOddsEntry, MatchSummary, ModelParamsRow, Selection } from "@/lib/types";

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
  const entries = await query<ManualOddsEntry>(
    `SELECT id, match_id, market, selection, odds_value, model_probability,
            fair_odds, ev_pct, confidence_n_matches, entered_at, notes
     FROM manual_odds_log WHERE match_id = $1 ORDER BY entered_at DESC`,
    [matchId]
  );
  return NextResponse.json(entries);
}

interface PostBody {
  market: string;
  selection: Selection;
  odds_value: number;
  notes?: string;
}

export async function POST(request: Request, { params }: { params: { matchId: string } }) {
  const matchId = Number(params.matchId);
  if (!Number.isInteger(matchId)) {
    return NextResponse.json({ error: "matchId invalido" }, { status: 400 });
  }

  let body: PostBody;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "JSON invalido" }, { status: 400 });
  }

  if (!body.market || !body.selection || typeof body.odds_value !== "number") {
    return NextResponse.json({ error: "Faltan campos: market, selection, odds_value" }, { status: 400 });
  }
  if (body.odds_value <= 1) {
    return NextResponse.json({ error: "odds_value debe ser > 1" }, { status: 400 });
  }

  const matches = await query<MatchSummary>(
    `SELECT m.id, m.league_id, m.home_team_id, m.away_team_id
     FROM matches m WHERE m.id = $1`,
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
    return NextResponse.json(
      { error: "El modelo aun no tiene parametros calibrados para este partido" },
      { status: 409 }
    );
  }

  const matrix = scoreMatrix(homeParams, awayParams, homeParams.home_advantage, homeParams.rho);
  const probabilities = matchProbabilities(matrix);

  let modelProbability: number;
  try {
    modelProbability = extractProbability(probabilities, body.market, body.selection);
  } catch (err) {
    return NextResponse.json({ error: (err as Error).message }, { status: 400 });
  }

  const fair = fairOdds(modelProbability);
  const ev = expectedValue(modelProbability, body.odds_value);
  const confidenceNMatches = Math.min(homeParams.n_matches_used, awayParams.n_matches_used);

  const inserted = await query<ManualOddsEntry>(
    `INSERT INTO manual_odds_log
        (match_id, market, selection, odds_value, model_probability, fair_odds, ev_pct, confidence_n_matches, notes)
     VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
     RETURNING id, match_id, market, selection, odds_value, model_probability, fair_odds, ev_pct,
               confidence_n_matches, entered_at, notes`,
    [matchId, body.market, body.selection, body.odds_value, modelProbability, fair, ev * 100, confidenceNMatches, body.notes ?? null]
  );

  return NextResponse.json(inserted[0], { status: 201 });
}
