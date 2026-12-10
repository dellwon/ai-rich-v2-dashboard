export type MarketCode = "US" | "KR";
export type MarketRegime = "RISK_ON" | "CAUTION" | "RISK_OFF";
export type SignalType =
  | "BREAKOUT"
  | "MOMENTUM_SURGE"
  | "WATCH"
  | "TREND_PULLBACK"
  | "ALIGNED_10D"
  | "EARLY_1W"
  | "EARLY_1M";

export interface Candidate {
  rank: number;
  market: MarketCode;
  ticker: string;
  name: string;
  sector?: string;
  company_desc?: string;
  signal: SignalType;
  close: number;
  entry: number;
  stop_1: number;
  stop_2: number;
  target_2r: number;
  rec_qty: number;
  vol_ratio: number;
  ret60_pct: number;
  ret20_pct?: number;
  atrp14_pct?: number;
  high52w_ratio?: number;
  box_range_pct: number;
  sector_group?: string;
  tech_bonus?: number;
  rank_score?: number;
  aligned_days?: number;
  days_above_ema50?: number;
  ema20_50_gap_pct?: number;
  ai_grade?: string;
  ai_opinion?: string;
  ai_summary?: string;
  ai_catalyst?: string;
  ai_risk?: string;
  ai_source?: "gemini" | "quant" | "none" | string;
  ai_score?: number;
  news_headline?: string;
  news_headlines?: string[];
}

export interface PortfolioAiOpinion {
  ticker: string;
  action: string;
  grade?: string;
  summary: string;
  catalyst?: string;
  risk?: string;
  opinion: string;
  news_headlines?: string[];
  ai_source?: "gemini" | "quant" | string;
}

export interface PriceSnapshot {
  close: number;
  ema10: number | null;
  ema20: number | null;
  ema50: number | null;
}

export interface PortfolioPosition {
  ticker: string;
  name: string;
  market: MarketCode;
  avgPrice: number;
  quantity: number;
  buyDate: string;
  signal: string;
  stop1: number;
  stop2: number;
  target2r: number;
  memo: string;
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
  alignedCount?: number;
  earlyCount?: number;
  failedCount: number;
  elapsedSec: number;
  algoVersion?: string;
  selectionStats?: {
    top20Tech: number;
    top20Growth: number;
    top20Core: number;
  };
  aiSource: string;
  aiBriefing: string;
  aiTop3?: AiTopPick[];
  aiFallbackReason?: string;
  aiCoverage?: {
    top20: number;
    aligned: number;
    early: number;
    portfolio: number;
  };
  portfolioBriefing?: string;
  portfolioOpinions?: Record<string, PortfolioAiOpinion>;
  defaults: {
    totalEquityKrw: number;
    riskPct: number;
    maxPosPct: number;
  };
  top20: Candidate[];
  top50: Candidate[];
  alignedBreakouts?: Candidate[];
  earlyBreakouts?: Candidate[];
  priceMap?: Record<string, PriceSnapshot>;
  deepReportTickers?: string[];
}

export interface AiTopPick {
  ticker: string;
  reason: string;
  source?: "gemini" | "quant" | string;
}

export interface TickerProfile {
  name?: string;
  sector?: string;
  desc?: string;
  source?: string;
}

export interface WatchlistItem {
  ticker: string;
  name: string;
  market: MarketCode;
  addedAt?: unknown;
}

export interface DeepAnalysisChecklistItem {
  item: string;
  status: "PASS" | "WARN" | "FAIL" | string;
  note: string;
}

export interface DeepAnalysisReport {
  ticker: string;
  name: string;
  market: MarketCode;
  scanDate: string;
  generatedAt: string;
  triggerSource: string;
  aiSource: string;
  fallbackReason?: string;
  verdict: "GO" | "WAIT" | "SKIP" | string;
  confidence: number;
  thesis: string;
  technicalDiagnosis: {
    trendStructure: string;
    volumeProfile: string;
    fakeoutRisk: "LOW" | "MEDIUM" | "HIGH" | string;
  };
  fundamentalAndCatalyst: {
    catalysts: string[];
    earningsRisk: string;
    macroAlignment: string;
  };
  bearCase: string[];
  executionPlan: {
    entryStrategy: string;
    stopProtocol: string;
    trailingPlan: string;
  };
  checklist: DeepAnalysisChecklistItem[];
  fundamentalsSnapshot?: Record<string, string | number | null | undefined>;
  newsHeadlines?: string[];
}

export interface UserSettings {
  totalEquityKrw: number;
  riskPct: number;
  maxPosPct: number;
  theme: "dark" | "light";
}
