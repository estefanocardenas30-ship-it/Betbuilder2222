import { NextResponse } from "next/server";
import { query } from "@/lib/db";
import type { MatchSummary } from "@/lib/types";

export const dynamic = "force-dynamic";

export async function GET(_request: Request, { params }: { params: { teamId: string } }) {
  const teamId = Number(params.teamId);
  if (!Number.isInteger(teamId)) {
    return NextResponse.json({ error: "teamId invalido" }, { status: 400 });
  }

  const matches = await query<MatchSummary>(
    `SELECT m.id, m.league_id, m.home_team_id, ht.name AS home_team_name,
            m.away_team_id, at.name AS away_team_name, m.kickoff_utc, m.status,
            m.round, m.stage, m.home_score, m.away_score
     FROM matches m
     JOIN teams ht ON ht.id = m.home_team_id
     JOIN teams at ON at.id = m.away_team_id
     WHERE m.home_team_id = $1 OR m.away_team_id = $1
     ORDER BY m.kickoff_utc DESC
     LIMIT 40`,
    [teamId]
  );
  return NextResponse.json(matches);
}
