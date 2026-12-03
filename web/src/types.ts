export type MarketCode = "US" | "KR";
export type MarketRegime = "RISK_ON" | "CAUTION" | "RISK_OFF";
export type SignalType = "BREAKOUT" | "WATCH" | "TREND_PULLBACK";

export interface Candidate {
  rank: number;
  market: MarketCode;
  ticker: string;
  name: string;
  signal: SignalType;
  close: number;
  entry: number;
  stop_1: number;
  stop_2: number;
  target_2r: number;
  rec_qty: number;
  vol_ratio: number;
  ret60_pct: number;
  box_range_pct: number;
  ai_grade?: string;
  ai_opinion?: string;
  ai_score?: number;
  news_headline?: string;
}

export interface ChartBar {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  ema10: number | null;
  ema20: number | null;
  ema50: number | null;
}

export interface ScreenerRun {
  scanDate: string;
  generatedAt: string;
  usRegime: MarketRegime;
  krRegime: MarketRegime;
  usFactor: number;
  krFactor: number;
  usdkrw: number;
  fxOk: boolean;
  universeCount: number;
  usCount: number;
  krCount: number;
  passedCount: number;
  failedCount: number;
  elapsedSec: number;
  aiSource: string;
  aiBriefing: string;
  defaults: {
    totalEquityKrw: number;
    riskPct: number;
    maxPosPct: number;
  };
  top20: Candidate[];
  top50: Candidate[];
}

export interface UserSettings {
  totalEquityKrw: number;
  riskPct: number;
  maxPosPct: number;
  theme: "dark" | "light";
}
