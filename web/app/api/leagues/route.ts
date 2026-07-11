import { NextResponse } from "next/server";
import { query } from "@/lib/db";
import type { League } from "@/lib/types";

export const dynamic = "force-dynamic";

export async function GET() {
  const leagues = await query<League>(
    `SELECT id, slug, name, country, competition_type, active
     FROM leagues WHERE active = true ORDER BY name`
  );
  return NextResponse.json(leagues);
}
