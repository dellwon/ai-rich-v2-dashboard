import { ShieldCheck, TrendingUp, LogIn, AlertTriangle } from "lucide-react";

interface AuthGateProps {
  onSignIn: () => void;
  loading: boolean;
  error: string | null;
  unauthorizedEmail: string | null;
  onSignOut: () => void;
}

export function AuthGate({
  onSignIn,
  loading,
  error,
  unauthorizedEmail,
  onSignOut,
}: AuthGateProps) {
  return (
    <main className="min-h-dvh bg-[#020617] text-[#F8FAFC] flex items-center justify-center p-4">
      <div className="w-full max-w-md rounded-xl border border-[#334155] bg-[#0E1223] p-6 sm:p-8 shadow-2xl">
        <div className="flex items-center gap-3 mb-6">
          <div className="h-11 w-11 rounded-lg bg-[#22C55E]/15 border border-[#22C55E]/40 flex items-center justify-center text-[#22C55E]">
            <TrendingUp className="h-6 w-6" aria-hidden="true" />
          </div>
          <div>
            <h1 className="text-xl font-bold tracking-tight text-[#F8FAFC]">
              Triple EMA Ignition
            </h1>
            <p className="text-xs text-[#94A3B8]">
              부자시트 v2 · EMA 10/20/50 3중 돌파 AI 스크리너
            </p>
          </div>
        </div>

        <div className="rounded-lg bg-[#1A1E2F] border border-[#334155]/80 p-4 mb-6 text-sm text-[#94A3B8] space-y-2">
          <div className="flex items-center gap-2 text-[#F8FAFC] font-medium">
            <ShieldCheck className="h-4 w-4 text-[#22C55E]" aria-hidden="true" />
            <span>개인 전용 보안 액세스</span>
          </div>
          <p className="leading-relaxed text-xs">
            허가된 소유자 Google 계정으로 로그인해야 Firestore 스크리닝 결과, 인터랙티브 차트 및 포지션 사이징 설정에 접근할 수 있습니다.
          </p>
        </div>

        {unauthorizedEmail && (
          <div
            role="alert"
            className="mb-4 rounded-lg border border-[#EF4444]/50 bg-[#EF4444]/10 p-3.5 text-xs text-[#FCA5A5] space-y-2"
          >
            <div className="flex items-center gap-2 font-semibold text-[#EF4444]">
              <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>접근 권한이 없는 계정입니다</span>
            </div>
            <p>
              현재 로그인된 계정(<span className="font-mono-num text-[#F8FAFC]">{unauthorizedEmail}</span>)은 허용 목록에 없습니다. 소유자 계정으로 다시 로그인해 주세요.
            </p>
            <button
              type="button"
              onClick={onSignOut}
              className="mt-1 inline-flex items-center rounded-md border border-[#334155] bg-[#1E293B] px-3 py-1.5 text-xs font-medium text-[#F8FAFC] hover:bg-[#334155] transition-colors"
            >
              다른 계정으로 전환
            </button>
          </div>
        )}

        {error && (
          <div
            role="alert"
            className="mb-4 rounded-lg border border-[#EF4444]/50 bg-[#EF4444]/10 p-3 text-xs text-[#FCA5A5]"
          >
            {error}
          </div>
        )}

        <button
          type="button"
          onClick={onSignIn}
          disabled={loading}
          className="w-full min-h-[44px] inline-flex items-center justify-center gap-2.5 rounded-lg bg-[#22C55E] px-4 py-2.5 text-sm font-semibold text-[#0F172A] hover:bg-[#16A34A] disabled:opacity-60 transition-colors"
        >
          <LogIn className="h-4 w-4" aria-hidden="true" />
          <span>{loading ? "인증 중..." : "Google 계정으로 로그인"}</span>
        </button>

        <p className="mt-5 text-[11px] text-center text-[#94A3B8]">
          ema3.wealth-podium.com · EMA 10/20/50 · S&amp;P500 + NDX100 + ETF + KOSPI 50
        </p>
      </div>
    </main>
  );
}
