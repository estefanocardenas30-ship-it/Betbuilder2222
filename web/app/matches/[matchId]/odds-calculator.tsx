"use client";

import { useMemo, useState } from "react";
import { expectedValue, fairOdds, type MatchProbabilities } from "@/lib/dixonColes";
import { extractProbability } from "@/lib/markets";
import type { ManualOddsEntry, Selection } from "@/lib/types";

const MARKET_OPTIONS: { value: string; label: string; selections: { value: Selection; label: string }[] }[] = [
  {
    value: "1x2",
    label: "1X2",
    selections: [
      { value: "home", label: "Local" },
      { value: "draw", label: "Empate" },
      { value: "away", label: "Visita" },
    ],
  },
  {
    value: "ou_0_5",
    label: "Over/Under 0.5",
    selections: [
      { value: "over", label: "Over" },
      { value: "under", label: "Under" },
    ],
  },
  {
    value: "ou_1_5",
    label: "Over/Under 1.5",
    selections: [
      { value: "over", label: "Over" },
      { value: "under", label: "Under" },
    ],
  },
  {
    value: "ou_2_5",
    label: "Over/Under 2.5",
    selections: [
      { value: "over", label: "Over" },
      { value: "under", label: "Under" },
    ],
  },
  {
    value: "ou_3_5",
    label: "Over/Under 3.5",
    selections: [
      { value: "over", label: "Over" },
      { value: "under", label: "Under" },
    ],
  },
  {
    value: "btts",
    label: "Ambos anotan (BTTS)",
    selections: [
      { value: "yes", label: "Si" },
      { value: "no", label: "No" },
    ],
  },
];

function pct(p: number): string {
  return `${(p * 100).toFixed(1)}%`;
}

export function OddsCalculator({
  matchId,
  homeTeamName,
  awayTeamName,
  probabilities,
  confidenceNMatches,
  initialHistory,
}: {
  matchId: number;
  homeTeamName: string;
  awayTeamName: string;
  probabilities: MatchProbabilities;
  confidenceNMatches: number;
  initialHistory: ManualOddsEntry[];
}) {
  const [market, setMarket] = useState(MARKET_OPTIONS[0].value);
  const [selection, setSelection] = useState<Selection>("home");
  const [oddsInput, setOddsInput] = useState("");
  const [notes, setNotes] = useState("");
  const [history, setHistory] = useState(initialHistory);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const selections = MARKET_OPTIONS.find((m) => m.value === market)?.selections ?? [];

  const modelProbability = useMemo(() => {
    try {
      return extractProbability(probabilities, market, selection);
    } catch {
      return null;
    }
  }, [probabilities, market, selection]);

  const oddsValue = Number(oddsInput);
  const oddsValid = oddsInput !== "" && Number.isFinite(oddsValue) && oddsValue > 1;

  const preview =
    modelProbability !== null && oddsValid
      ? { fair: fairOdds(modelProbability), ev: expectedValue(modelProbability, oddsValue) }
      : null;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!oddsValid) {
      setError("Ingresa una cuota valida (> 1.00)");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const res = await fetch(`/api/matches/${matchId}/odds`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ market, selection, odds_value: oddsValue, notes: notes || undefined }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.error || `Error HTTP ${res.status}`);
      }
      const entry: ManualOddsEntry = await res.json();
      setHistory((prev) => [entry, ...prev]);
      setOddsInput("");
      setNotes("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section>
      <h2 className="mb-3 text-sm font-medium uppercase text-neutral-500">Cuota de Betano vs cuota justa</h2>

      <form onSubmit={handleSubmit} className="mb-4 flex flex-wrap items-end gap-3 rounded border border-neutral-200 p-4 dark:border-neutral-800">
        <label className="flex flex-col text-sm">
          Mercado
          <select
            value={market}
            onChange={(e) => {
              setMarket(e.target.value);
              const first = MARKET_OPTIONS.find((m) => m.value === e.target.value)?.selections[0];
              if (first) setSelection(first.value);
            }}
            className="rounded border border-neutral-300 bg-transparent px-2 py-1 dark:border-neutral-700"
          >
            {MARKET_OPTIONS.map((m) => (
              <option key={m.value} value={m.value}>
                {m.label}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col text-sm">
          Seleccion
          <select
            value={selection}
            onChange={(e) => setSelection(e.target.value as Selection)}
            className="rounded border border-neutral-300 bg-transparent px-2 py-1 dark:border-neutral-700"
          >
            {selections.map((s) => (
              <option key={s.value} value={s.value}>
                {s.value === "home" ? homeTeamName : s.value === "away" ? awayTeamName : s.label}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col text-sm">
          Cuota Betano
          <input
            type="number"
            step="0.01"
            min="1.01"
            value={oddsInput}
            onChange={(e) => setOddsInput(e.target.value)}
            placeholder="ej. 2.10"
            className="w-28 rounded border border-neutral-300 bg-transparent px-2 py-1 dark:border-neutral-700"
          />
        </label>

        <label className="flex flex-1 min-w-[180px] flex-col text-sm">
          Notas (opcional)
          <input
            type="text"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="contexto, lesiones, etc."
            className="rounded border border-neutral-300 bg-transparent px-2 py-1 dark:border-neutral-700"
          />
        </label>

        <button
          type="submit"
          disabled={submitting || !oddsValid}
          className="rounded bg-neutral-900 px-4 py-1.5 text-sm text-white disabled:opacity-40 dark:bg-neutral-100 dark:text-neutral-900"
        >
          {submitting ? "Guardando..." : "Guardar cuota"}
        </button>
      </form>

      {error && <p className="mb-4 text-sm text-red-600 dark:text-red-400">{error}</p>}

      {preview && (
        <div className="mb-6 grid grid-cols-3 gap-3 rounded border border-neutral-200 p-4 text-center dark:border-neutral-800">
          <div>
            <div className="text-xs uppercase text-neutral-500">Prob. modelo</div>
            <div className="font-mono text-lg">{pct(modelProbability!)}</div>
          </div>
          <div>
            <div className="text-xs uppercase text-neutral-500">Cuota justa</div>
            <div className="font-mono text-lg">{preview.fair.toFixed(2)}</div>
          </div>
          <div>
            <div className="text-xs uppercase text-neutral-500">EV</div>
            <div className={`font-mono text-lg ${preview.ev >= 0 ? "text-ev-positive" : "text-ev-negative"}`}>
              {preview.ev >= 0 ? "+" : ""}
              {(preview.ev * 100).toFixed(1)}%
            </div>
          </div>
        </div>
      )}

      <h3 className="mb-2 text-sm font-medium uppercase text-neutral-500">Historial de cuotas ingresadas</h3>
      {history.length === 0 ? (
        <p className="text-sm text-neutral-500">Todavia no has ingresado cuotas para este partido.</p>
      ) : (
        <ul className="divide-y divide-neutral-200 rounded border border-neutral-200 text-sm dark:divide-neutral-800 dark:border-neutral-800">
          {history.map((h) => (
            <li key={h.id} className="flex items-center justify-between px-3 py-2">
              <span>
                {h.market} / {h.selection} @ {Number(h.odds_value).toFixed(2)}
              </span>
              <span className={Number(h.ev_pct) >= 0 ? "text-ev-positive" : "text-ev-negative"}>
                {Number(h.ev_pct) >= 0 ? "+" : ""}
                {Number(h.ev_pct).toFixed(1)}% EV · muestra {h.confidence_n_matches}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
