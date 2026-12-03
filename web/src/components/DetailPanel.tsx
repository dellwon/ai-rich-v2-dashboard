import { BrainCircuit, Newspaper, ShieldAlert, Target, Calculator } from "lucide-react";
import type { Candidate, ChartBar, UserSettings } from "../types";
import { calcPositionSizing, formatKrwCompact, formatPrice } from "../lib/sizing";
import { CandlestickChart } from "./CandlestickChart";

interface DetailPanelProps {
  candidate: Candidate | null;
  bars: ChartBar[];
  chartLoading: boolean;
  settings: UserSettings;
  usdkrw: number;
  regimeFactor: number;
}

export function DetailPanel({
  candidate,
  bars,
  chartLoading,
  settings,
  usdkrw,
  regimeFactor,
}: DetailPanelProps) {
  if (!candidate) {
    return (
      <div className="rounded-xl border border-[#334155] bg-[#0E1223] p-8 text-center text-sm text-[#94A3B8]">
        좌측 테이블에서 종목을 선택하면 인터랙티브 캔들 차트, 손절/목표가 및 AI 투자의견이 표시됩니다.
      </div>
    );
  }

  const sizing = calcPositionSizing(candidate, settings, usdkrw, regimeFactor);

  return (
    <section aria-label="종목 상세 분석" className="space-y-4">
      <div className="rounded-xl border border-[#334155] bg-[#0E1223] p-4 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <span className="rounded bg-[#1E293B] border border-[#334155] px-2 py-0.5 text-[11px] font-mono-num text-[#7DD3FC]">
                {candidate.market}
              </span>
              <h2 className="text-lg font-bold text-[#F8FAFC]">{candidate.ticker}</h2>
              <span className="text-sm text-[#94A3B8]">{candidate.name}</span>
            </div>
            <p className="mt-1 text-xs text-[#94A3B8] font-mono-num">
              신호: <strong className="text-[#F8FAFC]">{candidate.signal}</strong> · 박스폭{" "}
              {candidate.box_range_pct.toFixed(1)}% · 거래량비 {candidate.vol_ratio.toFixed(2)}x · 60일{" "}
              {candidate.ret60_pct >= 0 ? `+${candidate.ret60_pct.toFixed(1)}%` : `${candidate.ret60_pct.toFixed(1)}%`}
            </p>
          </div>

          <div className="text-right">
            <div className="text-[11px] text-[#94A3B8]">현재가</div>
            <div className="text-lg font-bold font-mono-num text-[#F8FAFC]">
              {formatPrice(candidate.close, candidate.market)}
            </div>
          </div>
        </div>

        <CandlestickChart candidate={candidate} bars={bars} loading={chartLoading} />

        {/* Price Plan Grid */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
          <div className="rounded-lg border border-[#334155] bg-[#1A1E2F] p-2.5">
            <div className="text-[11px] text-[#94A3B8] flex items-center gap-1">
              <Target className="h-3 w-3 text-[#38BDF8]" aria-hidden="true" />
              진입가 (Entry)
            </div>
            <div className="mt-1 text-sm font-bold font-mono-num text-[#38BDF8]">
              {formatPrice(candidate.entry, candidate.market)}
            </div>
          </div>
          <div className="rounded-lg border border-[#334155] bg-[#1A1E2F] p-2.5">
            <div className="text-[11px] text-[#94A3B8] flex items-center gap-1">
              <ShieldAlert className="h-3 w-3 text-[#F59E0B]" aria-hidden="true" />
              1차 손절 (50%)
            </div>
            <div className="mt-1 text-sm font-bold font-mono-num text-[#FBBF24]">
              {formatPrice(candidate.stop_1, candidate.market)}
            </div>
          </div>
          <div className="rounded-lg border border-[#334155] bg-[#1A1E2F] p-2.5">
            <div className="text-[11px] text-[#94A3B8] flex items-center gap-1">
              <ShieldAlert className="h-3 w-3 text-[#EF4444]" aria-hidden="true" />
              2차 손절 (잔량)
            </div>
            <div className="mt-1 text-sm font-bold font-mono-num text-[#F87171]">
              {formatPrice(candidate.stop_2, candidate.market)}
            </div>
          </div>
          <div className="rounded-lg border border-[#22C55E]/40 bg-[#22C55E]/10 p-2.5">
            <div className="text-[11px] text-[#86EFAC] flex items-center gap-1">
              <Target className="h-3 w-3 text-[#22C55E]" aria-hidden="true" />
              2R 목표가 (1:2)
            </div>
            <div className="mt-1 text-sm font-bold font-mono-num text-[#4ADE80]">
              {formatPrice(candidate.target_2r, candidate.market)}
            </div>
          </div>
        </div>

        {/* Position Sizing Summary */}
        <div className="rounded-lg border border-[#334155] bg-[#0F172A] p-3.5">
          <div className="flex items-center gap-2 text-xs font-semibold text-[#F8FAFC] mb-2">
            <Calculator className="h-4 w-4 text-[#22C55E]" aria-hidden="true" />
            <span>실시간 포지션 사이징 (국면 배수 {regimeFactor}x 적용)</span>
          </div>
          <div className="grid grid-cols-3 gap-2 text-xs">
            <div>
              <span className="text-[#94A3B8] block text-[11px]">권장 매수 수량</span>
              <span className="font-mono-num font-bold text-base text-[#22C55E]">
                {sizing.recQty.toLocaleString("ko-KR")}주
              </span>
            </div>
            <div>
              <span className="text-[#94A3B8] block text-[11px]">예상 투입 금액</span>
              <span className="font-mono-num font-semibold text-sm text-[#F8FAFC]">
                {formatKrwCompact(sizing.estimatedOrderKrw)}
              </span>
            </div>
            <div>
              <span className="text-[#94A3B8] block text-[11px]">평균 손절 리스크</span>
              <span className="font-mono-num font-semibold text-sm text-[#F87171]">
                -{formatKrwCompact(sizing.estimatedRiskKrw)} ({sizing.stopDistancePct.toFixed(1)}%)
              </span>
            </div>
          </div>
        </div>

        {/* AI Investment Opinion */}
        <div className="rounded-lg border border-[#334155] bg-[#1A1E2F] p-3.5 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-[#F8FAFC]">
              <BrainCircuit className="h-4 w-4 text-[#38BDF8]" aria-hidden="true" />
              <span>AI 투자의견</span>
            </div>
            {candidate.ai_grade && (
              <span className="rounded border border-[#F59E0B]/40 bg-[#F59E0B]/15 px-2 py-0.5 text-[11px] font-medium text-[#FBBF24]">
                {candidate.ai_grade}
              </span>
            )}
          </div>
          <p className="text-xs leading-relaxed text-[#E2E8F0]">
            {candidate.ai_opinion || "추천 TOP 20 외 50선 관찰 후보 종목입니다."}
          </p>
          {candidate.news_headline && (
            <div className="pt-2 border-t border-[#334155]/70 flex items-start gap-2 text-[11px] text-[#94A3B8]">
              <Newspaper className="h-3.5 w-3.5 shrink-0 mt-0.5 text-[#38BDF8]" aria-hidden="true" />
              <span>최신 뉴스: {candidate.news_headline}</span>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
