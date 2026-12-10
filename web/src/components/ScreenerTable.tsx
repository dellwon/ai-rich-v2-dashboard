import { ArrowUpRight, Eye, TrendingUp, Star, ArrowUpDown, Flame, Zap, Layers } from "lucide-react";
import type { Candidate, SignalType, UserSettings } from "../types";
import { calcPositionSizing, formatPrice, normalizeTicker } from "../lib/sizing";

export type SortKey = "rank" | "ret60_pct" | "vol_ratio" | "box_range_pct" | "ai_score";

interface ScreenerTableProps {
  items: Candidate[];
  selectedTicker: string | null;
  onSelect: (c: Candidate) => void;
  settings: UserSettings;
  usdkrw: number;
  usFactor: number;
  krFactor: number;
  sortKey: SortKey;
  sortAsc: boolean;
  onSort: (k: SortKey) => void;
  ownedTickers?: ReadonlySet<string>;
  deepReportTickers?: ReadonlySet<string>;
  watchlistTickers?: ReadonlySet<string>;
}

function SignalBadge({ signal, alignedDays }: { signal: SignalType; alignedDays?: number }) {
  if (signal === "BREAKOUT") {
    return (
      <span className="inline-flex items-center gap-1 rounded-md border border-[#22C55E]/40 bg-[#22C55E]/15 px-2 py-0.5 text-[11px] font-semibold text-[#4ADE80] whitespace-nowrap">
        <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
        BREAKOUT
      </span>
    );
  }
  if (signal === "MOMENTUM_SURGE") {
    return (
      <span className="inline-flex items-center gap-1 rounded-md border border-[#F97316]/45 bg-[#F97316]/15 px-2 py-0.5 text-[11px] font-semibold text-[#FB923C] whitespace-nowrap">
        <Zap className="h-3 w-3" aria-hidden="true" />
        급등돌파
      </span>
    );
  }
  if (signal === "WATCH") {
    return (
      <span className="inline-flex items-center gap-1 rounded-md border border-[#F59E0B]/40 bg-[#F59E0B]/15 px-2 py-0.5 text-[11px] font-semibold text-[#FBBF24] whitespace-nowrap">
        <Eye className="h-3 w-3" aria-hidden="true" />
        WATCH
      </span>
    );
  }
  if (signal === "ALIGNED_10D") {
    return (
      <span className="inline-flex items-center gap-1 rounded-md border border-[#06B6D4]/45 bg-[#06B6D4]/15 px-2 py-0.5 text-[11px] font-semibold text-[#22D3EE] whitespace-nowrap">
        <Layers className="h-3 w-3" aria-hidden="true" />
        {typeof alignedDays === "number" ? `정배열 ${alignedDays}일차` : "정배열 돌파"}
      </span>
    );
  }
  if (signal === "EARLY_1W") {
    return (
      <span className="inline-flex items-center gap-1 rounded-md border border-[#F43F5E]/45 bg-[#F43F5E]/15 px-2 py-0.5 text-[11px] font-semibold text-[#FB7185] whitespace-nowrap">
        <Flame className="h-3 w-3" aria-hidden="true" />
        1W 선제돌파
      </span>
    );
  }
  if (signal === "EARLY_1M") {
    return (
      <span className="inline-flex items-center gap-1 rounded-md border border-[#A855F7]/45 bg-[#A855F7]/15 px-2 py-0.5 text-[11px] font-semibold text-[#C084FC] whitespace-nowrap">
        <Zap className="h-3 w-3" aria-hidden="true" />
        1M 전환추세
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-md border border-[#38BDF8]/40 bg-[#38BDF8]/15 px-2 py-0.5 text-[11px] font-semibold text-[#7DD3FC] whitespace-nowrap">
      <TrendingUp className="h-3 w-3" aria-hidden="true" />
      PULLBACK
    </span>
  );
}

function GradeStars({ grade }: { grade?: string }) {
  const filled = grade?.includes("★★★") ? 3 : grade?.includes("★★") ? 2 : grade?.includes("★") ? 1 : 0;
  if (filled === 0) return <span className="text-[10px] text-[#64748B]">AI -</span>;
  const label = filled === 3 ? "최우선" : filled === 2 ? "관심" : "대기";
  return (
    <span className="inline-flex items-center gap-0.5 whitespace-nowrap" title={grade}>
      {[1, 2, 3].map((i) => (
        <Star
          key={i}
          className={`h-3 w-3 shrink-0 ${
            i <= filled ? "fill-[#F59E0B] text-[#F59E0B]" : "text-[#334155]"
          }`}
          aria-hidden="true"
        />
      ))}
      <span className="sr-only">{label}</span>
    </span>
  );
}

export function ScreenerTable({
  items,
  selectedTicker,
  onSelect,
  settings,
  usdkrw,
  usFactor,
  krFactor,
  sortKey,
  sortAsc,
  onSort,
  ownedTickers,
  deepReportTickers,
  watchlistTickers,
}: ScreenerTableProps) {
  const renderSortBtn = (key: SortKey, label: string) => (
    <button
      type="button"
      onClick={() => onSort(key)}
      className="inline-flex items-center gap-1 hover:text-[#F8FAFC] transition-colors"
    >
      <span>{label}</span>
      <ArrowUpDown
        className={`h-3 w-3 ${sortKey === key ? "text-[#22C55E]" : "text-[#64748B]"}`}
        aria-hidden="true"
      />
      {sortKey === key && <span className="sr-only">{sortAsc ? "오름차순" : "내림차순"}</span>}
    </button>
  );

  if (items.length === 0) {
    return (
      <div className="rounded-xl border border-[#334155] bg-[#0E1223] p-8 text-center text-sm text-[#94A3B8]">
        현재 필터 조건에 해당하는 종목이 없습니다.
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-[#334155] bg-[#0E1223] overflow-hidden">
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse text-xs">
          <thead>
            <tr className="border-b border-[#334155] bg-[#0F172A] text-[11px] font-medium text-[#94A3B8]">
              <th className="py-2.5 px-3 w-12">{renderSortBtn("rank", "#")}</th>
              <th className="py-2.5 px-3">종목</th>
              <th className="py-2.5 px-3 whitespace-nowrap">
                <div className="inline-flex items-center gap-1">
                  <span>신호 /</span>
                  {renderSortBtn("ai_score", "AI등급")}
                </div>
              </th>
              <th className="py-2.5 px-3 text-right">진입가</th>
              <th className="py-2.5 px-3 text-right">1차/2차 손절</th>
              <th className="py-2.5 px-3 text-right">2R 목표</th>
              <th className="py-2.5 px-3 text-right">권장수량</th>
              <th className="py-2.5 px-3 text-right">{renderSortBtn("vol_ratio", "거래량")}</th>
              <th className="py-2.5 px-3 text-right">{renderSortBtn("ret60_pct", "60D")}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#334155]/60">
            {items.map((c) => {
              const factor = c.market === "US" ? usFactor : krFactor;
              const sizing = calcPositionSizing(c, settings, usdkrw, factor);
              const isSelected = selectedTicker === c.ticker;

              return (
                <tr
                  key={c.ticker}
                  onClick={() => onSelect(c)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      onSelect(c);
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
                  <td className="py-2.5 px-3 font-mono-num text-[#94A3B8]">{c.rank}</td>
                  <td className="py-2.5 px-3">
                    <div className="flex items-center gap-2">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-mono-num font-semibold ${
                          c.market === "US"
                            ? "bg-[#38BDF8]/15 text-[#7DD3FC]"
                            : "bg-[#A855F7]/15 text-[#D8B4FE]"
                        }`}
                      >
                        {c.market}
                      </span>
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <span className="font-mono-num font-semibold text-[#F8FAFC] truncate">
                            {c.ticker}
                          </span>
                          {ownedTickers?.has(normalizeTicker(c.ticker)) && (
                            <span className="rounded border border-[#C084FC]/45 bg-[#A855F7]/15 px-1.5 py-0.2 text-[9px] font-semibold text-[#D8B4FE]">
                              보유
                            </span>
                          )}
                          {watchlistTickers?.has(normalizeTicker(c.ticker)) && (
                            <span
                              className="rounded border border-[#F59E0B]/45 bg-[#F59E0B]/15 px-1 py-0.2 text-[9px] font-semibold text-[#FBBF24]"
                              title="심층 관찰 등록 종목"
                            >
                              ★
                            </span>
                          )}
                          {deepReportTickers?.has(normalizeTicker(c.ticker)) && (
                            <span className="rounded border border-[#38BDF8]/45 bg-[#38BDF8]/15 px-1.5 py-0.2 text-[9px] font-semibold text-[#7DD3FC]">
                              심층
                            </span>
                          )}
                          {c.sector_group === "TECH_SEMI" && (
                            <span
                              className="rounded border border-[#6366F1]/45 bg-[#6366F1]/15 px-1 py-0.2 text-[9px] font-semibold text-[#A5B4FC]"
                              title="테크·반도체 가중치 적용"
                            >
                              TECH
                            </span>
                          )}
                          {c.sector_group === "GROWTH" && (
                            <span
                              className="rounded border border-[#10B981]/40 bg-[#10B981]/15 px-1 py-0.2 text-[9px] font-semibold text-[#6EE7B7]"
                              title="고성장 테마 가중치 적용"
                            >
                              성장
                            </span>
                          )}
                        </div>
                        <div
                          className="text-[11px] text-[#94A3B8] truncate max-w-[175px]"
                          title={c.company_desc || c.name}
                        >
                          {c.name}
                          {c.sector ? <span className="text-[#64748B]"> · {c.sector}</span> : null}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td className="py-2.5 px-3">
                    <div className="flex flex-col items-start gap-1">
                      <SignalBadge signal={c.signal} alignedDays={c.aligned_days} />
                      <GradeStars grade={c.ai_grade} />
                    </div>
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono-num text-[#F8FAFC] font-medium">
                    {formatPrice(c.entry, c.market)}
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono-num">
                    <div className="text-[#FBBF24]">{formatPrice(c.stop_1, c.market)}</div>
                    <div className="text-[10px] text-[#EF4444]">{formatPrice(c.stop_2, c.market)}</div>
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono-num text-[#4ADE80] font-medium">
                    {formatPrice(c.target_2r, c.market)}
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono-num font-semibold text-[#F8FAFC]">
                    {sizing.recQty.toLocaleString("ko-KR")}주
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono-num text-[#CBD5E1]">
                    {c.vol_ratio.toFixed(2)}x
                  </td>
                  <td
                    className={`py-2.5 px-3 text-right font-mono-num font-medium ${
                      c.ret60_pct >= 0 ? "text-[#4ADE80]" : "text-[#F87171]"
                    }`}
                  >
                    {c.ret60_pct >= 0 ? `+${c.ret60_pct.toFixed(1)}%` : `${c.ret60_pct.toFixed(1)}%`}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
