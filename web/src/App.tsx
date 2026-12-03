import { useEffect, useMemo, useState } from "react";
import { onAuthStateChanged, signInWithPopup, signOut, type User } from "firebase/auth";
import {
  collection,
  doc,
  getDoc,
  getDocs,
  limit,
  orderBy,
  query,
  serverTimestamp,
  setDoc,
} from "firebase/firestore";
import {
  Activity,
  AlertTriangle,
  BrainCircuit,
  Calendar,
  LogOut,
  Search,
  Settings2,
  ShieldCheck,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { auth, db, googleProvider, OWNER_EMAIL } from "./lib/firebase";
import type { Candidate, ChartBar, MarketCode, MarketRegime, ScreenerRun, SignalType, UserSettings } from "./types";
import { AuthGate } from "./components/AuthGate";
import { ScreenerTable, type SortKey } from "./components/ScreenerTable";
import { DetailPanel } from "./components/DetailPanel";

const DEFAULT_SETTINGS: UserSettings = {
  totalEquityKrw: 264_000_000,
  riskPct: 0.01,
  maxPosPct: 0.1,
  theme: "dark",
};

function RegimeBadge({ label, regime, factor }: { label: string; regime: MarketRegime; factor: number }) {
  const styles =
    regime === "RISK_ON"
      ? "border-[#22C55E]/40 bg-[#22C55E]/15 text-[#4ADE80]"
      : regime === "CAUTION"
        ? "border-[#F59E0B]/40 bg-[#F59E0B]/15 text-[#FBBF24]"
        : "border-[#EF4444]/40 bg-[#EF4444]/15 text-[#F87171]";

  return (
    <span className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-[11px] font-mono-num font-semibold ${styles}`}>
      <Activity className="h-3 w-3" aria-hidden="true" />
      <span>{label}</span>
      <span>{regime}</span>
      <span className="opacity-75">({factor}x)</span>
    </span>
  );
}

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [authReady, setAuthReady] = useState(false);
  const [authLoading, setAuthLoading] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);

  const [runs, setRuns] = useState<ScreenerRun[]>([]);
  const [selectedDate, setSelectedDate] = useState<string>("");
  const [runsLoading, setRunsLoading] = useState(false);
  const [runsError, setRunsError] = useState<string | null>(null);

  const [settings, setSettings] = useState<UserSettings>(DEFAULT_SETTINGS);
  const [showSettings, setShowSettings] = useState(false);
  const [savingSettings, setSavingSettings] = useState(false);

  const [tab, setTab] = useState<"TOP20" | "TOP50">("TOP20");
  const [marketFilter, setMarketFilter] = useState<"ALL" | MarketCode>("ALL");
  const [signalFilter, setSignalFilter] = useState<"ALL" | SignalType>("ALL");
  const [searchText, setSearchText] = useState("");
  const [sortKey, setSortKey] = useState<SortKey>("rank");
  const [sortAsc, setSortAsc] = useState(true);

  const [selectedCandidate, setSelectedCandidate] = useState<Candidate | null>(null);
  const [chartBars, setChartBars] = useState<ChartBar[]>([]);
  const [chartLoading, setChartLoading] = useState(false);

  const isOwner = Boolean(user && user.email === OWNER_EMAIL && user.emailVerified);

  useEffect(() => {
    return onAuthStateChanged(auth, (u) => {
      setUser(u);
      setAuthReady(true);
    });
  }, []);

  // Load screener runs & user settings once authorized
  useEffect(() => {
    if (!isOwner || !user) return;
    let cancelled = false;

    const loadData = async () => {
      setRunsLoading(true);
      setRunsError(null);
      try {
        const q = query(collection(db, "screener_runs"), orderBy("scanDate", "desc"), limit(14));
        const snap = await getDocs(q);
        const list = snap.docs.map((d) => d.data() as ScreenerRun);
        if (!cancelled) {
          setRuns(list);
          if (list.length > 0) {
            setSelectedDate(list[0].scanDate);
            setSelectedCandidate(list[0].top20[0] ?? list[0].top50[0] ?? null);
          }
        }
      } catch (err) {
        if (!cancelled) {
          setRunsError(err instanceof Error ? err.message : "Firestore 데이터 조회 중 오류가 발생했습니다.");
        }
      } finally {
        if (!cancelled) setRunsLoading(false);
      }

      try {
        const sSnap = await getDoc(doc(db, "user_settings", user.uid));
        if (sSnap.exists() && !cancelled) {
          const d = sSnap.data();
          setSettings({
            totalEquityKrw: Number(d.totalEquityKrw) || DEFAULT_SETTINGS.totalEquityKrw,
            riskPct: Number(d.riskPct) || DEFAULT_SETTINGS.riskPct,
            maxPosPct: Number(d.maxPosPct) || DEFAULT_SETTINGS.maxPosPct,
            theme: d.theme === "light" ? "light" : "dark",
          });
        }
      } catch {
        // Use defaults if user_settings does not exist yet
      }
    };

    loadData();
    return () => {
      cancelled = true;
    };
  }, [isOwner, user]);

  const currentRun = useMemo(
    () => runs.find((r) => r.scanDate === selectedDate) ?? runs[0] ?? null,
    [runs, selectedDate],
  );

  // Load chart bars for selected ticker
  useEffect(() => {
    if (!isOwner || !currentRun || !selectedCandidate) {
      setChartBars([]);
      return;
    }
    let cancelled = false;
    const loadChart = async () => {
      setChartLoading(true);
      try {
        const ref = doc(db, "screener_runs", currentRun.scanDate, "charts", selectedCandidate.ticker);
        const snap = await getDoc(ref);
        if (!cancelled) {
          setChartBars(snap.exists() ? ((snap.data().bars as ChartBar[]) ?? []) : []);
        }
      } catch {
        if (!cancelled) setChartBars([]);
      } finally {
        if (!cancelled) setChartLoading(false);
      }
    };
    loadChart();
    return () => {
      cancelled = true;
    };
  }, [isOwner, currentRun, selectedCandidate]);

  const filteredItems = useMemo(() => {
    if (!currentRun) return [];
    const base = tab === "TOP20" ? currentRun.top20 : currentRun.top50;
    const q = searchText.trim().toLowerCase();

    const list = base.filter((c) => {
      if (marketFilter !== "ALL" && c.market !== marketFilter) return false;
      if (signalFilter !== "ALL" && c.signal !== signalFilter) return false;
      if (q && !c.ticker.toLowerCase().includes(q) && !c.name.toLowerCase().includes(q)) return false;
      return true;
    });

    return [...list].sort((a, b) => {
      const av = Number(a[sortKey] ?? 0);
      const bv = Number(b[sortKey] ?? 0);
      return sortAsc ? av - bv : bv - av;
    });
  }, [currentRun, tab, marketFilter, signalFilter, searchText, sortKey, sortAsc]);

  const signalCounts = useMemo(() => {
    const src = currentRun?.top50 ?? [];
    return {
      breakout: src.filter((c) => c.signal === "BREAKOUT").length,
      watch: src.filter((c) => c.signal === "WATCH").length,
      pullback: src.filter((c) => c.signal === "TREND_PULLBACK").length,
    };
  }, [currentRun]);

  const handleSignIn = async () => {
    setAuthLoading(true);
    setAuthError(null);
    try {
      await signInWithPopup(auth, googleProvider);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Google 로그인에 실패했습니다.");
    } finally {
      setAuthLoading(false);
    }
  };

  const handleSignOut = async () => {
    await signOut(auth);
  };

  const handleSaveSettings = async () => {
    if (!user) return;
    setSavingSettings(true);
    try {
      await setDoc(doc(db, "user_settings", user.uid), {
        totalEquityKrw: Math.min(100_000_000_000, Math.max(1_000_000, Math.round(settings.totalEquityKrw))),
        riskPct: Math.min(0.05, Math.max(0.001, Number(settings.riskPct))),
        maxPosPct: Math.min(0.5, Math.max(0.01, Number(settings.maxPosPct))),
        theme: "dark",
        updatedAt: serverTimestamp(),
      });
      setShowSettings(false);
    } finally {
      setSavingSettings(false);
    }
  };

  const handleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortAsc(!sortAsc);
    } else {
      setSortKey(key);
      setSortAsc(key === "rank");
    }
  };

  if (!authReady) {
    return (
      <div className="min-h-dvh bg-[#020617] text-[#94A3B8] flex items-center justify-center text-sm">
        인증 상태 확인 중...
      </div>
    );
  }

  if (!isOwner) {
    return (
      <AuthGate
        onSignIn={handleSignIn}
        loading={authLoading}
        error={authError}
        unauthorizedEmail={user?.email ?? null}
        onSignOut={handleSignOut}
      />
    );
  }

  return (
    <div className="min-h-dvh bg-[#020617] text-[#F8FAFC]">
      {/* Sticky Top Command Bar */}
      <header className="sticky top-0 z-30 border-b border-[#334155]/90 bg-[#020617]/95 backdrop-blur">
        <div className="mx-auto max-w-[1440px] px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="h-9 w-9 rounded-lg bg-[#22C55E]/15 border border-[#22C55E]/40 flex items-center justify-center text-[#22C55E]">
              <TrendingUp className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-base font-bold tracking-tight">부자시트 v2</h1>
                <span className="rounded border border-[#334155] bg-[#0E1223] px-1.5 py-0.5 text-[10px] font-mono-num text-[#94A3B8]">
                  ARCH-PORT-001
                </span>
              </div>
              <p className="text-[11px] text-[#94A3B8]">
                S&amp;P500 · NASDAQ100 · ETF · KOSPI 50 멀티마켓 추세 스크리너
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {currentRun && (
              <>
                <RegimeBadge label="US" regime={currentRun.usRegime} factor={currentRun.usFactor} />
                <RegimeBadge label="KR" regime={currentRun.krRegime} factor={currentRun.krFactor} />
                <span className="rounded-md border border-[#334155] bg-[#0E1223] px-2.5 py-1 text-[11px] font-mono-num text-[#CBD5E1]">
                  USD/KRW {currentRun.usdkrw.toLocaleString("ko-KR", { maximumFractionDigits: 1 })}
                </span>
              </>
            )}

            {runs.length > 0 && (
              <label className="inline-flex items-center gap-1.5 rounded-md border border-[#334155] bg-[#0E1223] px-2.5 py-1 text-xs text-[#F8FAFC]">
                <Calendar className="h-3.5 w-3.5 text-[#94A3B8]" aria-hidden="true" />
                <span className="sr-only">스캔 일자 선택</span>
                <select
                  value={selectedDate}
                  onChange={(e) => {
                    const next = runs.find((r) => r.scanDate === e.target.value);
                    setSelectedDate(e.target.value);
                    setSelectedCandidate(next?.top20[0] ?? next?.top50[0] ?? null);
                  }}
                  className="bg-transparent text-xs font-mono-num text-[#F8FAFC] focus:outline-none"
                >
                  {runs.map((r) => (
                    <option key={r.scanDate} value={r.scanDate} className="bg-[#0E1223]">
                      {r.scanDate}
                    </option>
                  ))}
                </select>
              </label>
            )}

            <button
              type="button"
              onClick={() => setShowSettings((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#334155] bg-[#0E1223] px-2.5 py-1.5 text-xs text-[#F8FAFC] hover:bg-[#1E293B] transition-colors"
              aria-expanded={showSettings}
            >
              <Settings2 className="h-3.5 w-3.5 text-[#38BDF8]" aria-hidden="true" />
              <span>사이징 설정</span>
            </button>

            <button
              type="button"
              onClick={handleSignOut}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#334155] bg-[#0E1223] px-2.5 py-1.5 text-xs text-[#94A3B8] hover:text-[#F8FAFC] hover:bg-[#1E293B] transition-colors"
              aria-label="로그아웃"
            >
              <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">로그아웃</span>
            </button>
          </div>
        </div>

        {/* Collapsible Position Sizing Bar */}
        {showSettings && (
          <div className="border-t border-[#334155] bg-[#0E1223]">
            <div className="mx-auto max-w-[1440px] px-4 py-3 flex flex-wrap items-end gap-4 text-xs">
              <label className="space-y-1">
                <span className="block text-[#94A3B8]">총자산 (KRW)</span>
                <input
                  type="number"
                  step={1_000_000}
                  value={settings.totalEquityKrw}
                  onChange={(e) =>
                    setSettings((s) => ({ ...s, totalEquityKrw: Number(e.target.value) || 0 }))
                  }
                  className="w-44 rounded-md border border-[#334155] bg-[#020617] px-2.5 py-1.5 font-mono-num text-[#F8FAFC]"
                />
              </label>
              <label className="space-y-1">
                <span className="block text-[#94A3B8]">1회 손실 허용 (%)</span>
                <input
                  type="number"
                  step={0.1}
                  min={0.1}
                  max={5}
                  value={Number((settings.riskPct * 100).toFixed(2))}
                  onChange={(e) =>
                    setSettings((s) => ({ ...s, riskPct: (Number(e.target.value) || 1) / 100 }))
                  }
                  className="w-28 rounded-md border border-[#334155] bg-[#020617] px-2.5 py-1.5 font-mono-num text-[#F8FAFC]"
                />
              </label>
              <label className="space-y-1">
                <span className="block text-[#94A3B8]">단일 포지션 상한 (%)</span>
                <input
                  type="number"
                  step={1}
                  min={1}
                  max={50}
                  value={Number((settings.maxPosPct * 100).toFixed(1))}
                  onChange={(e) =>
                    setSettings((s) => ({ ...s, maxPosPct: (Number(e.target.value) || 10) / 100 }))
                  }
                  className="w-28 rounded-md border border-[#334155] bg-[#020617] px-2.5 py-1.5 font-mono-num text-[#F8FAFC]"
                />
              </label>
              <button
                type="button"
                onClick={handleSaveSettings}
                disabled={savingSettings}
                className="rounded-md bg-[#22C55E] px-4 py-1.5 font-semibold text-[#0F172A] hover:bg-[#16A34A] disabled:opacity-60 transition-colors"
              >
                {savingSettings ? "저장 중..." : "Firestore에 저장"}
              </button>
            </div>
          </div>
        )}
      </header>

      <main className="mx-auto max-w-[1440px] px-4 py-5 space-y-5">
        {runsError && (
          <div role="alert" className="rounded-xl border border-[#EF4444]/50 bg-[#EF4444]/10 p-4 text-xs text-[#FCA5A5]">
            {runsError}
          </div>
        )}

        {runsLoading ? (
          <div className="rounded-xl border border-[#334155] bg-[#0E1223] p-12 text-center text-sm text-[#94A3B8]">
            Firestore에서 최신 스크리닝 결과를 불러오는 중...
          </div>
        ) : !currentRun ? (
          <div className="rounded-xl border border-[#334155] bg-[#0E1223] p-8 space-y-3">
            <div className="flex items-center gap-2 text-base font-semibold text-[#F8FAFC]">
              <ShieldCheck className="h-5 w-5 text-[#22C55E]" aria-hidden="true" />
              <span>아직 적재된 스크리닝 데이터가 없습니다</span>
            </div>
            <p className="text-xs text-[#94A3B8] leading-relaxed">
              GitHub Actions(<code className="font-mono-num text-[#7DD3FC]">Daily RichSheet v2 Screener</code>)를 수동 실행하거나, 로컬에서{" "}
              <code className="font-mono-num text-[#7DD3FC]">python -m screener.publish_firestore</code>를 실행하면 오늘의 650종목 스캔 결과가 자동으로 표시됩니다.
            </p>
          </div>
        ) : (
          <>
            {/* RISK_OFF Warning Banner */}
            {(currentRun.usRegime === "RISK_OFF" || currentRun.krRegime === "RISK_OFF") && (
              <div
                role="alert"
                className="rounded-xl border border-[#EF4444]/50 bg-[#EF4444]/10 px-4 py-3 flex items-center gap-3 text-xs text-[#FCA5A5]"
              >
                <AlertTriangle className="h-4 w-4 text-[#EF4444] shrink-0" aria-hidden="true" />
                <span>
                  <strong className="text-[#F87171]">RISK_OFF 시장 국면 감지:</strong> 신규 진입은 보류 권고되며, 모든 권장 수량은 축소 배수(0.25x)로 보수적 산출되었습니다.
                </span>
              </div>
            )}

            {/* KPI Strip */}
            <section aria-label="스캔 요약 지표" className="grid grid-cols-2 sm:grid-cols-5 gap-3">
              <div className="rounded-xl border border-[#334155] bg-[#0E1223] p-3.5">
                <div className="text-[11px] text-[#94A3B8]">스캔 유니버스</div>
                <div className="mt-1 text-xl font-bold font-mono-num text-[#F8FAFC]">
                  {currentRun.universeCount.toLocaleString("ko-KR")}
                </div>
                <div className="text-[10px] text-[#64748B] font-mono-num">
                  US {currentRun.usCount} · KR {currentRun.krCount}
                </div>
              </div>
              <div className="rounded-xl border border-[#334155] bg-[#0E1223] p-3.5">
                <div className="text-[11px] text-[#94A3B8]">정배열 통과</div>
                <div className="mt-1 text-xl font-bold font-mono-num text-[#38BDF8]">
                  {currentRun.passedCount}
                </div>
                <div className="text-[10px] text-[#64748B] font-mono-num">
                  소요 {currentRun.elapsedSec}s
                </div>
              </div>
              <div className="rounded-xl border border-[#22C55E]/30 bg-[#0E1223] p-3.5">
                <div className="text-[11px] text-[#86EFAC]">BREAKOUT (돌파)</div>
                <div className="mt-1 text-xl font-bold font-mono-num text-[#4ADE80]">
                  {signalCounts.breakout}
                </div>
                <div className="text-[10px] text-[#64748B]">거래량 1.2x+ 확정</div>
              </div>
              <div className="rounded-xl border border-[#F59E0B]/30 bg-[#0E1223] p-3.5">
                <div className="text-[11px] text-[#FDE68A]">WATCH (돌파 임박)</div>
                <div className="mt-1 text-xl font-bold font-mono-num text-[#FBBF24]">
                  {signalCounts.watch}
                </div>
                <div className="text-[10px] text-[#64748B]">박스 상단 -3% 이내</div>
              </div>
              <div className="rounded-xl border border-[#38BDF8]/30 bg-[#0E1223] p-3.5 col-span-2 sm:col-span-1">
                <div className="text-[11px] text-[#BAE6FD]">PULLBACK (눌림 지지)</div>
                <div className="mt-1 text-xl font-bold font-mono-num text-[#7DD3FC]">
                  {signalCounts.pullback}
                </div>
                <div className="text-[10px] text-[#64748B]">EMA 10&gt;20&gt;50</div>
              </div>
            </section>

            {/* AI Briefing Card */}
            <section aria-label="AI 종합 브리핑" className="rounded-xl border border-[#334155] bg-[#0E1223] p-4 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-semibold text-[#F8FAFC]">
                  <BrainCircuit className="h-4 w-4 text-[#22C55E]" aria-hidden="true" />
                  <span>AI 시장 &amp; 추천 TOP 20 종합 브리핑</span>
                </div>
                <span className="inline-flex items-center gap-1 rounded border border-[#334155] bg-[#1A1E2F] px-2 py-0.5 text-[10px] font-mono-num text-[#94A3B8]">
                  <Sparkles className="h-3 w-3 text-[#38BDF8]" aria-hidden="true" />
                  {currentRun.aiSource}
                </span>
              </div>
              <p className="text-xs leading-relaxed text-[#CBD5E1] whitespace-pre-line">
                {currentRun.aiBriefing}
              </p>
            </section>

            {/* Filter & Tab Controls */}
            <section className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <div className="inline-flex rounded-lg border border-[#334155] bg-[#0E1223] p-1">
                  <button
                    type="button"
                    onClick={() => setTab("TOP20")}
                    className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                      tab === "TOP20"
                        ? "bg-[#22C55E] text-[#0F172A]"
                        : "text-[#94A3B8] hover:text-[#F8FAFC]"
                    }`}
                  >
                    추천 TOP 20 (AI 의견)
                  </button>
                  <button
                    type="button"
                    onClick={() => setTab("TOP50")}
                    className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                      tab === "TOP50"
                        ? "bg-[#22C55E] text-[#0F172A]"
                        : "text-[#94A3B8] hover:text-[#F8FAFC]"
                    }`}
                  >
                    전체 TOP 50
                  </button>
                </div>

                <div className="inline-flex rounded-lg border border-[#334155] bg-[#0E1223] p-1 text-xs">
                  {(["ALL", "US", "KR"] as const).map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => setMarketFilter(m)}
                      className={`rounded px-2.5 py-1 font-mono-num transition-colors ${
                        marketFilter === m
                          ? "bg-[#1E293B] text-[#F8FAFC] font-semibold"
                          : "text-[#94A3B8] hover:text-[#F8FAFC]"
                      }`}
                    >
                      {m}
                    </button>
                  ))}
                </div>

                <div className="inline-flex rounded-lg border border-[#334155] bg-[#0E1223] p-1 text-xs">
                  {(["ALL", "BREAKOUT", "WATCH", "TREND_PULLBACK"] as const).map((s) => (
                    <button
                      key={s}
                      type="button"
                      onClick={() => setSignalFilter(s)}
                      className={`rounded px-2.5 py-1 transition-colors ${
                        signalFilter === s
                          ? "bg-[#1E293B] text-[#F8FAFC] font-semibold"
                          : "text-[#94A3B8] hover:text-[#F8FAFC]"
                      }`}
                    >
                      {s === "ALL" ? "전체신호" : s === "TREND_PULLBACK" ? "PULLBACK" : s}
                    </button>
                  ))}
                </div>
              </div>

              <label className="relative w-full sm:w-64">
                <Search className="h-3.5 w-3.5 text-[#94A3B8] absolute left-3 top-1/2 -translate-y-1/2" aria-hidden="true" />
                <span className="sr-only">종목 코드 또는 종목명 검색</span>
                <input
                  type="search"
                  value={searchText}
                  onChange={(e) => setSearchText(e.target.value)}
                  placeholder="종목코드 / 종목명 검색..."
                  className="w-full rounded-lg border border-[#334155] bg-[#0E1223] pl-8 pr-3 py-1.5 text-xs text-[#F8FAFC] placeholder:text-[#64748B]"
                />
              </label>
            </section>

            {/* Master-Detail Workspace */}
            <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
              <div className="xl:col-span-7">
                <ScreenerTable
                  items={filteredItems}
                  selectedTicker={selectedCandidate?.ticker ?? null}
                  onSelect={setSelectedCandidate}
                  settings={settings}
                  usdkrw={currentRun.usdkrw}
                  usFactor={currentRun.usFactor}
                  krFactor={currentRun.krFactor}
                  sortKey={sortKey}
                  sortAsc={sortAsc}
                  onSort={handleSort}
                />
              </div>
              <div className="xl:col-span-5 xl:sticky xl:top-20">
                <DetailPanel
                  candidate={selectedCandidate}
                  bars={chartBars}
                  chartLoading={chartLoading}
                  settings={settings}
                  usdkrw={currentRun.usdkrw}
                  regimeFactor={
                    selectedCandidate?.market === "KR" ? currentRun.krFactor : currentRun.usFactor
                  }
                />
              </div>
            </div>
          </>
        )}
      </main>
    </div>
  );
}
