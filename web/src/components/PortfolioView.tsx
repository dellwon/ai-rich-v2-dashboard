import { useMemo, useState } from "react";
import {
  AlertTriangle,
  BrainCircuit,
  Briefcase,
  CheckCircle2,
  Clock,
  Pencil,
  Plus,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import type {
  Candidate,
  MarketCode,
  PortfolioAiOpinion,
  PortfolioPosition,
  PriceSnapshot,
} from "../types";
import {
  calcPositionMetrics,
  formatKrwCompact,
  formatPrice,
  normalizeTicker,
  type PortfolioStatus,
} from "../lib/sizing";

interface PortfolioViewProps {
  positions: PortfolioPosition[];
  selectedTicker: string | null;
  onSelectPosition: (pos: PortfolioPosition) => void;
  onOpenManualAdd: () => void;
  onEditPosition: (pos: PortfolioPosition) => void;
  onDeletePosition: (ticker: string) => Promise<void>;
  priceMap: Record<string, PriceSnapshot>;
  candidateMap: Map<string, Candidate>;
  usdkrw: number;
  totalEquityKrw: number;
  marketFilter: "ALL" | MarketCode;
  searchText: string;
  portfolioBriefing?: string;
  portfolioOpinions?: Record<string, PortfolioAiOpinion>;
}

function StatusBadge({ status }: { status: PortfolioStatus }) {
  switch (status) {
    case "STOP2_BREACH":
      return (
        <span className="inline-flex items-center gap-1 rounded-md border border-[#EF4444]/50 bg-[#EF4444]/15 px-2 py-0.5 text-[11px] font-semibold text-[#F87171] whitespace-nowrap">
          <ShieldAlert className="h-3 w-3" aria-hidden="true" />
          2차손절 이탈
        </span>
      );
    case "STOP1_BREACH":
      return (
        <span className="inline-flex items-center gap-1 rounded-md border border-[#F59E0B]/50 bg-[#F59E0B]/15 px-2 py-0.5 text-[11px] font-semibold text-[#FBBF24] whitespace-nowrap">
          <AlertTriangle className="h-3 w-3" aria-hidden="true" />
          1차손절 이탈
        </span>
      );
    case "EMA50_BREACH":
      return (
        <span className="inline-flex items-center gap-1 rounded-md border border-[#FB923C]/50 bg-[#FB923C]/15 px-2 py-0.5 text-[11px] font-semibold text-[#FDBA74] whitespace-nowrap">
          <AlertTriangle className="h-3 w-3" aria-hidden="true" />
          EMA50 하회
        </span>
      );
    case "TARGET_HIT":
      return (
        <span className="inline-flex items-center gap-1 rounded-md border border-[#22C55E]/50 bg-[#22C55E]/15 px-2 py-0.5 text-[11px] font-semibold text-[#4ADE80] whitespace-nowrap">
          <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
          2R 목표달성
        </span>
      );
    case "PENDING_SYNC":
      return (
        <span className="inline-flex items-center gap-1 rounded-md border border-[#64748B]/50 bg-[#1E293B] px-2 py-0.5 text-[11px] font-medium text-[#94A3B8] whitespace-nowrap">
          <Clock className="h-3 w-3" aria-hidden="true" />
          다음스캔 연동
        </span>
      );
    default:
      return (
        <span className="inline-flex items-center gap-1 rounded-md border border-[#38BDF8]/35 bg-[#38BDF8]/10 px-2 py-0.5 text-[11px] font-medium text-[#7DD3FC] whitespace-nowrap">
          정상 보유
        </span>
      );
  }
}

function AiActionBadge({ action }: { action?: string }) {
  if (!action) return null;
  const cls =
    action === "손절주의"
      ? "border-[#EF4444]/45 bg-[#EF4444]/15 text-[#F87171]"
      : action === "리스크점검"
        ? "border-[#F59E0B]/45 bg-[#F59E0B]/15 text-[#FBBF24]"
        : action === "부분익절"
          ? "border-[#22C55E]/45 bg-[#22C55E]/15 text-[#4ADE80]"
          : action === "보유유지"
            ? "border-[#38BDF8]/40 bg-[#38BDF8]/10 text-[#7DD3FC]"
            : "border-[#475569] bg-[#1E293B] text-[#94A3B8]";
  return (
    <span className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-medium whitespace-nowrap ${cls}`}>
      AI {action}
    </span>
  );
}

export function PortfolioView({
  positions,
  selectedTicker,
  onSelectPosition,
  onOpenManualAdd,
  onEditPosition,
  onDeletePosition,
  priceMap,
  candidateMap,
  usdkrw,
  totalEquityKrw,
  marketFilter,
  searchText,
  portfolioBriefing,
  portfolioOpinions,
}: PortfolioViewProps) {
  const [confirmDeleteTicker, setConfirmDeleteTicker] = useState<string | null>(null);
  const [deletingTicker, setDeletingTicker] = useState<string | null>(null);

  const enriched = useMemo(() => {
    const q = searchText.trim().toLowerCase();
    return positions
      .filter((p) => {
        if (marketFilter !== "ALL" && p.market !== marketFilter) return false;
        if (q && !p.ticker.toLowerCase().includes(q) && !p.name.toLowerCase().includes(q)) return false;
        return true;
      })
      .map((p) => {
        const key = normalizeTicker(p.ticker);
        const cand = candidateMap.get(key);
        const snap: PriceSnapshot | undefined =
          priceMap[key] ??
          (cand ? { close: cand.close, ema10: null, ema20: null, ema50: null } : undefined);
        const metrics = calcPositionMetrics(p, snap, usdkrw);
        return { pos: p, metrics };
      });
  }, [positions, marketFilter, searchText, priceMap, candidateMap, usdkrw]);

  const summary = useMemo(() => {
    let totalCostKrw = 0;
    let totalEvalKrw = 0;
    let alertCount = 0;
    for (const p of positions) {
      const key = normalizeTicker(p.ticker);
      const cand = candidateMap.get(key);
      const snap: PriceSnapshot | undefined =
        priceMap[key] ??
        (cand ? { close: cand.close, ema10: null, ema20: null, ema50: null } : undefined);
      const m = calcPositionMetrics(p, snap, usdkrw);
      totalCostKrw += m.costKrw;
      totalEvalKrw += m.evalKrw;
      if (m.isAlert) alertCount += 1;
    }
    const totalPnlKrw = totalEvalKrw - totalCostKrw;
    const totalPnlPct = totalCostKrw > 0 ? (totalPnlKrw / totalCostKrw) * 100 : 0;
    const investedWeightPct = totalEquityKrw > 0 ? (totalEvalKrw / totalEquityKrw) * 100 : 0;
    return { totalCostKrw, totalEvalKrw, totalPnlKrw, totalPnlPct, alertCount, investedWeightPct };
  }, [positions, priceMap, candidateMap, usdkrw, totalEquityKrw]);

  const handleConfirmDelete = async (ticker: string) => {
    setDeletingTicker(ticker);
    try {
      await onDeletePosition(ticker);
      setConfirmDeleteTicker(null);
    } finally {
      setDeletingTicker(null);
    }
  };

  return (
    <div className="space-y-4">
      {/* Portfolio Summary Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="rounded-xl border border-[#334155] bg-[#0E1223] p-3.5">
          <div className="text-[11px] text-[#94A3B8]">총 매입금액 (KRW 환산)</div>
          <div className="mt-1 text-lg font-bold font-mono-num text-[#F8FAFC]">
            {formatKrwCompact(summary.totalCostKrw)}
          </div>
          <div className="text-[10px] text-[#64748B] font-mono-num">
            보유 {positions.length}종목 · 비중 {summary.investedWeightPct.toFixed(1)}%
          </div>
        </div>

        <div className="rounded-xl border border-[#334155] bg-[#0E1223] p-3.5">
          <div className="text-[11px] text-[#94A3B8]">총 평가금액 (최신 종가 기준)</div>
          <div className="mt-1 text-lg font-bold font-mono-num text-[#38BDF8]">
            {formatKrwCompact(summary.totalEvalKrw)}
          </div>
          <div className="text-[10px] text-[#64748B] font-mono-num">
            환율 {usdkrw.toLocaleString("ko-KR", { maximumFractionDigits: 1 })} 적용
          </div>
        </div>

        <div className="rounded-xl border border-[#334155] bg-[#0E1223] p-3.5">
          <div className="text-[11px] text-[#94A3B8]">총 평가손익 / 수익률</div>
          <div
            className={`mt-1 text-lg font-bold font-mono-num ${
              summary.totalPnlKrw >= 0 ? "text-[#4ADE80]" : "text-[#F87171]"
            }`}
          >
            {summary.totalPnlKrw >= 0 ? "+" : ""}
            {formatKrwCompact(summary.totalPnlKrw)}
          </div>
          <div
            className={`text-[11px] font-mono-num font-semibold ${
              summary.totalPnlPct >= 0 ? "text-[#4ADE80]" : "text-[#F87171]"
            }`}
          >
            {summary.totalPnlPct >= 0
              ? `+${summary.totalPnlPct.toFixed(2)}%`
              : `${summary.totalPnlPct.toFixed(2)}%`}
          </div>
        </div>

        <div
          className={`rounded-xl border p-3.5 ${
            summary.alertCount > 0
              ? "border-[#EF4444]/50 bg-[#EF4444]/10"
              : "border-[#334155] bg-[#0E1223]"
          }`}
        >
          <div className="text-[11px] text-[#94A3B8]">손절 / EMA50 이탈 점검</div>
          <div
            className={`mt-1 text-lg font-bold font-mono-num ${
              summary.alertCount > 0 ? "text-[#F87171]" : "text-[#4ADE80]"
            }`}
          >
            {summary.alertCount}건
          </div>
          <div className="text-[10px] text-[#94A3B8]">
            {summary.alertCount > 0 ? "손절 기준선 점검 필요" : "전 종목 안전 구간 유지"}
          </div>
        </div>
      </div>

      {portfolioBriefing && (
        <div className="rounded-xl border border-[#334155] bg-[#0E1223] px-4 py-3 space-y-1">
          <div className="flex items-center gap-2 text-xs font-semibold text-[#F8FAFC]">
            <BrainCircuit className="h-4 w-4 text-[#38BDF8]" aria-hidden="true" />
            <span>AI 포트폴리오 일일 점검 브리핑</span>
          </div>
          <p className="text-xs leading-relaxed text-[#CBD5E1]">{portfolioBriefing}</p>
        </div>
      )}

      {/* Header bar with Manual Add CTA */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#334155] bg-[#0E1223] px-4 py-3">
        <div className="flex items-center gap-2 text-xs text-[#CBD5E1]">
          <Briefcase className="h-4 w-4 text-[#22C55E]" aria-hidden="true" />
          <span>
            추천 목록에서 원클릭으로 기록하거나, 스크리너에 없는 개별 종목도 직접 추가해 관리할 수 있습니다.
          </span>
        </div>
        <button
          type="button"
          onClick={onOpenManualAdd}
          className="inline-flex items-center gap-1.5 rounded-md bg-[#22C55E] px-3 py-1.5 text-xs font-semibold text-[#0F172A] hover:bg-[#16A34A] transition-colors cursor-pointer"
        >
          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
          <span>임의 티커 직접 추가</span>
        </button>
      </div>

      {/* Holdings Table */}
      {enriched.length === 0 ? (
        <div className="rounded-xl border border-[#334155] bg-[#0E1223] p-10 text-center space-y-3">
          <div className="text-sm font-semibold text-[#F8FAFC]">
            {positions.length === 0
              ? "아직 등록된 보유 종목이 없습니다"
              : "현재 필터 조건에 해당하는 보유 종목이 없습니다"}
          </div>
          <p className="text-xs text-[#94A3B8]">
            추천 TOP 20 / 선제 돌파 탭에서 종목의 <strong>+ 매수 기록</strong>을 누르거나 상단의{" "}
            <strong>임의 티커 직접 추가</strong> 버튼을 눌러 첫 보유 종목을 등록해 보세요.
          </p>
        </div>
      ) : (
        <div className="rounded-xl border border-[#334155] bg-[#0E1223] overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-[#334155] bg-[#0F172A] text-[11px] font-medium text-[#94A3B8]">
                  <th className="py-2.5 px-3">종목</th>
                  <th className="py-2.5 px-3 text-right">매입단가</th>
                  <th className="py-2.5 px-3 text-right">현재가</th>
                  <th className="py-2.5 px-3 text-right">수량</th>
                  <th className="py-2.5 px-3 text-right">평가금액</th>
                  <th className="py-2.5 px-3 text-right">손익 / 수익률</th>
                  <th className="py-2.5 px-3">상태</th>
                  <th className="py-2.5 px-3 text-right">관리</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#334155]/60">
                {enriched.map(({ pos, metrics }) => {
                  const isSelected = selectedTicker === pos.ticker;
                  const isConfirming = confirmDeleteTicker === pos.ticker;

                  return (
                    <tr
                      key={pos.ticker}
                      onClick={() => onSelectPosition(pos)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          onSelectPosition(pos);
                        }
                      }}
                      tabIndex={0}
                      role="button"
                      aria-selected={isSelected}
                      className={`transition-colors cursor-pointer ${
                        isSelected
                          ? "bg-[#1E293B] border-l-2 border-l-[#22C55E]"
                          : "hover:bg-[#1A1E2F]"
                      }`}
                    >
                      <td className="py-2.5 px-3">
                        <div className="flex items-center gap-2">
                          <span
                            className={`rounded px-1.5 py-0.5 text-[10px] font-mono-num font-semibold ${
                              pos.market === "US"
                                ? "bg-[#38BDF8]/15 text-[#7DD3FC]"
                                : "bg-[#A855F7]/15 text-[#D8B4FE]"
                            }`}
                          >
                            {pos.market}
                          </span>
                          <div className="min-w-0">
                            <div className="font-mono-num font-semibold text-[#F8FAFC] truncate">
                              {pos.ticker}
                            </div>
                            <div className="text-[11px] text-[#94A3B8] truncate max-w-[130px]">
                              {pos.name} · <span className="font-mono-num">{pos.buyDate.slice(5)}</span>
                            </div>
                          </div>
                        </div>
                      </td>

                      <td className="py-2.5 px-3 text-right font-mono-num text-[#CBD5E1]">
                        {formatPrice(pos.avgPrice, pos.market)}
                      </td>

                      <td className="py-2.5 px-3 text-right font-mono-num text-[#F8FAFC] font-medium">
                        {formatPrice(metrics.currentPrice, pos.market)}
                      </td>

                      <td className="py-2.5 px-3 text-right font-mono-num text-[#F8FAFC]">
                        {pos.quantity.toLocaleString("ko-KR")}주
                      </td>

                      <td className="py-2.5 px-3 text-right font-mono-num text-[#F8FAFC] font-medium">
                        {formatKrwCompact(metrics.evalKrw)}
                      </td>

                      <td className="py-2.5 px-3 text-right font-mono-num">
                        <div
                          className={`font-semibold ${
                            metrics.pnlPct >= 0 ? "text-[#4ADE80]" : "text-[#F87171]"
                          }`}
                        >
                          {metrics.pnlPct >= 0
                            ? `+${metrics.pnlPct.toFixed(2)}%`
                            : `${metrics.pnlPct.toFixed(2)}%`}
                        </div>
                        <div className="text-[10px] text-[#94A3B8]">
                          {metrics.pnlKrw >= 0 ? "+" : ""}
                          {formatKrwCompact(metrics.pnlKrw)}
                        </div>
                      </td>

                      <td className="py-2.5 px-3">
                        <div className="flex flex-col items-start gap-1">
                          <StatusBadge status={metrics.status} />
                          <AiActionBadge action={portfolioOpinions?.[normalizeTicker(pos.ticker)]?.action} />
                        </div>
                      </td>

                      <td
                        className="py-2.5 px-3 text-right whitespace-nowrap"
                        onClick={(e) => e.stopPropagation()}
                      >
                        {isConfirming ? (
                          <div className="inline-flex items-center gap-1">
                            <button
                              type="button"
                              disabled={deletingTicker === pos.ticker}
                              onClick={() => handleConfirmDelete(pos.ticker)}
                              className="rounded bg-[#EF4444] px-2 py-1 text-[10px] font-semibold text-[#F8FAFC] hover:bg-[#DC2626] cursor-pointer"
                            >
                              삭제확인
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteTicker(null)}
                              className="rounded border border-[#334155] bg-[#0F172A] px-2 py-1 text-[10px] text-[#94A3B8] hover:text-[#F8FAFC] cursor-pointer"
                            >
                              취소
                            </button>
                          </div>
                        ) : (
                          <div className="inline-flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => onEditPosition(pos)}
                              className="rounded border border-[#334155] bg-[#1A1E2F] p-1.5 text-[#CBD5E1] hover:bg-[#1E293B] hover:text-[#F8FAFC] cursor-pointer"
                              aria-label={`${pos.ticker} 수정`}
                              title="수정 / 추가매수"
                            >
                              <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteTicker(pos.ticker)}
                              className="rounded border border-[#334155] bg-[#1A1E2F] p-1.5 text-[#94A3B8] hover:border-[#EF4444]/50 hover:text-[#F87171] cursor-pointer"
                              aria-label={`${pos.ticker} 삭제`}
                              title="보유 목록에서 삭제"
                            >
                              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
