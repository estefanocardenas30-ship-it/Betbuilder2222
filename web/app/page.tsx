import Link from "next/link";
import { query } from "@/lib/db";
import type { League } from "@/lib/types";

export const dynamic = "force-dynamic";

const TYPE_LABEL: Record<League["competition_type"], string> = {
  league: "Liga",
  cup: "Copa",
  worldcup: "Mundial",
};

export default async function HomePage() {
  const leagues = await query<League>(
    `SELECT id, slug, name, country, competition_type, active
     FROM leagues WHERE active = true ORDER BY name`
  );

  return (
    <div>
      <h1 className="mb-4 text-xl font-semibold">Competiciones</h1>
      {leagues.length === 0 ? (
        <p className="text-neutral-500">
          Todavia no hay ligas cargadas. Corre <code>data-sync/sync.py</code> primero.
        </p>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2">
          {leagues.map((league) => (
            <li key={league.id}>
              <Link
                href={`/leagues/${league.slug}`}
                className="block rounded border border-neutral-200 p-4 no-underline hover:border-neutral-400 dark:border-neutral-800 dark:hover:border-neutral-600"
              >
                <div className="font-medium">{league.name}</div>
                <div className="text-sm text-neutral-500">
                  {TYPE_LABEL[league.competition_type]}
                  {league.country ? ` · ${league.country}` : ""}
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
