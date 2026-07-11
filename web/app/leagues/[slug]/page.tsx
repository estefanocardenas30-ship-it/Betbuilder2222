import Link from "next/link";
import { notFound } from "next/navigation";
import { query } from "@/lib/db";
import type { League, Team } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function LeaguePage({ params }: { params: { slug: string } }) {
  const leagues = await query<League>(`SELECT id, slug, name, country, competition_type, active FROM leagues WHERE slug = $1`, [
    params.slug,
  ]);
  const league = leagues[0];
  if (!league) notFound();

  const teams = await query<Team>(
    `SELECT DISTINCT t.id, t.name, t.short_name, t.country, t.logo_url
     FROM teams t
     JOIN matches m ON m.home_team_id = t.id OR m.away_team_id = t.id
     WHERE m.league_id = $1
     ORDER BY t.name`,
    [league.id]
  );

  return (
    <div>
      <p className="mb-1 text-sm text-neutral-500">
        <Link href="/">Competiciones</Link> / {league.name}
      </p>
      <h1 className="mb-4 text-xl font-semibold">{league.name}</h1>

      {teams.length === 0 ? (
        <p className="text-neutral-500">Todavia no hay equipos sincronizados para esta competencia.</p>
      ) : (
        <ul className="grid gap-2 sm:grid-cols-3">
          {teams.map((team) => (
            <li key={team.id}>
              <Link
                href={`/leagues/${league.slug}/teams/${team.id}`}
                className="block rounded border border-neutral-200 p-3 no-underline hover:border-neutral-400 dark:border-neutral-800 dark:hover:border-neutral-600"
              >
                {team.short_name || team.name}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
