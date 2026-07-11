import type { MatchProbabilities } from "@/lib/dixonColes";
import type { Market, Selection } from "@/lib/types";

const OU_LINE_BY_MARKET: Record<string, string> = {
  ou_0_5: "0.5",
  ou_1_5: "1.5",
  ou_2_5: "2.5",
  ou_3_5: "3.5",
};

/** Extrae la probabilidad del modelo para un mercado/seleccion especifico. */
export function extractProbability(probabilities: MatchProbabilities, market: string, selection: Selection): number {
  if (market === "1x2") {
    if (selection === "home") return probabilities.oneXTwo.home;
    if (selection === "draw") return probabilities.oneXTwo.draw;
    if (selection === "away") return probabilities.oneXTwo.away;
    throw new Error(`Seleccion invalida '${selection}' para el mercado 1x2`);
  }

  if (market in OU_LINE_BY_MARKET) {
    const line = OU_LINE_BY_MARKET[market];
    const ou = probabilities.overUnder[line];
    if (!ou) throw new Error(`Linea de over/under '${line}' no disponible`);
    if (selection === "over") return ou.over;
    if (selection === "under") return ou.under;
    throw new Error(`Seleccion invalida '${selection}' para el mercado ${market}`);
  }

  if (market === "btts") {
    if (selection === "yes") return probabilities.btts.yes;
    if (selection === "no") return probabilities.btts.no;
    throw new Error(`Seleccion invalida '${selection}' para el mercado btts`);
  }

  throw new Error(`Mercado desconocido: ${market}`);
}

export const SUPPORTED_MARKETS: Market[] = ["1x2", "ou_2_5", "btts"];
