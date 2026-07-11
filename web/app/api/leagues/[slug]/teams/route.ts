import { NextResponse } from "next/server";
import { query } from "@/lib/db";
import type { Team } from "@/lib/types";

export const dynamic = "force-dynamic";

export async function GET(_request: Request, { params }: { params: { slug: string } }) {
  const teams = await query<Team>(
    `SELECT DISTINCT t.id, t.name, t.short_name, t.country, t.logo_url
     FROM teams t
     JOIN matches m ON m.home_team_id = t.id OR m.away_team_id = t.id
     JOIN leagues l ON l.id = m.league_id
     WHERE l.slug = $1
     ORDER BY t.name`,
    [params.slug]
  );
  return NextResponse.json(teams);
}
