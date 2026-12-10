import { useCallback, useEffect, useMemo, useState } from "react";
import { onAuthStateChanged, signInWithPopup, signOut, type User } from "firebase/auth";
import {
  collection,
  deleteDoc,
  doc,
  getDoc,
  getDocs,
  limit,
  onSnapshot,
  orderBy,
  query,
  serverTimestamp,
  setDoc,
} from "firebase/firestore";
import {
  Activity,
  AlertTriangle,
  BrainCircuit,
  Briefcase,
  Calendar,
  FileSearch,
  Flame,
  Layers,
  LogOut,
  Search,
  Settings2,
  ShieldCheck,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { auth, db, googleProvider, OWNER_EMAIL } from "./lib/firebase";
import { buildDeepAnalysisPrompt } from "./lib/deepAnalysisPrompt";
import { calcPositionSizing, formatPrice, normalizeTicker } from "./lib/sizing";
import type {
  Candidate,
  ChartBar,
  DeepAnalysisReport,
  MarketCode,
  MarketRegime,
  PortfolioPosition,
  ScreenerRun,
  SignalType,
  TickerProfile,
  UserSettings,
  WatchlistItem,
} from "./types";
import { AuthGate } from "./components/AuthGate";
import { ScreenerTable, type SortKey } from "./components/ScreenerTable";
import { DetailPanel } from "./components/DetailPanel";
import { DeepAnalysisDrawer } from "./components/DeepAnalysisDrawer";
import { PortfolioView } from "./components/PortfolioView";
import { PortfolioModal } from "./components/PortfolioModal";

type ActiveTab = "TOP20" | "TOP50" | "ALIGNED" | "EARLY" | "PORTFOLIO";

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

  const [tab, setTab] = useState<ActiveTab>("TOP20");
  const [marketFilter, setMarketFilter] = useState<"ALL" | MarketCode>("ALL");
  const [signalFilter, setSignalFilter] = useState<"ALL" | SignalType>("ALL");
  const [searchText, setSearchText] = useState("");
  const [sortKey, setSortKey] = useState<SortKey>("rank");
  const [sortAsc, setSortAsc] = useState(true);

  const [selectedCandidate, setSelectedCandidate] = useState<Candidate | null>(null);
  const [chartBars, setChartBars] = useState<ChartBar[]>([]);
  const [chartLoading, setChartLoading] = useState(false);

  const [positions, setPositions] = useState<PortfolioPosition[]>([]);
  const [watchlist, setWatchlist] = useState<WatchlistItem[]>([]);
  const [tickerProfiles, setTickerProfiles] = useState<Record<string, TickerProfile>>({});
  const [deepReportsByTicker, setDeepReportsByTicker] = useState<Record<string, DeepAnalysisReport>>({});
  const [deepDrawerOpen, setDeepDrawerOpen] = useState(false);
  const [copiedDeepPrompt, setCopiedDeepPrompt] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [modalCandidate, setModalCandidate] = useState<Candidate | null>(null);
  const [modalExisting, setModalExisting] = useState<PortfolioPosition | null>(null);
  const [modalRecQty, setModalRecQty] = useState<number | undefined>(undefined);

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
        const q = query(collection(db, "screener_runs"), orderBy("scanDate", "desc"), limit(30));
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

      try {
        const pSnap = await getDocs(collection(db, "user_portfolios", user.uid, "positions"));
        if (!cancelled) {
          const loaded: PortfolioPosition[] = pSnap.docs.map((d) => {
            const raw = d.data();
            return {
              ticker: String(raw.ticker ?? d.id),
              name: String(raw.name ?? raw.ticker ?? d.id),
              market: raw.market === "KR" ? "KR" : "US",
              avgPrice: Number(raw.avgPrice) || 0,
              quantity: Number(raw.quantity) || 0,
              buyDate: String(raw.buyDate ?? ""),
              signal: String(raw.signal ?? "MANUAL"),
              stop1: Number(raw.stop1) || 0,
              stop2: Number(raw.stop2) || 0,
              target2r: Number(raw.target2r) || 0,
              memo: String(raw.memo ?? ""),
            };
          });
          loaded.sort((a, b) => b.buyDate.localeCompare(a.buyDate) || a.ticker.localeCompare(b.ticker));
          setPositions(loaded);
        }
      } catch {
        // Ignore if rules not deployed yet or collection empty
      }

      try {
        const wSnap = await getDocs(collection(db, "user_watchlists", user.uid, "items"));
        if (!cancelled) {
          const loadedWatch: WatchlistItem[] = wSnap.docs.map((d) => {
            const raw = d.data();
            return {
              ticker: String(raw.ticker ?? d.id),
              name: String(raw.name ?? raw.ticker ?? d.id),
              market: raw.market === "KR" ? "KR" : "US",
              addedAt: raw.addedAt,
            };
          });
          setWatchlist(loadedWatch);
        }
      } catch {
        // Ignore if rules not deployed yet or watchlist empty
      }

      try {
        const profSnap = await getDoc(doc(db, "metadata", "ticker_profiles"));
        if (profSnap.exists() && !cancelled) {
          const rawProfiles = profSnap.data().profiles;
          if (rawProfiles && typeof rawProfiles === "object") {
            setTickerProfiles(rawProfiles as Record<string, TickerProfile>);
          }
        }
      } catch {
        // Ignore if metadata/ticker_profiles not created yet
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

  const enrichCandidate = useCallback(
    (c: Candidate): Candidate => {
      const prof = tickerProfiles[normalizeTicker(c.ticker)];
      if (!prof) return c;
      return {
        ...c,
        sector: prof.sector || c.sector,
        company_desc: prof.desc || c.company_desc,
      };
    },
    [tickerProfiles],
  );

  const knownCandidates = useMemo(() => {
    if (!currentRun) return [];
    return [
      ...currentRun.top50,
      ...(currentRun.alignedBreakouts ?? []),
      ...(currentRun.earlyBreakouts ?? []),
    ].map(enrichCandidate);
  }, [currentRun, enrichCandidate]);

  const candidateMap = useMemo(() => {
    const map = new Map<string, Candidate>();
    for (const c of knownCandidates) {
      map.set(normalizeTicker(c.ticker), c);
    }
    return map;
  }, [knownCandidates]);

  const holdingByTicker = useMemo(() => {
    const map = new Map<string, PortfolioPosition>();
    for (const p of positions) {
      map.set(normalizeTicker(p.ticker), p);
    }
    return map;
  }, [positions]);

  const ownedTickers = useMemo(() => new Set(holdingByTicker.keys()), [holdingByTicker]);
  const watchlistTickers = useMemo(
    () => new Set(watchlist.map((w) => normalizeTicker(w.ticker))),
    [watchlist],
  );
  const deepReportTickers = useMemo(() => {
    const s = new Set<string>(Object.keys(deepReportsByTicker));
    for (const t of currentRun?.deepReportTickers ?? []) {
      s.add(normalizeTicker(t));
    }
    return s;
  }, [deepReportsByTicker, currentRun]);

  const aiTop3Cards = useMemo(() => {
    if (!currentRun) return [];
    const results: Array<{
      ticker: string;
      reason: string;
      source: string;
      candidate: Candidate;
      deepReport: DeepAnalysisReport | null;
    }> = [];
    const seen = new Set<string>();

    for (const pick of currentRun.aiTop3 ?? []) {
      const key = normalizeTicker(pick.ticker);
      const cand = candidateMap.get(key);
      if (!cand || seen.has(key)) continue;
      seen.add(key);
      results.push({
        ticker: cand.ticker,
        reason: pick.reason || cand.ai_summary || cand.ai_opinion || "",
        source: pick.source ?? "quant",
        candidate: cand,
        deepReport: deepReportsByTicker[key] ?? null,
      });
      if (results.length >= 3) break;
    }

    if (results.length < 3) {
      const gradeRank = (g?: string) => (g?.includes("★★★") ? 3 : g?.includes("★★") ? 2 : g?.includes("★") ? 1 : 0);
      const sorted = [...currentRun.top20].sort(
        (a, b) =>
          gradeRank(b.ai_grade) - gradeRank(a.ai_grade) ||
          Number(b.ai_score ?? 0) - Number(a.ai_score ?? 0) ||
          a.rank - b.rank,
      );
      for (const rawCand of sorted) {
        const cand = enrichCandidate(rawCand);
        const key = normalizeTicker(cand.ticker);
        if (seen.has(key)) continue;
        seen.add(key);
        results.push({
          ticker: cand.ticker,
          reason: cand.ai_summary || cand.ai_opinion || "",
          source: cand.ai_source ?? "quant",
          candidate: cand,
          deepReport: deepReportsByTicker[key] ?? null,
        });
        if (results.length >= 3) break;
      }
    }
    return results;
  }, [currentRun, candidateMap, deepReportsByTicker, enrichCandidate]);

  const enrichedSelectedCandidate = useMemo(
    () => (selectedCandidate ? enrichCandidate(selectedCandidate) : null),
    [selectedCandidate, enrichCandidate],
  );

  // Real-time subscription to deep_reports for the selected scanDate
  useEffect(() => {
    if (!isOwner || !currentRun?.scanDate) {
      setDeepReportsByTicker({});
      return;
    }
    const q = collection(db, "screener_runs", currentRun.scanDate, "deep_reports");
    const unsub = onSnapshot(
      q,
      (snap) => {
        const next: Record<string, DeepAnalysisReport> = {};
        snap.docs.forEach((d) => {
          const data = d.data() as DeepAnalysisReport;
          next[normalizeTicker(data.ticker || d.id)] = data;
        });
        setDeepReportsByTicker(next);
      },
      () => {
        setDeepReportsByTicker({});
      },
    );
    return () => unsub();
  }, [isOwner, currentRun?.scanDate]);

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
        const safeId = normalizeTicker(selectedCandidate.ticker);
        const ref = doc(db, "screener_runs", currentRun.scanDate, "charts", safeId);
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
    if (!currentRun || tab === "PORTFOLIO") return [];
    const base =
      tab === "TOP20"
        ? currentRun.top20
        : tab === "TOP50"
          ? currentRun.top50
          : tab === "ALIGNED"
            ? (currentRun.alignedBreakouts ?? [])
            : (currentRun.earlyBreakouts ?? []);
    const q = searchText.trim().toLowerCase();

    const list = base.filter((c) => {
      if (marketFilter !== "ALL" && c.market !== marketFilter) return false;
      if (signalFilter !== "ALL" && c.signal !== signalFilter) return false;
      if (
        q &&
        !c.ticker.toLowerCase().includes(q) &&
        !c.name.toLowerCase().includes(q) &&
        !(c.sector ?? "").toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });

    return [...list].sort((a, b) => {
      const av = Number(a[sortKey] ?? 0);
      const bv = Number(b[sortKey] ?? 0);
      return sortAsc ? av - bv : bv - av;
    }).map(enrichCandidate);
  }, [currentRun, tab, marketFilter, signalFilter, searchText, sortKey, sortAsc, enrichCandidate]);

  const signalCounts = useMemo(() => {
    const src = currentRun?.top50 ?? [];
    const alignedSrc = currentRun?.alignedBreakouts ?? [];
    const earlySrc = currentRun?.earlyBreakouts ?? [];
    return {
      breakout: src.filter((c) => c.signal === "BREAKOUT").length,
      surge: src.filter((c) => c.signal === "MOMENTUM_SURGE").length,
      watch: src.filter((c) => c.signal === "WATCH").length,
      pullback: src.filter((c) => c.signal === "TREND_PULLBACK").length,
      aligned: alignedSrc.length,
      early: earlySrc.length,
    };
  }, [currentRun]);

  const positionToCandidate = (pos: PortfolioPosition): Candidate => {
    const key = normalizeTicker(pos.ticker);
    const existing = candidateMap.get(key);
    if (existing) return existing;
    const snap = currentRun?.priceMap?.[key];
    const portOp = currentRun?.portfolioOpinions?.[key];
    const close = snap?.close ?? pos.avgPrice;
    return enrichCandidate({
      rank: 0,
      market: pos.market,
      ticker: pos.ticker,
      name: pos.name,
      signal:
        pos.signal === "BREAKOUT" ||
        pos.signal === "MOMENTUM_SURGE" ||
        pos.signal === "WATCH" ||
        pos.signal === "TREND_PULLBACK" ||
        pos.signal === "ALIGNED_10D" ||
        pos.signal === "EARLY_1W" ||
        pos.signal === "EARLY_1M"
          ? pos.signal
          : "WATCH",
      close,
      entry: pos.avgPrice,
      stop_1: pos.stop1,
      stop_2: pos.stop2,
      target_2r: pos.target2r,
      rec_qty: pos.quantity,
      vol_ratio: 1.0,
      ret60_pct: pos.avgPrice > 0 ? Number((((close - pos.avgPrice) / pos.avgPrice) * 100).toFixed(1)) : 0,
      box_range_pct: 0,
      ai_grade: portOp?.grade,
      ai_summary: portOp?.summary,
      ai_catalyst: portOp?.catalyst,
      ai_risk: portOp?.risk,
      ai_source: portOp?.ai_source,
      news_headlines: portOp?.news_headlines,
      ai_opinion:
        pos.memo ||
        portOp?.opinion ||
        "내 포트폴리오 등록 종목입니다. 다음 일일 스크리너 실행 시 최신 종가·EMA 및 140일 일봉 차트가 자동 연동됩니다.",
    });
  };

  const handleTabChange = (nextTab: ActiveTab) => {
    setTab(nextTab);
    setSignalFilter("ALL");
    if (!currentRun) return;
    if (nextTab === "TOP20") {
      setSelectedCandidate(currentRun.top20[0] ?? null);
    } else if (nextTab === "TOP50") {
      setSelectedCandidate(currentRun.top50[0] ?? null);
    } else if (nextTab === "ALIGNED") {
      setSelectedCandidate((currentRun.alignedBreakouts ?? [])[0] ?? null);
    } else if (nextTab === "EARLY") {
      setSelectedCandidate((currentRun.earlyBreakouts ?? [])[0] ?? null);
    } else if (nextTab === "PORTFOLIO" && positions.length > 0) {
      setSelectedCandidate(positionToCandidate(positions[0]));
    }
  };

  const handleOpenBuyFromCandidate = (c: Candidate, recQty: number) => {
    const existing = holdingByTicker.get(normalizeTicker(c.ticker)) ?? null;
    setModalCandidate(c);
    setModalExisting(existing);
    setModalRecQty(recQty);
    setModalOpen(true);
  };

  const handleOpenManualAdd = () => {
    setModalCandidate(null);
    setModalExisting(null);
    setModalRecQty(undefined);
    setModalOpen(true);
  };

  const handleOpenEditPosition = (pos: PortfolioPosition) => {
    setModalCandidate(null);
    setModalExisting(pos);
    setModalRecQty(undefined);
    setModalOpen(true);
  };

  const handleSavePosition = async (pos: PortfolioPosition) => {
    if (!user) return;
    const docId = normalizeTicker(pos.ticker);
    const normalized: PortfolioPosition = { ...pos, ticker: docId };
    await setDoc(doc(db, "user_portfolios", user.uid, "positions", docId), {
      ...normalized,
      updatedAt: serverTimestamp(),
    });
    setPositions((prev) => {
      const rest = prev.filter((p) => normalizeTicker(p.ticker) !== docId);
      const next = [normalized, ...rest];
      next.sort((a, b) => b.buyDate.localeCompare(a.buyDate) || a.ticker.localeCompare(b.ticker));
      return next;
    });
    if (tab === "PORTFOLIO" || selectedCandidate?.ticker === docId) {
      setSelectedCandidate(positionToCandidate(normalized));
    }
  };

  const handleDeletePosition = async (ticker: string) => {
    if (!user) return;
    const docId = normalizeTicker(ticker);
    await deleteDoc(doc(db, "user_portfolios", user.uid, "positions", docId));
    setPositions((prev) => prev.filter((p) => normalizeTicker(p.ticker) !== docId));
  };

  const handleToggleWatchlist = async (c: Candidate) => {
    if (!user) return;
    const docId = normalizeTicker(c.ticker);
    const exists = watchlistTickers.has(docId);
    const ref = doc(db, "user_watchlists", user.uid, "items", docId);
    if (exists) {
      await deleteDoc(ref);
      setWatchlist((prev) => prev.filter((w) => normalizeTicker(w.ticker) !== docId));
      return;
    }
    if (watchlist.length >= 10) return;
    const nextItem: WatchlistItem = {
      ticker: docId,
      name: c.name || docId,
      market: c.market,
    };
    await setDoc(ref, {
      ...nextItem,
      addedAt: serverTimestamp(),
    });
    setWatchlist((prev) => [nextItem, ...prev.filter((w) => normalizeTicker(w.ticker) !== docId)]);
  };

  const handleCopyDeepPrompt = async () => {
    if (!enrichedSelectedCandidate || !currentRun) return;
    const regime = enrichedSelectedCandidate.market === "KR" ? currentRun.krRegime : currentRun.usRegime;
    const regimeFactor = enrichedSelectedCandidate.market === "KR" ? currentRun.krFactor : currentRun.usFactor;
    const holding = holdingByTicker.get(normalizeTicker(enrichedSelectedCandidate.ticker)) ?? null;
    const prompt = buildDeepAnalysisPrompt({
      candidate: enrichedSelectedCandidate,
      bars: chartBars,
      settings,
      usdkrw: currentRun.usdkrw,
      regime,
      regimeFactor,
      holding,
    });
    try {
      await navigator.clipboard.writeText(prompt);
      setCopiedDeepPrompt(true);
      window.setTimeout(() => setCopiedDeepPrompt(false), 2000);
    } catch {
      // Clipboard API blocked in non-secure context
    }
  };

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
                <h1 className="text-base font-bold tracking-tight">Triple EMA Ignition</h1>
                <span className="rounded border border-[#334155] bg-[#0E1223] px-1.5 py-0.5 text-[10px] font-mono-num text-[#94A3B8]">
                  EMA 10·20·50
                </span>
              </div>
              <p className="text-[11px] text-[#94A3B8]">
                부자시트 v2 · S&amp;P500 · NASDAQ100 · ETF · KOSPI 50 3중 이평선 돌파 스크리너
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
            <section aria-label="스캔 요약 지표" className="grid grid-cols-2 sm:grid-cols-6 gap-3">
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
                <div className="text-[11px] text-[#86EFAC]">BREAKOUT · 급등돌파</div>
                <div className="mt-1 text-xl font-bold font-mono-num text-[#4ADE80]">
                  {signalCounts.breakout + signalCounts.surge}
                </div>
                <div className="text-[10px] text-[#64748B] font-mono-num">
                  {signalCounts.surge > 0
                    ? `돌파 ${signalCounts.breakout} · 급등 ${signalCounts.surge}`
                    : "거래량 1.2x+ 확정"}
                </div>
              </div>
              <div className="rounded-xl border border-[#F59E0B]/30 bg-[#0E1223] p-3.5">
                <div className="text-[11px] text-[#FDE68A]">WATCH (돌파 임박)</div>
                <div className="mt-1 text-xl font-bold font-mono-num text-[#FBBF24]">
                  {signalCounts.watch}
                </div>
                <div className="text-[10px] text-[#64748B]">박스 상단 -3% 이내</div>
              </div>
              <div className="rounded-xl border border-[#38BDF8]/30 bg-[#0E1223] p-3.5">
                <div className="text-[11px] text-[#BAE6FD]">PULLBACK (눌림 지지)</div>
                <div className="mt-1 text-xl font-bold font-mono-num text-[#7DD3FC]">
                  {signalCounts.pullback}
                </div>
                <div className="text-[10px] text-[#64748B]">EMA 10&gt;20&gt;50</div>
              </div>
              <div className="rounded-xl border border-[#F43F5E]/35 bg-[#0E1223] p-3.5">
                <div className="text-[11px] text-[#FDA4AF]">선제 돌파 (1W·1M)</div>
                <div className="mt-1 text-xl font-bold font-mono-num text-[#FB7185]">
                  {currentRun.earlyCount ?? signalCounts.early}
                </div>
                <div className="text-[10px] text-[#64748B]">초입 전환 · 0.5x 리스크</div>
              </div>
            </section>

            {/* AI Briefing Card */}
            <section aria-label="AI 종합 브리핑" className="rounded-xl border border-[#334155] bg-[#0E1223] p-4 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-semibold text-[#F8FAFC]">
                  <BrainCircuit className="h-4 w-4 text-[#22C55E]" aria-hidden="true" />
                  <span>AI 시장 &amp; 추천 TOP 20 종합 브리핑</span>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {currentRun.aiCoverage && currentRun.aiSource.startsWith("Gemini") && (
                    <span className="inline-flex items-center rounded border border-[#334155] bg-[#0F172A] px-2 py-0.5 text-[10px] font-mono-num text-[#94A3B8]">
                      TOP20 {currentRun.aiCoverage.top20} · 정배열 {currentRun.aiCoverage.aligned} · 선제{" "}
                      {currentRun.aiCoverage.early} · 보유 {currentRun.aiCoverage.portfolio}
                    </span>
                  )}
                  <span
                    className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[10px] font-mono-num ${
                      currentRun.aiSource.startsWith("Gemini")
                        ? "border-[#22C55E]/40 bg-[#22C55E]/10 text-[#86EFAC]"
                        : "border-[#F59E0B]/40 bg-[#F59E0B]/10 text-[#FCD34D]"
                    }`}
                  >
                    <Sparkles className="h-3 w-3" aria-hidden="true" />
                    {currentRun.aiSource}
                  </span>
                </div>
              </div>
              <p className="text-xs leading-relaxed text-[#CBD5E1] whitespace-pre-line">
                {currentRun.aiBriefing}
              </p>
              {currentRun.aiFallbackReason && (
                <div className="rounded-md border border-[#F59E0B]/30 bg-[#F59E0B]/10 px-2.5 py-1.5 text-[11px] text-[#FDE68A]">
                  폴백 사유: {currentRun.aiFallbackReason} — GitHub Actions Secrets(GEMINI_API_KEY) 확인 후 수동 실행하면 Gemini 분석이 활성화됩니다.
                </div>
              )}

              {aiTop3Cards.length > 0 && (
                <div className="pt-2.5 border-t border-[#334155]/70 space-y-2">
                  <div className="flex items-center justify-between text-[11px] text-[#94A3B8]">
                    <span className="font-semibold text-[#E2E8F0]">AI 최우선 TOP 3 픽</span>
                    <span className="font-mono-num text-[10px]">
                      {currentRun.aiTop3?.some((p) => p.source === "gemini")
                        ? "1차 AI 선별 → 2차 심층 검증 연동"
                        : "정량 점수 상위 3선"}
                    </span>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                    {aiTop3Cards.map((item, idx) => {
                      const c = item.candidate;
                      const dr = item.deepReport;
                      const isSel = selectedCandidate?.ticker === c.ticker;
                      const verdictClass =
                        dr?.verdict === "GO"
                          ? "border-[#22C55E]/45 bg-[#22C55E]/15 text-[#4ADE80]"
                          : dr?.verdict === "SKIP"
                            ? "border-[#EF4444]/45 bg-[#EF4444]/15 text-[#F87171]"
                            : "border-[#F59E0B]/45 bg-[#F59E0B]/15 text-[#FBBF24]";
                      return (
                        <div
                          key={c.ticker}
                          role="button"
                          tabIndex={0}
                          title={c.company_desc || c.name}
                          onClick={() => setSelectedCandidate(c)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              setSelectedCandidate(c);
                            }
                          }}
                          className={`rounded-lg border p-3 text-left transition-colors cursor-pointer space-y-1.5 ${
                            isSel
                              ? "border-[#22C55E]/70 bg-[#1A233A]"
                              : "border-[#334155] bg-[#13182B] hover:border-[#475569] hover:bg-[#171E35]"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-1.5 min-w-0">
                              <span className="font-mono-num text-[11px] font-bold text-[#22C55E]">
                                #{idx + 1}
                              </span>
                              <span className="rounded bg-[#1E293B] px-1 py-0.5 text-[9px] font-mono-num text-[#7DD3FC]">
                                {c.market}
                              </span>
                              <span className="font-mono-num text-xs font-bold text-[#F8FAFC] truncate">
                                {c.ticker}
                              </span>
                              <span className="text-[11px] text-[#94A3B8] truncate">
                                {c.name}
                                {c.sector ? ` · ${c.sector}` : ""}
                              </span>
                            </div>
                            {dr ? (
                              <span
                                className={`shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-mono-num font-bold ${verdictClass}`}
                              >
                                {dr.verdict} {dr.confidence}
                              </span>
                            ) : (
                              c.ai_grade &&
                              c.ai_grade !== "-" && (
                                <span className="shrink-0 text-[10px] text-[#FBBF24] font-mono-num">
                                  {c.ai_grade.split(" ")[0]}
                                </span>
                              )
                            )}
                          </div>

                          <p className="text-[11px] leading-snug text-[#CBD5E1] line-clamp-2">
                            {dr?.thesis || item.reason}
                          </p>

                          <div className="pt-1 flex items-center justify-between gap-2 text-[10px] font-mono-num text-[#94A3B8]">
                            <span className="truncate">
                              진입 {formatPrice(c.entry, c.market)} · 손절 {formatPrice(c.stop_1, c.market)} · 2R{" "}
                              {formatPrice(c.target_2r, c.market)}
                            </span>
                            {dr && (
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setSelectedCandidate(c);
                                  setDeepDrawerOpen(true);
                                }}
                                className="shrink-0 inline-flex items-center gap-1 rounded border border-[#38BDF8]/40 bg-[#38BDF8]/15 px-1.5 py-0.5 text-[10px] font-semibold text-[#7DD3FC] hover:bg-[#38BDF8]/25 cursor-pointer"
                              >
                                <FileSearch className="h-2.5 w-2.5" aria-hidden="true" />
                                <span>심층</span>
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </section>

            {/* Filter & Tab Controls */}
            <section className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <div className="inline-flex flex-wrap rounded-lg border border-[#334155] bg-[#0E1223] p-1 gap-0.5">
                  <button
                    type="button"
                    onClick={() => handleTabChange("TOP20")}
                    className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                      tab === "TOP20"
                        ? "bg-[#22C55E] text-[#0F172A]"
                        : "text-[#94A3B8] hover:text-[#F8FAFC]"
                    }`}
                  >
                    추천 TOP 20
                  </button>
                  <button
                    type="button"
                    onClick={() => handleTabChange("TOP50")}
                    className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                      tab === "TOP50"
                        ? "bg-[#22C55E] text-[#0F172A]"
                        : "text-[#94A3B8] hover:text-[#F8FAFC]"
                    }`}
                  >
                    전체 TOP 50
                  </button>
                  <button
                    type="button"
                    onClick={() => handleTabChange("ALIGNED")}
                    className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                      tab === "ALIGNED"
                        ? "bg-[#06B6D4] text-[#0F172A]"
                        : "text-[#67E8F9] hover:text-[#F8FAFC]"
                    }`}
                  >
                    <Layers className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>정배열 돌파 ({signalCounts.aligned})</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => handleTabChange("EARLY")}
                    className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                      tab === "EARLY"
                        ? "bg-[#F43F5E] text-[#F8FAFC]"
                        : "text-[#FDA4AF] hover:text-[#F8FAFC]"
                    }`}
                  >
                    <Flame className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>선제 돌파 ({signalCounts.early})</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => handleTabChange("PORTFOLIO")}
                    className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                      tab === "PORTFOLIO"
                        ? "bg-[#A855F7] text-[#F8FAFC]"
                        : "text-[#D8B4FE] hover:text-[#F8FAFC]"
                    }`}
                  >
                    <Briefcase className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>내 포트폴리오 ({positions.length})</span>
                  </button>
                </div>

                <div className="inline-flex rounded-lg border border-[#334155] bg-[#0E1223] p-1 text-xs">
                  {(["ALL", "US", "KR"] as const).map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => setMarketFilter(m)}
                      className={`rounded px-2.5 py-1 font-mono-num transition-colors cursor-pointer ${
                        marketFilter === m
                          ? "bg-[#1E293B] text-[#F8FAFC] font-semibold"
                          : "text-[#94A3B8] hover:text-[#F8FAFC]"
                      }`}
                    >
                      {m}
                    </button>
                  ))}
                </div>

                {(tab === "TOP20" || tab === "TOP50") && (
                  <div className="inline-flex rounded-lg border border-[#334155] bg-[#0E1223] p-1 text-xs">
                    {(["ALL", "BREAKOUT", "MOMENTUM_SURGE", "WATCH", "TREND_PULLBACK"] as const).map((s) => (
                      <button
                        key={s}
                        type="button"
                        onClick={() => setSignalFilter(s)}
                        className={`rounded px-2.5 py-1 transition-colors cursor-pointer ${
                          signalFilter === s
                            ? "bg-[#1E293B] text-[#F8FAFC] font-semibold"
                            : "text-[#94A3B8] hover:text-[#F8FAFC]"
                        }`}
                      >
                        {s === "ALL"
                          ? "전체신호"
                          : s === "MOMENTUM_SURGE"
                            ? "급등돌파"
                            : s === "TREND_PULLBACK"
                              ? "PULLBACK"
                              : s}
                      </button>
                    ))}
                  </div>
                )}

                {tab === "EARLY" && (
                  <div className="inline-flex rounded-lg border border-[#334155] bg-[#0E1223] p-1 text-xs">
                    {(["ALL", "EARLY_1W", "EARLY_1M"] as const).map((s) => (
                      <button
                        key={s}
                        type="button"
                        onClick={() => setSignalFilter(s)}
                        className={`rounded px-2.5 py-1 transition-colors cursor-pointer ${
                          signalFilter === s
                            ? "bg-[#1E293B] text-[#F8FAFC] font-semibold"
                            : "text-[#94A3B8] hover:text-[#F8FAFC]"
                        }`}
                      >
                        {s === "ALL" ? "전체" : s === "EARLY_1W" ? "1주 돌파" : "1개월 전환"}
                      </button>
                    ))}
                  </div>
                )}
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

            {/* Aligned 10D Breakout Notice */}
            {tab === "ALIGNED" && (
              <div className="rounded-xl border border-[#06B6D4]/40 bg-[#06B6D4]/10 px-4 py-3 flex items-start gap-3 text-xs text-[#CFFAFE]">
                <Layers className="h-4 w-4 text-[#22D3EE] shrink-0 mt-0.5" aria-hidden="true" />
                <div className="space-y-1">
                  <div>
                    <strong className="text-[#67E8F9]">정배열 돌파 트랙 (3개월 무정배열 하락 후 최근 10거래일 내 EMA 10 &gt; 20 &gt; 50 신규 완성):</strong>{" "}
                    최근 3개월간 정배열 없이 하락 추세를 거치다 3대 이동평균선 정배열로 신규 전환해 주가가 그 위에 안착한 종목을 최신 완성순(1일차 우선)으로 모았습니다.
                  </div>
                  {currentRun.alignedBreakouts === undefined && (
                    <div className="text-[11px] text-[#FBBF24]">
                      현재 선택된 스캔 일자({currentRun.scanDate})는 정배열 돌파 트랙 도입 이전 데이터입니다. GitHub Actions 스크리너를 한 번 실행하면 자동 적재됩니다.
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Early Breakout Risk Notice */}
            {tab === "EARLY" && (
              <div className="rounded-xl border border-[#F43F5E]/40 bg-[#F43F5E]/10 px-4 py-3 flex items-start gap-3 text-xs text-[#FECDD3]">
                <Flame className="h-4 w-4 text-[#FB7185] shrink-0 mt-0.5" aria-hidden="true" />
                <div className="space-y-1">
                  <div>
                    <strong className="text-[#FDA4AF]">선제 돌파 트랙 (1주·1개월 내 3대 지지선 돌파/전환 추세):</strong>{" "}
                    정통 정배열 완성 전에 상승 초입을 포착하여 수익 극대화를 노리는 고위험·고수익 후보군입니다. 가짜 반등(Fakeout) 리스크를 제어하기 위해 모든 권장 수량은{" "}
                    <strong className="font-mono-num">기본 리스크의 0.5배(0.5x)</strong>로 산출됩니다.
                  </div>
                  {currentRun.earlyBreakouts === undefined && (
                    <div className="text-[11px] text-[#FBBF24]">
                      현재 선택된 스캔({currentRun.scanDate})은 선제 돌파 업데이트 이전에 생성된 데이터입니다. 다음 자동 스캔 또는 GitHub Actions 수동 실행 시 즉시 채워집니다.
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Master-Detail Workspace */}
            <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
              <div className="xl:col-span-7">
                {tab === "PORTFOLIO" ? (
                  <PortfolioView
                    positions={positions}
                    selectedTicker={selectedCandidate?.ticker ?? null}
                    onSelectPosition={(pos) => setSelectedCandidate(positionToCandidate(pos))}
                    onOpenManualAdd={handleOpenManualAdd}
                    onEditPosition={handleOpenEditPosition}
                    onDeletePosition={handleDeletePosition}
                    priceMap={currentRun.priceMap ?? {}}
                    candidateMap={candidateMap}
                    usdkrw={currentRun.usdkrw}
                    totalEquityKrw={settings.totalEquityKrw}
                    marketFilter={marketFilter}
                    searchText={searchText}
                    portfolioBriefing={currentRun.portfolioBriefing}
                    portfolioOpinions={currentRun.portfolioOpinions}
                  />
                ) : (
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
                    ownedTickers={ownedTickers}
                    deepReportTickers={deepReportTickers}
                    watchlistTickers={watchlistTickers}
                  />
                )}
              </div>
              <div className="xl:col-span-5 xl:sticky xl:top-20">
                <DetailPanel
                  candidate={enrichedSelectedCandidate}
                  bars={chartBars}
                  chartLoading={chartLoading}
                  settings={settings}
                  usdkrw={currentRun.usdkrw}
                  regimeFactor={
                    enrichedSelectedCandidate?.market === "KR" ? currentRun.krFactor : currentRun.usFactor
                  }
                  holding={
                    enrichedSelectedCandidate
                      ? (holdingByTicker.get(normalizeTicker(enrichedSelectedCandidate.ticker)) ?? null)
                      : null
                  }
                  portfolioOpinion={
                    enrichedSelectedCandidate
                      ? (currentRun.portfolioOpinions?.[normalizeTicker(enrichedSelectedCandidate.ticker)] ?? null)
                      : null
                  }
                  onOpenBuyModal={handleOpenBuyFromCandidate}
                  isWatchlisted={
                    enrichedSelectedCandidate
                      ? watchlistTickers.has(normalizeTicker(enrichedSelectedCandidate.ticker))
                      : false
                  }
                  watchlistFull={watchlist.length >= 10}
                  onToggleWatchlist={handleToggleWatchlist}
                  hasDeepReport={
                    enrichedSelectedCandidate
                      ? Boolean(deepReportsByTicker[normalizeTicker(enrichedSelectedCandidate.ticker)])
                      : false
                  }
                  deepReportVerdict={
                    enrichedSelectedCandidate
                      ? deepReportsByTicker[normalizeTicker(enrichedSelectedCandidate.ticker)]?.verdict
                      : undefined
                  }
                  onOpenDeepReport={() => setDeepDrawerOpen(true)}
                  onCopyDeepPrompt={handleCopyDeepPrompt}
                  copiedDeepPrompt={copiedDeepPrompt}
                />
              </div>
            </div>
          </>
        )}
      </main>

      <DeepAnalysisDrawer
        open={deepDrawerOpen}
        onClose={() => setDeepDrawerOpen(false)}
        report={
          enrichedSelectedCandidate
            ? (deepReportsByTicker[normalizeTicker(enrichedSelectedCandidate.ticker)] ?? null)
            : null
        }
        candidate={enrichedSelectedCandidate}
        onCopyPrompt={handleCopyDeepPrompt}
        copiedPrompt={copiedDeepPrompt}
        onOpenBuyModal={(c) => {
          if (!currentRun) return;
          const factor = c.market === "KR" ? currentRun.krFactor : currentRun.usFactor;
          const sizing = calcPositionSizing(c, settings, currentRun.usdkrw, factor);
          handleOpenBuyFromCandidate(c, sizing.recQty);
        }}
      />

      <PortfolioModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onSave={handleSavePosition}
        initialCandidate={modalCandidate}
        existingPosition={modalExisting}
        recommendedQty={modalRecQty}
        knownCandidates={knownCandidates}
        priceMap={currentRun?.priceMap ?? {}}
      />
    </div>
  );
}
