import Link from "next/link";
import { notFound } from "next/navigation";
import { query } from "@/lib/db";
import { matchProbabilities, scoreMatrix } from "@/lib/dixonColes";
import type { ManualOddsEntry, MatchSummary, ModelParamsRow } from "@/lib/types";
import { OddsCalculator } from "@/app/matches/[matchId]/odds-calculator";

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

function formatKickoff(iso: string): string {
  return new Date(iso).toLocaleString("es-CL", { dateStyle: "full", timeStyle: "short" });
}

function pct(p: number): string {
  return `${(p * 100).toFixed(1)}%`;
}

export default async function MatchPage({ params }: { params: { matchId: string } }) {
  const matchId = Number(params.matchId);
  if (!Number.isInteger(matchId)) notFound();

  const matches = await query<MatchSummary & { league_slug: string; league_name: string }>(
    `SELECT m.id, m.league_id, l.slug AS league_slug, l.name AS league_name,
            m.home_team_id, ht.name AS home_team_name, m.away_team_id, at.name AS away_team_name,
            m.kickoff_utc, m.status, m.round, m.stage, m.home_score, m.away_score
     FROM matches m
     JOIN teams ht ON ht.id = m.home_team_id
     JOIN teams at ON at.id = m.away_team_id
     JOIN leagues l ON l.id = m.league_id
     WHERE m.id = $1`,
    [matchId]
  );
  const match = matches[0];
  if (!match) notFound();

  const [homeParams, awayParams] = await Promise.all([
    latestParamsForTeam(match.league_id, match.home_team_id),
    latestParamsForTeam(match.league_id, match.away_team_id),
  ]);

  const history = await query<ManualOddsEntry>(
    `SELECT id, match_id, market, selection, odds_value, model_probability, fair_odds, ev_pct,
            confidence_n_matches, entered_at, notes
     FROM manual_odds_log WHERE match_id = $1 ORDER BY entered_at DESC`,
    [matchId]
  );

  const model =
    homeParams && awayParams
      ? {
          probabilities: matchProbabilities(scoreMatrix(homeParams, awayParams, homeParams.home_advantage, homeParams.rho)),
          confidenceNMatches: Math.min(homeParams.n_matches_used, awayParams.n_matches_used),
        }
      : null;

  return (
    <div>
      <p className="mb-1 text-sm text-neutral-500">
        <Link href="/">Competiciones</Link> / <Link href={`/leagues/${match.league_slug}`}>{match.league_name}</Link>
      </p>
      <h1 className="mb-1 text-xl font-semibold">
        {match.home_team_name} vs {match.away_team_name}
      </h1>
      <p className="mb-6 text-sm text-neutral-500">
        {formatKickoff(match.kickoff_utc)}
        {match.round ? ` · Jornada ${match.round}` : ""}
        {match.status === "finished" ? ` · Resultado: ${match.home_score} - ${match.away_score}` : ""}
      </p>

      {!model ? (
        <p className="rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-800 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-200">
          Todavia no hay parametros del modelo calibrados para uno o ambos equipos. El job de
          data-sync recalibra automaticamente una vez que haya suficiente historial de partidos.
        </p>
      ) : (
        <>
          <section className="mb-6 grid gap-4 sm:grid-cols-3">
            <ProbabilityCard title="1X2">
              <Row label={match.home_team_name} value={model.probabilities.oneXTwo.home} />
              <Row label="Empate" value={model.probabilities.oneXTwo.draw} />
              <Row label={match.away_team_name} value={model.probabilities.oneXTwo.away} />
            </ProbabilityCard>

            <ProbabilityCard title="Over/Under goles">
              {Object.entries(model.probabilities.overUnder).map(([line, ou]) => (
                <Row key={line} label={`Over ${line}`} value={ou.over} />
              ))}
            </ProbabilityCard>

            <ProbabilityCard title="Ambos anotan (BTTS)">
              <Row label="Si" value={model.probabilities.btts.yes} />
              <Row label="No" value={model.probabilities.btts.no} />
            </ProbabilityCard>
          </section>

          <p className="mb-6 text-sm text-neutral-500">
            Confianza del calculo: modelo calibrado con {model.confidenceNMatches} partido(s) de
            historico para el equipo con menos muestra.{" "}
            {model.confidenceNMatches < 6 && (
              <span className="font-medium text-amber-600 dark:text-amber-400">
                Muestra baja — interpreta esta prediccion con cautela.
              </span>
            )}
          </p>

          <OddsCalculator
            matchId={matchId}
            homeTeamName={match.home_team_name}
            awayTeamName={match.away_team_name}
            probabilities={model.probabilities}
            confidenceNMatches={model.confidenceNMatches}
            initialHistory={history}
          />
        </>
      )}
    </div>
  );
}

function ProbabilityCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded border border-neutral-200 p-4 dark:border-neutral-800">
      <h3 className="mb-2 text-sm font-medium uppercase text-neutral-500">{title}</h3>
      <div className="space-y-1">{children}</div>
    </div>
  );
}

function Row({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex items-center justify-between text-sm">
      <span>{label}</span>
      <span className="font-mono">{pct(value)}</span>
    </div>
  );
}
