import { useEffect } from "react";
import {
  AlertTriangle,
  BrainCircuit,
  CheckCircle2,
  ClipboardCheck,
  Copy,
  Flame,
  Plus,
  ShieldAlert,
  Sparkles,
  Target,
  TrendingUp,
  X,
  XCircle,
} from "lucide-react";
import type { Candidate, DeepAnalysisReport } from "../types";
import { formatPrice } from "../lib/sizing";

interface DeepAnalysisDrawerProps {
  open: boolean;
  onClose: () => void;
  report: DeepAnalysisReport | null;
  candidate: Candidate | null;
  onCopyPrompt: () => void;
  copiedPrompt: boolean;
  onOpenBuyModal?: (c: Candidate) => void;
}

function verdictStyle(verdict: string) {
  if (verdict === "GO") {
    return {
      box: "border-[#22C55E]/50 bg-[#22C55E]/15 text-[#4ADE80]",
      label: "GO · 진입 유효",
    };
  }
  if (verdict === "SKIP") {
    return {
      box: "border-[#EF4444]/50 bg-[#EF4444]/15 text-[#F87171]",
      label: "SKIP · 진입 보류/패스",
    };
  }
  return {
    box: "border-[#F59E0B]/50 bg-[#F59E0B]/15 text-[#FBBF24]",
    label: "WAIT · 눌림/확인 대기",
  };
}

function fakeoutBadgeStyle(risk: string): string {
  if (risk === "LOW") return "border-[#22C55E]/40 bg-[#22C55E]/15 text-[#4ADE80]";
  if (risk === "HIGH") return "border-[#EF4444]/40 bg-[#EF4444]/15 text-[#F87171]";
  return "border-[#F59E0B]/40 bg-[#F59E0B]/15 text-[#FBBF24]";
}

function checklistIcon(status: string) {
  if (status === "PASS") {
    return <CheckCircle2 className="h-3.5 w-3.5 text-[#4ADE80] shrink-0" aria-hidden="true" />;
  }
  if (status === "FAIL") {
    return <XCircle className="h-3.5 w-3.5 text-[#F87171] shrink-0" aria-hidden="true" />;
  }
  return <AlertTriangle className="h-3.5 w-3.5 text-[#FBBF24] shrink-0" aria-hidden="true" />;
}

export function DeepAnalysisDrawer({
  open,
  onClose,
  report,
  candidate,
  onCopyPrompt,
  copiedPrompt,
  onOpenBuyModal,
}: DeepAnalysisDrawerProps) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open || !report) return null;

  const vStyle = verdictStyle(report.verdict);
  const fund = report.fundamentalsSnapshot ?? {};
  const triggerLabel =
    report.triggerSource === "alert_holding"
      ? "경보 보유종목"
      : report.triggerSource === "watchlist"
        ? "★ 심층관찰"
        : report.triggerSource === "top_pick"
          ? "TOP 3 자동"
          : "수동 요청";

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/70 backdrop-blur-xs"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={`${report.ticker} AI 심층 분석 리포트`}
    >
      <div
        className="relative h-full w-full max-w-2xl overflow-y-auto border-l border-[#334155] bg-[#0B0E1A] p-5 text-[#F8FAFC] shadow-2xl space-y-4"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-[#334155] pb-3">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded border border-[#334155] bg-[#1E293B] px-2 py-0.5 text-[11px] font-mono-num text-[#7DD3FC]">
                {report.market}
              </span>
              <h2 className="text-lg font-bold">{report.ticker}</h2>
              <span className="text-sm text-[#94A3B8]">{report.name}</span>
              <span className="rounded border border-[#38BDF8]/35 bg-[#38BDF8]/10 px-2 py-0.5 text-[10px] text-[#7DD3FC]">
                {triggerLabel}
              </span>
            </div>
            {candidate?.company_desc && (
              <p className="text-xs text-[#CBD5E1] leading-snug">{candidate.company_desc}</p>
            )}
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-[#94A3B8] font-mono-num">
              <span className="inline-flex items-center gap-1 text-[#CBD5E1]">
                <Sparkles className="h-3 w-3 text-[#38BDF8]" aria-hidden="true" />
                {report.aiSource}
              </span>
              <span>· 기준일 {report.scanDate}</span>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-[#334155] bg-[#0E1223] p-1.5 text-[#94A3B8] hover:text-[#F8FAFC] cursor-pointer"
            aria-label="심층 분석 닫기"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {report.fallbackReason && (
          <div className="rounded-lg border border-[#F59E0B]/35 bg-[#F59E0B]/10 px-3 py-2 text-[11px] text-[#FDE68A]">
            정량 폴백 사유: {report.fallbackReason}
          </div>
        )}

        {/* 1. Verdict & Thesis */}
        <section className="rounded-xl border border-[#334155] bg-[#0E1223] p-4 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <BrainCircuit className="h-4 w-4 text-[#22C55E]" aria-hidden="true" />
              <span className="text-xs font-semibold">1. 종합 판정 &amp; 핵심 논리</span>
            </div>
            <div className="flex items-center gap-2">
              <span className={`rounded-md border px-2.5 py-0.5 text-xs font-bold font-mono-num ${vStyle.box}`}>
                {vStyle.label}
              </span>
              <span className="rounded border border-[#334155] bg-[#1A1E2F] px-2 py-0.5 text-xs font-mono-num text-[#E2E8F0]">
                확신도 {report.confidence}/100
              </span>
            </div>
          </div>
          <p className="text-xs leading-relaxed text-[#E2E8F0]">{report.thesis}</p>
        </section>

        {/* 2. Technical Diagnosis */}
        <section className="rounded-xl border border-[#334155] bg-[#0E1223] p-4 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold">
              <TrendingUp className="h-4 w-4 text-[#38BDF8]" aria-hidden="true" />
              <span>2. 기술적 구조 정밀 진단</span>
            </div>
            <span
              className={`rounded border px-2 py-0.5 text-[11px] font-mono-num font-semibold ${fakeoutBadgeStyle(
                report.technicalDiagnosis.fakeoutRisk,
              )}`}
            >
              가짜돌파 위험: {report.technicalDiagnosis.fakeoutRisk}
            </span>
          </div>
          <div className="space-y-1.5 text-xs text-[#CBD5E1] leading-relaxed">
            <p>
              <strong className="text-[#F8FAFC]">추세 구조:</strong> {report.technicalDiagnosis.trendStructure}
            </p>
            <p>
              <strong className="text-[#F8FAFC]">거래량 프로파일:</strong> {report.technicalDiagnosis.volumeProfile}
            </p>
          </div>
        </section>

        {/* 3. Fundamentals & Catalysts */}
        <section className="rounded-xl border border-[#334155] bg-[#0E1223] p-4 space-y-2.5">
          <div className="flex items-center gap-2 text-xs font-semibold">
            <Flame className="h-4 w-4 text-[#F59E0B]" aria-hidden="true" />
            <span>3. 펀더멘털 · 실적 일정 · 촉매</span>
          </div>
          {(fund.sector || fund.forwardPE || fund.revenueGrowthPct || fund.nextEarningsDate) && (
            <div className="flex flex-wrap gap-1.5 text-[11px] font-mono-num">
              {fund.sector && (
                <span className="rounded border border-[#334155] bg-[#1A1E2F] px-2 py-0.5 text-[#CBD5E1]">
                  섹터: {String(fund.sector)}
                </span>
              )}
              {fund.forwardPE !== null && fund.forwardPE !== undefined && (
                <span className="rounded border border-[#334155] bg-[#1A1E2F] px-2 py-0.5 text-[#CBD5E1]">
                  Fwd PER: {String(fund.forwardPE)}
                </span>
              )}
              {fund.revenueGrowthPct !== null && fund.revenueGrowthPct !== undefined && (
                <span className="rounded border border-[#334155] bg-[#1A1E2F] px-2 py-0.5 text-[#CBD5E1]">
                  매출성장: {String(fund.revenueGrowthPct)}%
                </span>
              )}
              {fund.nextEarningsDate && (
                <span className="rounded border border-[#F59E0B]/40 bg-[#F59E0B]/10 px-2 py-0.5 text-[#FBBF24]">
                  실적일: {String(fund.nextEarningsDate)}
                  {typeof fund.daysToEarnings === "number" ? ` (D-${fund.daysToEarnings})` : ""}
                </span>
              )}
            </div>
          )}
          <div className="space-y-1 text-xs text-[#CBD5E1] leading-relaxed">
            <p>
              <strong className="text-[#F8FAFC]">실적 리스크:</strong> {report.fundamentalAndCatalyst.earningsRisk}
            </p>
            <p>
              <strong className="text-[#F8FAFC]">시장 국면 정합성:</strong>{" "}
              {report.fundamentalAndCatalyst.macroAlignment}
            </p>
            {report.fundamentalAndCatalyst.catalysts.length > 0 && (
              <div>
                <strong className="text-[#F8FAFC] block mb-1">핵심 촉매:</strong>
                <ul className="list-disc pl-4 space-y-0.5">
                  {report.fundamentalAndCatalyst.catalysts.map((c, idx) => (
                    <li key={idx}>{c}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </section>

        {/* 4. Bear Case */}
        <section className="rounded-xl border border-[#EF4444]/35 bg-[#EF4444]/5 p-4 space-y-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-[#FCA5A5]">
            <ShieldAlert className="h-4 w-4 text-[#F87171]" aria-hidden="true" />
            <span>4. 반론 / Bear Case (진입 실패 시나리오 3가지)</span>
          </div>
          <ul className="list-disc pl-4 space-y-1 text-xs text-[#FECACA] leading-relaxed">
            {report.bearCase.map((b, idx) => (
              <li key={idx}>{b}</li>
            ))}
          </ul>
        </section>

        {/* 5. Execution Plan */}
        <section className="rounded-xl border border-[#334155] bg-[#0E1223] p-4 space-y-2">
          <div className="flex items-center gap-2 text-xs font-semibold">
            <Target className="h-4 w-4 text-[#22C55E]" aria-hidden="true" />
            <span>5. 시나리오별 실행 플랜</span>
          </div>
          {candidate && (
            <div className="text-[11px] font-mono-num text-[#94A3B8]">
              기준가 {formatPrice(candidate.entry, candidate.market)} · 1차손절{" "}
              {formatPrice(candidate.stop_1, candidate.market)} · 2차손절{" "}
              {formatPrice(candidate.stop_2, candidate.market)} · 2R 목표{" "}
              {formatPrice(candidate.target_2r, candidate.market)}
            </div>
          )}
          <div className="space-y-1.5 text-xs text-[#CBD5E1] leading-relaxed">
            <p>
              <strong className="text-[#38BDF8]">진입 전략:</strong> {report.executionPlan.entryStrategy}
            </p>
            <p>
              <strong className="text-[#FBBF24]">손절 규율:</strong> {report.executionPlan.stopProtocol}
            </p>
            <p>
              <strong className="text-[#4ADE80]">익절/트레일링:</strong> {report.executionPlan.trailingPlan}
            </p>
          </div>
        </section>

        {/* 6. Final Checklist */}
        <section className="rounded-xl border border-[#334155] bg-[#0E1223] p-4 space-y-2">
          <div className="flex items-center gap-2 text-xs font-semibold">
            <ClipboardCheck className="h-4 w-4 text-[#38BDF8]" aria-hidden="true" />
            <span>6. 매수 전 최종 체크리스트</span>
          </div>
          <div className="divide-y divide-[#334155]/60">
            {report.checklist.map((chk, idx) => (
              <div key={idx} className="py-2 flex items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-2">
                  {checklistIcon(chk.status)}
                  <span className="text-[#E2E8F0]">{chk.item}</span>
                </div>
                <span className="font-mono-num text-[11px] text-[#94A3B8] shrink-0">{chk.note}</span>
              </div>
            ))}
          </div>
        </section>

        {/* Footer CTAs */}
        <div className="sticky bottom-0 flex flex-wrap items-center justify-end gap-2 border-t border-[#334155] bg-[#0B0E1A]/95 pt-3 pb-1">
          <button
            type="button"
            onClick={onCopyPrompt}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#334155] bg-[#1A1E2F] px-3 py-2 text-xs font-medium text-[#E2E8F0] hover:bg-[#1E293B] cursor-pointer"
          >
            <Copy className="h-3.5 w-3.5 text-[#38BDF8]" aria-hidden="true" />
            <span>{copiedPrompt ? "프롬프트 복사됨!" : "심층 프롬프트 복사"}</span>
          </button>
          {candidate && onOpenBuyModal && (
            <button
              type="button"
              onClick={() => {
                onClose();
                onOpenBuyModal(candidate);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#22C55E] px-3.5 py-2 text-xs font-semibold text-[#0F172A] hover:bg-[#16A34A] cursor-pointer"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>이 플랜으로 매수 기록</span>
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
