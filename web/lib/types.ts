export interface League {
  id: number;
  slug: string;
  name: string;
  country: string | null;
  competition_type: "league" | "cup" | "worldcup";
  active: boolean;
}

export interface Team {
  id: number;
  name: string;
  short_name: string | null;
  country: string | null;
  logo_url: string | null;
}

export interface MatchSummary {
  id: number;
  league_id: number;
  home_team_id: number;
  home_team_name: string;
  away_team_id: number;
  away_team_name: string;
  kickoff_utc: string;
  status: "scheduled" | "live" | "finished" | "postponed" | "cancelled";
  round: string | null;
  stage: string | null;
  home_score: number | null;
  away_score: number | null;
}

export interface ModelParamsRow {
  team_id: number;
  team_name: string;
  attack: number;
  defence: number;
  home_advantage: number;
  rho: number;
  calibrated_at: string;
  n_matches_used: number;
}

export type Market = "1x2" | "ou_0_5" | "ou_1_5" | "ou_2_5" | "ou_3_5" | "btts";
export type Selection = "home" | "draw" | "away" | "over" | "under" | "yes" | "no";

export interface ManualOddsEntry {
  id: number;
  match_id: number;
  market: Market;
  selection: Selection;
  odds_value: number;
  model_probability: number;
  fair_odds: number;
  ev_pct: number;
  confidence_n_matches: number;
  entered_at: string;
  notes: string | null;
}
