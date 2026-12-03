import type { Candidate, UserSettings } from "../types";

export interface PositionSizingResult {
  recQty: number;
  avgStop: number;
  riskPerShare: number;
  stopDistancePct: number;
  estimatedOrderKrw: number;
  estimatedRiskKrw: number;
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

  if (riskPs <= 0 || c.entry <= 0) {
    return {
      recQty: 0,
      avgStop,
      riskPerShare: 0,
      stopDistancePct: 0,
      estimatedOrderKrw: 0,
      estimatedRiskKrw: 0,
    };
  }

  const qtyRisk = Math.floor((settings.totalEquityKrw * settings.riskPct * regimeFactor) / (riskPs * fxm));
  const qtyCap = Math.floor((settings.totalEquityKrw * settings.maxPosPct) / (c.entry * fxm));
  const recQty = Math.max(0, Math.min(qtyRisk, qtyCap));

  return {
    recQty,
    avgStop,
    riskPerShare: riskPs,
    stopDistancePct: (riskPs / c.entry) * 100,
    estimatedOrderKrw: Math.round(recQty * c.entry * fxm),
    estimatedRiskKrw: Math.round(recQty * riskPs * fxm),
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
