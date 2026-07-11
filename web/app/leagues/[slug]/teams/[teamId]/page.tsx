import Link from "next/link";
import { notFound } from "next/navigation";
import { query } from "@/lib/db";
import type { League, MatchSummary, Team } from "@/lib/types";

export const dynamic = "force-dynamic";

function formatKickoff(iso: string): string {
  return new Date(iso).toLocaleString("es-CL", { dateStyle: "medium", timeStyle: "short" });
}

export default async function TeamPage({ params }: { params: { slug: string; teamId: string } }) {
  const teamId = Number(params.teamId);

  const leagues = await query<League>(`SELECT id, slug, name FROM leagues WHERE slug = $1`, [params.slug]);
  const league = leagues[0];
  if (!league || !Number.isInteger(teamId)) notFound();

  const teams = await query<Team>(`SELECT id, name, short_name, country, logo_url FROM teams WHERE id = $1`, [teamId]);
  const team = teams[0];
  if (!team) notFound();

  const matches = await query<MatchSummary>(
    `SELECT m.id, m.league_id, m.home_team_id, ht.name AS home_team_name,
            m.away_team_id, at.name AS away_team_name, m.kickoff_utc, m.status,
            m.round, m.stage, m.home_score, m.away_score
     FROM matches m
     JOIN teams ht ON ht.id = m.home_team_id
     JOIN teams at ON at.id = m.away_team_id
     WHERE m.league_id = $1 AND (m.home_team_id = $2 OR m.away_team_id = $2)
     ORDER BY m.kickoff_utc DESC
     LIMIT 40`,
    [league.id, teamId]
  );

  const upcoming = matches.filter((m) => m.status === "scheduled");
  const recent = matches.filter((m) => m.status === "finished");

  return (
    <div>
      <p className="mb-1 text-sm text-neutral-500">
        <Link href="/">Competiciones</Link> / <Link href={`/leagues/${league.slug}`}>{league.name}</Link> / {team.name}
      </p>
      <h1 className="mb-4 text-xl font-semibold">{team.name}</h1>

      <section className="mb-6">
        <h2 className="mb-2 text-sm font-medium uppercase text-neutral-500">Proximos partidos</h2>
        <MatchList matches={upcoming} leagueSlug={league.slug} teamId={teamId} emptyLabel="Sin partidos programados." />
      </section>

      <section>
        <h2 className="mb-2 text-sm font-medium uppercase text-neutral-500">Resultados recientes</h2>
        <MatchList matches={recent} leagueSlug={league.slug} teamId={teamId} emptyLabel="Sin resultados recientes." />
      </section>
    </div>
  );
}

function MatchList({
  matches,
  emptyLabel,
}: {
  matches: MatchSummary[];
  leagueSlug: string;
  teamId: number;
  emptyLabel: string;
}) {
  if (matches.length === 0) return <p className="text-neutral-500">{emptyLabel}</p>;
  return (
    <ul className="divide-y divide-neutral-200 rounded border border-neutral-200 dark:divide-neutral-800 dark:border-neutral-800">
      {matches.map((m) => (
        <li key={m.id}>
          <Link href={`/matches/${m.id}`} className="flex items-center justify-between px-3 py-2 no-underline hover:bg-neutral-50 dark:hover:bg-neutral-900">
            <span>
              {m.home_team_name} vs {m.away_team_name}
            </span>
            <span className="text-sm text-neutral-500">
              {m.status === "finished" ? `${m.home_score} - ${m.away_score}` : formatKickoff(m.kickoff_utc)}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
