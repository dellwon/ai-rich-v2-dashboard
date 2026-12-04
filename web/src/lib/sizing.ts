import type { Candidate, PortfolioPosition, PriceSnapshot, UserSettings } from "../types";

export const EARLY_RISK_MULT = 0.5;

export function isEarlySignal(signal: string): boolean {
  return signal === "EARLY_1W" || signal === "EARLY_1M";
}

export function normalizeTicker(raw: string): string {
  return raw.trim().toUpperCase().replace(/\//g, "-");
}

export interface PositionSizingResult {
  recQty: number;
  avgStop: number;
  riskPerShare: number;
  stopDistancePct: number;
  estimatedOrderKrw: number;
  estimatedRiskKrw: number;
  riskMult: number;
}

export function calcPositionSizing(
  c: Candidate,
  settings: UserSettings,
  usdkrw: number,
  regimeFactor: number,
): PositionSizingResult {
  const avgStop = (c.stop_1 + c.stop_2) / 2;
  const riskPs = Math.max(0, c.entry - avgStop);
  const fxm = c.market === "US" ? usdkrw : 1;
  const riskMult = isEarlySignal(c.signal) ? EARLY_RISK_MULT : 1.0;

  if (riskPs <= 0 || c.entry <= 0) {
    return {
      recQty: 0,
      avgStop,
      riskPerShare: 0,
      stopDistancePct: 0,
      estimatedOrderKrw: 0,
      estimatedRiskKrw: 0,
      riskMult,
    };
  }

  const qtyRisk = Math.floor(
    (settings.totalEquityKrw * settings.riskPct * riskMult * regimeFactor) / (riskPs * fxm),
  );
  const qtyCap = Math.floor((settings.totalEquityKrw * settings.maxPosPct) / (c.entry * fxm));
  const recQty = Math.max(0, Math.min(qtyRisk, qtyCap));

  return {
    recQty,
    avgStop,
    riskPerShare: riskPs,
    stopDistancePct: (riskPs / c.entry) * 100,
    estimatedOrderKrw: Math.round(recQty * c.entry * fxm),
    estimatedRiskKrw: Math.round(recQty * riskPs * fxm),
    riskMult,
  };
}

export type PortfolioStatus =
  | "TARGET_HIT"
  | "STOP2_BREACH"
  | "STOP1_BREACH"
  | "EMA50_BREACH"
  | "HOLDING"
  | "PENDING_SYNC";

export interface PositionMetrics {
  hasLivePrice: boolean;
  currentPrice: number;
  costKrw: number;
  evalKrw: number;
  pnlKrw: number;
  pnlPct: number;
  status: PortfolioStatus;
  isAlert: boolean;
}

export function calcPositionMetrics(
  pos: PortfolioPosition,
  snapshot: PriceSnapshot | undefined,
  usdkrw: number,
): PositionMetrics {
  const fxm = pos.market === "US" ? usdkrw : 1;
  const hasLivePrice = Boolean(snapshot && snapshot.close > 0);
  const currentPrice = hasLivePrice ? (snapshot as PriceSnapshot).close : pos.avgPrice;
  const costKrw = pos.avgPrice * pos.quantity * fxm;
  const evalKrw = currentPrice * pos.quantity * fxm;
  const pnlKrw = evalKrw - costKrw;
  const pnlPct = pos.avgPrice > 0 ? ((currentPrice - pos.avgPrice) / pos.avgPrice) * 100 : 0;

  let status: PortfolioStatus = "PENDING_SYNC";
  if (hasLivePrice) {
    if (pos.stop2 > 0 && currentPrice <= pos.stop2) {
      status = "STOP2_BREACH";
    } else if (pos.stop1 > 0 && currentPrice <= pos.stop1) {
      status = "STOP1_BREACH";
    } else if (snapshot?.ema50 && currentPrice < snapshot.ema50) {
      status = "EMA50_BREACH";
    } else if (pos.target2r > 0 && currentPrice >= pos.target2r) {
      status = "TARGET_HIT";
    } else {
      status = "HOLDING";
    }
  }

  const isAlert =
    status === "STOP2_BREACH" || status === "STOP1_BREACH" || status === "EMA50_BREACH";

  return {
    hasLivePrice,
    currentPrice,
    costKrw,
    evalKrw,
    pnlKrw,
    pnlPct,
    status,
    isAlert,
  };
}

export function formatPrice(value: number, market: "US" | "KR"): string {
  if (market === "KR") {
    return `${Math.round(value).toLocaleString("ko-KR")}원`;
  }
  return `$${value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function formatKrwCompact(krw: number): string {
  if (Math.abs(krw) >= 100_000_000) {
    return `${(krw / 100_000_000).toFixed(2)}억`;
  }
  if (Math.abs(krw) >= 10_000) {
    return `${Math.round(krw / 10_000).toLocaleString("ko-KR")}만`;
  }
  return `${Math.round(krw).toLocaleString("ko-KR")}원`;
}
