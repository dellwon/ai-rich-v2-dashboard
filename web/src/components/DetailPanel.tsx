import {
  AlertTriangle,
  BrainCircuit,
  Briefcase,
  Calculator,
  Copy,
  FileSearch,
  Flame,
  Layers,
  Newspaper,
  Plus,
  ShieldAlert,
  Sparkles,
  Star,
  Target,
  TrendingUp,
  Zap,
} from "lucide-react";
import type {
  Candidate,
  ChartBar,
  PortfolioAiOpinion,
  PortfolioPosition,
  UserSettings,
} from "../types";
import { calcPositionSizing, formatKrwCompact, formatPrice, isEarlySignal } from "../lib/sizing";
import { CandlestickChart } from "./CandlestickChart";

interface DetailPanelProps {
  candidate: Candidate | null;
  bars: ChartBar[];
  chartLoading: boolean;
  settings: UserSettings;
  usdkrw: number;
  regimeFactor: number;
  holding?: PortfolioPosition | null;
  portfolioOpinion?: PortfolioAiOpinion | null;
  onOpenBuyModal?: (c: Candidate, recQty: number) => void;
  isWatchlisted?: boolean;
  watchlistFull?: boolean;
  onToggleWatchlist?: (c: Candidate) => void;
  hasDeepReport?: boolean;
  deepReportVerdict?: string;
  onOpenDeepReport?: () => void;
  onCopyDeepPrompt?: () => void;
  copiedDeepPrompt?: boolean;
}

function getPortfolioActionStyle(action: string): string {
  if (action === "손절주의") {
    return "border-[#EF4444]/50 bg-[#EF4444]/15 text-[#F87171]";
  }
  if (action === "리스크점검") {
    return "border-[#F59E0B]/50 bg-[#F59E0B]/15 text-[#FBBF24]";
  }
  if (action === "부분익절") {
    return "border-[#22C55E]/50 bg-[#22C55E]/15 text-[#4ADE80]";
  }
  if (action === "보유유지") {
    return "border-[#38BDF8]/45 bg-[#38BDF8]/15 text-[#7DD3FC]";
  }
  return "border-[#64748B]/45 bg-[#1E293B] text-[#94A3B8]";
}

function AiSourceBadge({ source }: { source?: string }) {
  if (!source || source === "none") return null;
  const isGemini = source === "gemini";
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-mono-num ${
        isGemini
          ? "border-[#38BDF8]/40 bg-[#38BDF8]/15 text-[#7DD3FC]"
          : "border-[#475569] bg-[#0F172A] text-[#94A3B8]"
      }`}
    >
      <Sparkles className="h-2.5 w-2.5" aria-hidden="true" />
      {isGemini ? "Gemini AI" : "Quant-Rule"}
    </span>
  );
}

export function DetailPanel({
  candidate,
  bars,
  chartLoading,
  settings,
  usdkrw,
  regimeFactor,
  holding,
  portfolioOpinion,
  onOpenBuyModal,
  isWatchlisted,
  watchlistFull,
  onToggleWatchlist,
  hasDeepReport,
  deepReportVerdict,
  onOpenDeepReport,
  onCopyDeepPrompt,
  copiedDeepPrompt,
}: DetailPanelProps) {
  if (!candidate) {
    return (
      <div className="rounded-xl border border-[#334155] bg-[#0E1223] p-8 text-center text-sm text-[#94A3B8]">
        좌측 테이블에서 종목을 선택하면 인터랙티브 캔들 차트, 손절/목표가 및 AI 투자의견이 표시됩니다.
      </div>
    );
  }

  const sizing = calcPositionSizing(candidate, settings, usdkrw, regimeFactor);
  const early = isEarlySignal(candidate.signal);
  const holdingPnlPct =
    holding && holding.avgPrice > 0
      ? ((candidate.close - holding.avgPrice) / holding.avgPrice) * 100
      : null;

  return (
    <section aria-label="종목 상세 분석" className="space-y-4">
      <div className="rounded-xl border border-[#334155] bg-[#0E1223] p-4 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded bg-[#1E293B] border border-[#334155] px-2 py-0.5 text-[11px] font-mono-num text-[#7DD3FC]">
                {candidate.market}
              </span>
              <h2 className="text-lg font-bold text-[#F8FAFC]">{candidate.ticker}</h2>
              <span className="text-sm text-[#94A3B8]">{candidate.name}</span>
              {candidate.sector && (
                <span className="rounded border border-[#334155] bg-[#1A1E2F] px-2 py-0.5 text-[10px] font-medium text-[#CBD5E1]">
                  {candidate.sector}
                </span>
              )}
            </div>
            {candidate.company_desc && (
              <p className="mt-1 text-xs text-[#CBD5E1] leading-snug">{candidate.company_desc}</p>
            )}
            <p className="mt-1 text-xs text-[#94A3B8] font-mono-num">
              신호: <strong className="text-[#F8FAFC]">{candidate.signal}</strong> · 박스폭{" "}
              {candidate.box_range_pct.toFixed(1)}% · 거래량비 {candidate.vol_ratio.toFixed(2)}x · 60일{" "}
              {candidate.ret60_pct >= 0 ? `+${candidate.ret60_pct.toFixed(1)}%` : `${candidate.ret60_pct.toFixed(1)}%`}
              {typeof candidate.ret20_pct === "number" && (
                <> · 20일 {candidate.ret20_pct >= 0 ? `+${candidate.ret20_pct.toFixed(1)}%` : `${candidate.ret20_pct.toFixed(1)}%`}</>
              )}
              {typeof candidate.high52w_ratio === "number" && candidate.high52w_ratio > 0 && (
                <> · 52주 {(candidate.high52w_ratio * 100).toFixed(0)}%</>
              )}
              {typeof candidate.rank_score === "number" && (
                <>
                  {" "}· 선정점수 {candidate.rank_score.toFixed(1)}
                  {typeof candidate.tech_bonus === "number" && candidate.tech_bonus > 0
                    ? ` (+테크${candidate.tech_bonus.toFixed(0)})`
                    : ""}
                </>
              )}
              {typeof candidate.aligned_days === "number" && (
                <> · 정배열 {candidate.aligned_days}일차</>
              )}
              {typeof candidate.days_above_ema50 === "number" && (
                <> · EMA50 상회 {candidate.days_above_ema50}일</>
              )}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="text-right mr-1">
              <div className="text-[11px] text-[#94A3B8]">현재가</div>
              <div className="text-lg font-bold font-mono-num text-[#F8FAFC]">
                {formatPrice(candidate.close, candidate.market)}
              </div>
            </div>
            {onToggleWatchlist && (
              <button
                type="button"
                onClick={() => onToggleWatchlist(candidate)}
                disabled={!isWatchlisted && watchlistFull}
                title={
                  isWatchlisted
                    ? "일일 심층 분석 Watchlist에서 제거"
                    : watchlistFull
                      ? "Watchlist는 최대 10종목까지 등록 가능합니다"
                      : "일일 심층 분석 Watchlist에 등록 (매일 아침 자동 심층 리포트 생성)"
                }
                className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-2 text-xs font-medium transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
                  isWatchlisted
                    ? "border-[#F59E0B]/60 bg-[#F59E0B]/15 text-[#FBBF24] hover:bg-[#F59E0B]/25"
                    : "border-[#334155] bg-[#1A1E2F] text-[#CBD5E1] hover:bg-[#1E293B]"
                }`}
              >
                <Star
                  className={`h-3.5 w-3.5 ${isWatchlisted ? "fill-[#F59E0B] text-[#F59E0B]" : ""}`}
                  aria-hidden="true"
                />
                <span>{isWatchlisted ? "관찰 중" : "심층 관찰"}</span>
              </button>
            )}
            {onOpenBuyModal && (
              <button
                type="button"
                onClick={() => onOpenBuyModal(candidate, sizing.recQty)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-semibold transition-colors cursor-pointer ${
                  holding
                    ? "border border-[#C084FC]/50 bg-[#A855F7]/15 text-[#E9D5FF] hover:bg-[#A855F7]/25"
                    : "bg-[#22C55E] text-[#0F172A] hover:bg-[#16A34A]"
                }`}
              >
                {holding ? (
                  <>
                    <Briefcase className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>보유 중 · 수정</span>
                  </>
                ) : (
                  <>
                    <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>매수 기록</span>
                  </>
                )}
              </button>
            )}
          </div>
        </div>

        {candidate.signal === "MOMENTUM_SURGE" && (
          <div className="rounded-lg border border-[#F97316]/40 bg-[#F97316]/10 px-3 py-2.5 flex items-start gap-2.5 text-[11px] text-[#FED7AA]">
            <Zap className="h-4 w-4 text-[#FB923C] shrink-0 mt-0.5" aria-hidden="true" />
            <div>
              <strong className="text-[#FDBA74]">20일 신고가 거래량 급등 돌파 (모멘텀 주도주):</strong>{" "}
              <strong className="font-mono-num">EMA 10 &gt; 20 &gt; 50</strong> 정배열 상태에서 52주 고점 부근의 20일 고점을 거래량과 함께 돌파한 강세 종목입니다. 변동성을 감안해{" "}
              <strong className="font-mono-num">EMA10/20</strong> 기준 1차 손절을 엄수하세요.
            </div>
          </div>
        )}

        {candidate.signal === "ALIGNED_10D" && (
          <div className="rounded-lg border border-[#06B6D4]/40 bg-[#06B6D4]/10 px-3 py-2.5 flex items-start gap-2.5 text-[11px] text-[#CFFAFE]">
            <Layers className="h-4 w-4 text-[#22D3EE] shrink-0 mt-0.5" aria-hidden="true" />
            <div>
              <strong className="text-[#67E8F9]">
                3개월 무정배열 하락 후 최근 10거래일 내 3중 정배열 신규 전환 (정배열 {candidate.aligned_days ?? 1}일차):
              </strong>{" "}
              최근 3개월간 정배열 없이 하락 추세를 거친 뒤 <strong className="font-mono-num">EMA 10 &gt; 20 &gt; 50</strong>{" "}
              완전 정배열에 신규 안착한 추세 반전 초입 종목입니다. 정상 리스크(<strong className="font-mono-num">1.0x</strong>) 기준 권장 수량이 산출됩니다.
            </div>
          </div>
        )}

        {early && (
          <div className="rounded-lg border border-[#F43F5E]/40 bg-[#F43F5E]/10 px-3 py-2.5 flex items-start gap-2.5 text-[11px] text-[#FECDD3]">
            <Flame className="h-4 w-4 text-[#FB7185] shrink-0 mt-0.5" aria-hidden="true" />
            <div>
              <strong className="text-[#FDA4AF]">
                {candidate.signal === "EARLY_1W" ? "1주일 내 3대선 신규 돌파" : "1개월 내 정배열 전환/수렴"} (고수익·고위험):
              </strong>{" "}
              상승 초입 구간으로 기대 수익률이 높으나 가짜 반등(Fakeout) 위험이 있어 권장 매수 수량에{" "}
              <strong className="font-mono-num">0.5x 리스크 축소</strong>가 자동 반영되었습니다.
            </div>
          </div>
        )}

        {holding && (
          <div className="rounded-lg border border-[#A855F7]/40 bg-[#A855F7]/10 px-3.5 py-2.5 text-xs space-y-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-[#E9D5FF] inline-flex items-center gap-1.5">
                <Briefcase className="h-3.5 w-3.5 text-[#C084FC]" aria-hidden="true" />
                내 포트폴리오 보유 현황 ({holding.buyDate})
              </span>
              {holdingPnlPct !== null && (
                <span
                  className={`font-mono-num font-bold ${
                    holdingPnlPct >= 0 ? "text-[#4ADE80]" : "text-[#F87171]"
                  }`}
                >
                  {holdingPnlPct >= 0 ? `+${holdingPnlPct.toFixed(2)}%` : `${holdingPnlPct.toFixed(2)}%`}
                </span>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-[#CBD5E1] font-mono-num">
              <span>평단가: {formatPrice(holding.avgPrice, holding.market)}</span>
              <span>보유수량: {holding.quantity.toLocaleString("ko-KR")}주</span>
            </div>
            {holding.memo && <p className="text-[11px] text-[#94A3B8]">메모: {holding.memo}</p>}
            {portfolioOpinion && (
              <div className="mt-2 pt-2 border-t border-[#A855F7]/30 space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold text-[#E9D5FF] inline-flex items-center gap-1.5">
                    <BrainCircuit className="h-3.5 w-3.5 text-[#38BDF8]" aria-hidden="true" />
                    보유 종목 AI 일일 점검
                  </span>
                  <div className="flex items-center gap-1.5">
                    <AiSourceBadge source={portfolioOpinion.ai_source} />
                    <span
                      className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${getPortfolioActionStyle(
                        portfolioOpinion.action,
                      )}`}
                    >
                      {portfolioOpinion.action}
                    </span>
                  </div>
                </div>
                <p className="text-[11px] leading-relaxed text-[#E2E8F0]">{portfolioOpinion.summary}</p>
                {portfolioOpinion.risk && (
                  <p className="text-[11px] leading-relaxed text-[#FDE68A]">
                    경계: {portfolioOpinion.risk}
                  </p>
                )}
              </div>
            )}
          </div>
        )}

        <CandlestickChart
          candidate={candidate}
          bars={bars}
          loading={chartLoading}
          avgBuyPrice={holding?.avgPrice}
        />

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
              {candidate.stop_1 > 0 ? formatPrice(candidate.stop_1, candidate.market) : "-"}
            </div>
          </div>
          <div className="rounded-lg border border-[#334155] bg-[#1A1E2F] p-2.5">
            <div className="text-[11px] text-[#94A3B8] flex items-center gap-1">
              <ShieldAlert className="h-3 w-3 text-[#EF4444]" aria-hidden="true" />
              2차 손절 (잔량)
            </div>
            <div className="mt-1 text-sm font-bold font-mono-num text-[#F87171]">
              {candidate.stop_2 > 0 ? formatPrice(candidate.stop_2, candidate.market) : "-"}
            </div>
          </div>
          <div className="rounded-lg border border-[#22C55E]/40 bg-[#22C55E]/10 p-2.5">
            <div className="text-[11px] text-[#86EFAC] flex items-center gap-1">
              <Target className="h-3 w-3 text-[#22C55E]" aria-hidden="true" />
              2R 목표가 (1:2)
            </div>
            <div className="mt-1 text-sm font-bold font-mono-num text-[#4ADE80]">
              {candidate.target_2r > 0 ? formatPrice(candidate.target_2r, candidate.market) : "-"}
            </div>
          </div>
        </div>

        {/* Position Sizing Summary */}
        <div className="rounded-lg border border-[#334155] bg-[#0F172A] p-3.5">
          <div className="flex items-center gap-2 text-xs font-semibold text-[#F8FAFC] mb-2">
            <Calculator className="h-4 w-4 text-[#22C55E]" aria-hidden="true" />
            <span>
              실시간 포지션 사이징 (국면 {regimeFactor}x
              {sizing.riskMult < 1 ? ` · 선제돌파 ${sizing.riskMult}x` : ""} 적용)
            </span>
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
        <div className="rounded-lg border border-[#334155] bg-[#1A1E2F] p-3.5 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-[#F8FAFC]">
              <BrainCircuit className="h-4 w-4 text-[#38BDF8]" aria-hidden="true" />
              <span>AI 투자의견</span>
              <AiSourceBadge source={candidate.ai_source} />
            </div>
            {candidate.ai_grade && candidate.ai_grade !== "-" && (
              <span className="rounded border border-[#F59E0B]/40 bg-[#F59E0B]/15 px-2 py-0.5 text-[11px] font-medium text-[#FBBF24]">
                {candidate.ai_grade}
              </span>
            )}
          </div>

          {candidate.ai_summary || candidate.ai_catalyst || candidate.ai_risk ? (
            <div className="space-y-2">
              {candidate.ai_summary && (
                <div className="rounded-md bg-[#0F172A]/80 border border-[#334155]/70 px-2.5 py-2">
                  <div className="text-[10px] font-semibold text-[#7DD3FC] mb-0.5">핵심 요약</div>
                  <p className="text-xs leading-relaxed text-[#E2E8F0]">{candidate.ai_summary}</p>
                </div>
              )}
              {candidate.ai_catalyst && (
                <div className="rounded-md bg-[#22C55E]/5 border border-[#22C55E]/25 px-2.5 py-2">
                  <div className="text-[10px] font-semibold text-[#4ADE80] flex items-center gap-1 mb-0.5">
                    <TrendingUp className="h-3 w-3" aria-hidden="true" />
                    촉매 · 긍정 요인
                  </div>
                  <p className="text-xs leading-relaxed text-[#CBD5E1]">{candidate.ai_catalyst}</p>
                </div>
              )}
              {candidate.ai_risk && (
                <div className="rounded-md bg-[#F59E0B]/5 border border-[#F59E0B]/25 px-2.5 py-2">
                  <div className="text-[10px] font-semibold text-[#FBBF24] flex items-center gap-1 mb-0.5">
                    <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                    리스크 · 경계 포인트
                  </div>
                  <p className="text-xs leading-relaxed text-[#CBD5E1]">{candidate.ai_risk}</p>
                </div>
              )}
            </div>
          ) : (
            <p className="text-xs leading-relaxed text-[#E2E8F0]">
              {candidate.ai_opinion || "추천 TOP 20 외 50선 관찰 후보 종목입니다."}
            </p>
          )}

          {candidate.news_headlines && candidate.news_headlines.length > 0 ? (
            <div className="pt-2 border-t border-[#334155]/70 space-y-1 text-[11px] text-[#94A3B8]">
              <div className="flex items-center gap-1.5 font-medium text-[#CBD5E1]">
                <Newspaper className="h-3.5 w-3.5 shrink-0 text-[#38BDF8]" aria-hidden="true" />
                <span>최신 뉴스 ({candidate.news_headlines.length}건)</span>
              </div>
              <ul className="space-y-0.5 pl-4 list-disc">
                {candidate.news_headlines.slice(0, 3).map((headline, idx) => (
                  <li key={`${idx}-${headline.slice(0, 20)}`} className="leading-snug">
                    {headline}
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            candidate.news_headline && (
              <div className="pt-2 border-t border-[#334155]/70 flex items-start gap-2 text-[11px] text-[#94A3B8]">
                <Newspaper className="h-3.5 w-3.5 shrink-0 mt-0.5 text-[#38BDF8]" aria-hidden="true" />
                <span>최신 뉴스: {candidate.news_headline}</span>
              </div>
            )
          )}

          {(onOpenDeepReport || onCopyDeepPrompt) && (
            <div className="pt-2.5 border-t border-[#334155]/70 space-y-1.5">
              <div className="flex flex-wrap items-center gap-2">
                {onOpenDeepReport && (
                  <button
                    type="button"
                    onClick={onOpenDeepReport}
                    disabled={!hasDeepReport}
                    className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors ${
                      hasDeepReport
                        ? "border-[#38BDF8]/50 bg-[#38BDF8]/15 text-[#7DD3FC] hover:bg-[#38BDF8]/25 cursor-pointer"
                        : "border-[#334155] bg-[#0F172A] text-[#64748B] cursor-not-allowed"
                    }`}
                  >
                    <FileSearch className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>
                      {hasDeepReport
                        ? `심층 리포트 보기${deepReportVerdict ? ` (${deepReportVerdict})` : ""}`
                        : "심층 리포트 미생성"}
                    </span>
                  </button>
                )}
                {onCopyDeepPrompt && (
                  <button
                    type="button"
                    onClick={onCopyDeepPrompt}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#334155] bg-[#0F172A] px-3 py-1.5 text-xs font-medium text-[#E2E8F0] hover:bg-[#1E293B] transition-colors cursor-pointer"
                  >
                    <Copy className="h-3.5 w-3.5 text-[#38BDF8]" aria-hidden="true" />
                    <span>{copiedDeepPrompt ? "프롬프트 복사됨!" : "심층 프롬프트 복사"}</span>
                  </button>
                )}
              </div>
              {!hasDeepReport && (
                <p className="text-[11px] text-[#64748B]">
                  상단 <strong>★ 심층 관찰</strong> 등록 시 매일 자동 생성되며, GitHub Actions{" "}
                  <strong>Deep Stock Analysis</strong> 수동 실행으로도 즉시 생성됩니다.
                </p>
              )}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
