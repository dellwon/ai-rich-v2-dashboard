import { useEffect, useMemo, useState } from "react";
import { Calculator, PlusCircle, Sparkles, X } from "lucide-react";
import type { Candidate, MarketCode, PortfolioPosition, PriceSnapshot } from "../types";
import { formatPrice, normalizeTicker } from "../lib/sizing";

interface PortfolioModalProps {
  open: boolean;
  onClose: () => void;
  onSave: (pos: PortfolioPosition) => Promise<void>;
  initialCandidate?: Candidate | null;
  existingPosition?: PortfolioPosition | null;
  recommendedQty?: number;
  knownCandidates: Candidate[];
  priceMap: Record<string, PriceSnapshot>;
}

function todayIsoDate(): string {
  const now = new Date();
  const kst = new Date(now.getTime() + 9 * 60 * 60 * 1000);
  return kst.toISOString().slice(0, 10);
}

export function PortfolioModal({
  open,
  onClose,
  onSave,
  initialCandidate,
  existingPosition,
  recommendedQty,
  knownCandidates,
  priceMap,
}: PortfolioModalProps) {
  const [market, setMarket] = useState<MarketCode>("US");
  const [ticker, setTicker] = useState("");
  const [name, setName] = useState("");
  const [avgPrice, setAvgPrice] = useState<string>("");
  const [quantity, setQuantity] = useState<string>("");
  const [buyDate, setBuyDate] = useState<string>(todayIsoDate());
  const [signal, setSignal] = useState<string>("MANUAL");
  const [stop1, setStop1] = useState<string>("0");
  const [stop2, setStop2] = useState<string>("0");
  const [target2r, setTarget2r] = useState<string>("0");
  const [memo, setMemo] = useState<string>("");

  const [showAvgCalc, setShowAvgCalc] = useState(false);
  const [addPrice, setAddPrice] = useState<string>("");
  const [addQty, setAddQty] = useState<string>("");

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isLockedTicker = Boolean(existingPosition || initialCandidate);

  useEffect(() => {
    if (!open) return;
    setError(null);
    setShowAvgCalc(false);
    setAddPrice("");
    setAddQty("");

    if (existingPosition) {
      setMarket(existingPosition.market);
      setTicker(existingPosition.ticker);
      setName(existingPosition.name);
      setAvgPrice(String(existingPosition.avgPrice));
      setQuantity(String(existingPosition.quantity));
      setBuyDate(existingPosition.buyDate);
      setSignal(existingPosition.signal);
      setStop1(String(existingPosition.stop1));
      setStop2(String(existingPosition.stop2));
      setTarget2r(String(existingPosition.target2r));
      setMemo(existingPosition.memo);
      if (initialCandidate) {
        setAddPrice(String(initialCandidate.entry));
        setAddQty(String(Math.max(1, recommendedQty ?? initialCandidate.rec_qty ?? 1)));
      }
      return;
    }

    if (initialCandidate) {
      setMarket(initialCandidate.market);
      setTicker(initialCandidate.ticker);
      setName(initialCandidate.name);
      setAvgPrice(String(initialCandidate.entry));
      setQuantity(String(Math.max(1, recommendedQty ?? initialCandidate.rec_qty ?? 1)));
      setBuyDate(todayIsoDate());
      setSignal(initialCandidate.signal);
      setStop1(String(initialCandidate.stop_1));
      setStop2(String(initialCandidate.stop_2));
      setTarget2r(String(initialCandidate.target_2r));
      setMemo("");
      return;
    }

    // Manual arbitrary ticker mode
    setMarket("US");
    setTicker("");
    setName("");
    setAvgPrice("");
    setQuantity("");
    setBuyDate(todayIsoDate());
    setSignal("MANUAL");
    setStop1("0");
    setStop2("0");
    setTarget2r("0");
    setMemo("");
  }, [open, existingPosition, initialCandidate, recommendedQty]);

  const normTicker = normalizeTicker(ticker);
  const isSixDigitKr = /^\d{6}$/.test(normTicker);

  const matchedCandidate = useMemo(
    () => knownCandidates.find((c) => normalizeTicker(c.ticker) === normTicker) ?? null,
    [knownCandidates, normTicker],
  );
  const matchedSnap = normTicker ? priceMap[normTicker] : undefined;

  const handleTickerChange = (raw: string) => {
    const next = raw.toUpperCase();
    setTicker(next);
    const cleaned = normalizeTicker(next);
    if (cleaned.endsWith(".KS") || cleaned.endsWith(".KQ") || /^\d{6}$/.test(cleaned)) {
      setMarket("KR");
    }
    const found = knownCandidates.find((c) => normalizeTicker(c.ticker) === cleaned);
    if (found) {
      setMarket(found.market);
      if (!name) setName(found.name);
      if (!avgPrice) setAvgPrice(String(found.entry));
      if (stop1 === "0") setStop1(String(found.stop_1));
      if (stop2 === "0") setStop2(String(found.stop_2));
      if (target2r === "0") setTarget2r(String(found.target_2r));
      setSignal(found.signal);
    } else if (priceMap[cleaned] && !avgPrice) {
      setAvgPrice(String(priceMap[cleaned].close));
    }
  };

  const applyKrSuffix = (suffix: ".KS" | ".KQ") => {
    const next = `${normTicker}${suffix}`;
    handleTickerChange(next);
  };

  const applyDefaultStops = () => {
    const p = Number(avgPrice);
    if (!Number.isFinite(p) || p <= 0) {
      setError("먼저 매입 단가를 입력해 주세요.");
      return;
    }
    const decimals = market === "KR" ? 0 : 2;
    const roundVal = (v: number) => Number(v.toFixed(decimals));
    const s1 = roundVal(p * 0.95);
    const s2 = roundVal(p * 0.92);
    const avgS = (s1 + s2) / 2;
    const t2r = roundVal(p + 2 * (p - avgS));
    setStop1(String(s1));
    setStop2(String(s2));
    setTarget2r(String(t2r));
    setError(null);
  };

  const applyAverageBuy = () => {
    const curP = Number(avgPrice);
    const curQ = Number(quantity);
    const newP = Number(addPrice);
    const newQ = Number(addQty);
    if (curP <= 0 || curQ <= 0 || newP <= 0 || newQ <= 0) {
      setError("추가 매수 단가와 수량을 모두 0보다 크게 입력해 주세요.");
      return;
    }
    const totalQ = curQ + newQ;
    const weightedP = (curP * curQ + newP * newQ) / totalQ;
    const decimals = market === "KR" ? 0 : 2;
    setAvgPrice(String(Number(weightedP.toFixed(decimals))));
    setQuantity(String(Number(totalQ.toFixed(4))));
    setShowAvgCalc(false);
    setError(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const cleanTicker = normalizeTicker(ticker);
    if (!cleanTicker || cleanTicker.length > 20) {
      setError("유효한 티커(1~20자, 예: NVDA, PLTR, 005930.KS)를 입력해 주세요.");
      return;
    }
    if (/^\d{6}$/.test(cleanTicker)) {
      setError("한국 종목은 6자리 코드 뒤에 .KS(코스피) 또는 .KQ(코스닥)를 붙여 주세요.");
      return;
    }

    const p = Number(avgPrice);
    const q = Number(quantity);
    const s1 = Math.max(0, Number(stop1) || 0);
    const s2 = Math.max(0, Number(stop2) || 0);
    const t2 = Math.max(0, Number(target2r) || 0);

    if (!Number.isFinite(p) || p <= 0 || p > 1_000_000_000) {
      setError("매입 단가는 0보다 큰 숫자여야 합니다.");
      return;
    }
    if (!Number.isFinite(q) || q <= 0 || q > 100_000_000) {
      setError("보유 수량은 0보다 큰 숫자여야 합니다.");
      return;
    }
    if (!/^\d{4}-\d{2}-\d{2}$/.test(buyDate)) {
      setError("매수일은 YYYY-MM-DD 형식이어야 합니다.");
      return;
    }

    const cleanName = (name.trim() || cleanTicker).slice(0, 80);
    const cleanMemo = memo.trim().slice(0, 300);
    const cleanSignal = (signal.trim() || "MANUAL").slice(0, 30);

    setSaving(true);
    try {
      await onSave({
        ticker: cleanTicker,
        name: cleanName,
        market,
        avgPrice: p,
        quantity: q,
        buyDate,
        signal: cleanSignal,
        stop1: s1,
        stop2: s2,
        target2r: t2,
        memo: cleanMemo,
      });
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "포트폴리오 저장 중 오류가 발생했습니다.");
    } finally {
      setSaving(false);
    }
  };

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-xs p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="portfolio-modal-title"
    >
      <div className="w-full max-w-lg rounded-xl border border-[#334155] bg-[#0E1223] shadow-2xl overflow-hidden">
        <div className="flex items-center justify-between border-b border-[#334155] bg-[#0F172A] px-4 py-3">
          <div>
            <h2 id="portfolio-modal-title" className="text-sm font-bold text-[#F8FAFC]">
              {existingPosition
                ? `${existingPosition.ticker} 보유 정보 수정`
                : initialCandidate
                  ? `${initialCandidate.ticker} 내 포트폴리오 매수 기록`
                  : "임의 티커 직접 추가"}
            </h2>
            <p className="text-[11px] text-[#94A3B8]">
              매입가·수량·손절선을 저장하면 일일 스크리너 시세와 연동되어 손익 및 이탈 경고를 추적합니다.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1 text-[#94A3B8] hover:bg-[#1E293B] hover:text-[#F8FAFC] cursor-pointer"
            aria-label="닫기"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-4 space-y-3.5 text-xs max-h-[82dvh] overflow-y-auto">
          {error && (
            <div role="alert" className="rounded-lg border border-[#EF4444]/50 bg-[#EF4444]/10 p-2.5 text-[#FCA5A5]">
              {error}
            </div>
          )}

          {/* Market & Ticker Row */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <span className="block text-[#94A3B8] mb-1">시장</span>
              <div className="grid grid-cols-2 rounded-md border border-[#334155] bg-[#020617] p-0.5">
                {(["US", "KR"] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    disabled={isLockedTicker}
                    onClick={() => setMarket(m)}
                    className={`rounded py-1 font-mono-num font-semibold transition-colors cursor-pointer disabled:cursor-not-allowed ${
                      market === m ? "bg-[#1E293B] text-[#F8FAFC]" : "text-[#64748B]"
                    }`}
                  >
                    {m}
                  </button>
                ))}
              </div>
            </div>

            <label className="sm:col-span-2">
              <span className="block text-[#94A3B8] mb-1">티커 (Yahoo Finance 기준)</span>
              <input
                type="text"
                value={ticker}
                disabled={isLockedTicker}
                onChange={(e) => handleTickerChange(e.target.value)}
                placeholder={market === "KR" ? "예: 005930.KS, 247540.KQ" : "예: NVDA, PLTR, IONQ"}
                className="w-full rounded-md border border-[#334155] bg-[#020617] px-2.5 py-1.5 font-mono-num text-[#F8FAFC] disabled:opacity-70"
                required
              />
            </label>
          </div>

          {!isLockedTicker && isSixDigitKr && (
            <div className="flex flex-wrap items-center gap-2 rounded-lg border border-[#38BDF8]/40 bg-[#38BDF8]/10 px-3 py-2 text-[11px] text-[#BAE6FD]">
              <span>한국 6자리 종목코드 감지:</span>
              <button
                type="button"
                onClick={() => applyKrSuffix(".KS")}
                className="rounded border border-[#38BDF8]/50 bg-[#0E1223] px-2 py-0.5 font-mono-num text-[#7DD3FC] hover:bg-[#1E293B] cursor-pointer"
              >
                {normTicker}.KS (코스피)
              </button>
              <button
                type="button"
                onClick={() => applyKrSuffix(".KQ")}
                className="rounded border border-[#A855F7]/50 bg-[#0E1223] px-2 py-0.5 font-mono-num text-[#D8B4FE] hover:bg-[#1E293B] cursor-pointer"
              >
                {normTicker}.KQ (코스닥)
              </button>
            </div>
          )}

          {!isLockedTicker && (matchedCandidate || matchedSnap) && (
            <div className="flex items-center gap-2 rounded-lg border border-[#22C55E]/35 bg-[#22C55E]/10 px-3 py-2 text-[11px] text-[#86EFAC]">
              <Sparkles className="h-3.5 w-3.5 shrink-0 text-[#4ADE80]" aria-hidden="true" />
              <span>
                스크리너 시세 연동 가능 종목 — 최신 종가{" "}
                <strong className="font-mono-num">
                  {formatPrice(matchedSnap?.close ?? matchedCandidate!.close, market)}
                </strong>
              </span>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label>
              <span className="block text-[#94A3B8] mb-1">종목명 (비워두면 티커로 저장)</span>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="예: Palantir, 삼성전자"
                className="w-full rounded-md border border-[#334155] bg-[#020617] px-2.5 py-1.5 text-[#F8FAFC]"
              />
            </label>
            <label>
              <span className="block text-[#94A3B8] mb-1">매수일</span>
              <input
                type="date"
                value={buyDate}
                onChange={(e) => setBuyDate(e.target.value)}
                className="w-full rounded-md border border-[#334155] bg-[#020617] px-2.5 py-1.5 font-mono-num text-[#F8FAFC]"
                required
              />
            </label>
          </div>

          {/* Avg Buy Price & Quantity */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label>
              <span className="block text-[#94A3B8] mb-1">
                매입 평균단가 ({market === "US" ? "USD $" : "KRW 원"})
              </span>
              <input
                type="number"
                step="any"
                min={0.0001}
                value={avgPrice}
                onChange={(e) => setAvgPrice(e.target.value)}
                placeholder={market === "US" ? "145.50" : "75000"}
                className="w-full rounded-md border border-[#334155] bg-[#020617] px-2.5 py-1.5 font-mono-num text-[#F8FAFC]"
                required
              />
            </label>
            <label>
              <span className="block text-[#94A3B8] mb-1">보유 수량 (주)</span>
              <input
                type="number"
                step="any"
                min={0.0001}
                value={quantity}
                onChange={(e) => setQuantity(e.target.value)}
                placeholder="10"
                className="w-full rounded-md border border-[#334155] bg-[#020617] px-2.5 py-1.5 font-mono-num text-[#F8FAFC]"
                required
              />
            </label>
          </div>

          {/* Add-more average price helper when editing an existing holding */}
          {existingPosition && (
            <div className="rounded-lg border border-[#334155] bg-[#0F172A] p-2.5 space-y-2">
              <button
                type="button"
                onClick={() => setShowAvgCalc((v) => !v)}
                className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-[#7DD3FC] hover:text-[#BAE6FD] cursor-pointer"
              >
                <PlusCircle className="h-3.5 w-3.5" aria-hidden="true" />
                <span>추가 매수(물타기·불타기) 평단가 자동 계산기</span>
              </button>
              {showAvgCalc && (
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1 items-end">
                  <label>
                    <span className="block text-[10px] text-[#94A3B8] mb-0.5">추가 매수가</span>
                    <input
                      type="number"
                      step="any"
                      value={addPrice}
                      onChange={(e) => setAddPrice(e.target.value)}
                      className="w-full rounded border border-[#334155] bg-[#020617] px-2 py-1 font-mono-num text-[#F8FAFC]"
                    />
                  </label>
                  <label>
                    <span className="block text-[10px] text-[#94A3B8] mb-0.5">추가 수량</span>
                    <input
                      type="number"
                      step="any"
                      value={addQty}
                      onChange={(e) => setAddQty(e.target.value)}
                      className="w-full rounded border border-[#334155] bg-[#020617] px-2 py-1 font-mono-num text-[#F8FAFC]"
                    />
                  </label>
                  <button
                    type="button"
                    onClick={applyAverageBuy}
                    className="rounded bg-[#38BDF8] px-2.5 py-1 font-semibold text-[#0F172A] hover:bg-[#0EA5E9] cursor-pointer"
                  >
                    평단·수량 반영
                  </button>
                </div>
              )}
            </div>
          )}

          {/* Stop 1 / Stop 2 / Target 2R */}
          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[#94A3B8]">리스크 관리 기준선 (선택 · 0 입력 시 미설정)</span>
              <button
                type="button"
                onClick={applyDefaultStops}
                className="inline-flex items-center gap-1 rounded border border-[#334155] bg-[#1A1E2F] px-2 py-0.5 text-[11px] text-[#CBD5E1] hover:bg-[#1E293B] cursor-pointer"
              >
                <Calculator className="h-3 w-3 text-[#22C55E]" aria-hidden="true" />
                <span>매입가 기준 자동계산 (-5% / -8% / 2R)</span>
              </button>
            </div>
            <div className="grid grid-cols-3 gap-2.5">
              <label>
                <span className="block text-[10px] text-[#FBBF24] mb-1">1차 손절가</span>
                <input
                  type="number"
                  step="any"
                  min={0}
                  value={stop1}
                  onChange={(e) => setStop1(e.target.value)}
                  className="w-full rounded-md border border-[#334155] bg-[#020617] px-2 py-1.5 font-mono-num text-[#FBBF24]"
                />
              </label>
              <label>
                <span className="block text-[10px] text-[#F87171] mb-1">2차 손절가</span>
                <input
                  type="number"
                  step="any"
                  min={0}
                  value={stop2}
                  onChange={(e) => setStop2(e.target.value)}
                  className="w-full rounded-md border border-[#334155] bg-[#020617] px-2 py-1.5 font-mono-num text-[#F87171]"
                />
              </label>
              <label>
                <span className="block text-[10px] text-[#4ADE80] mb-1">2R 목표가</span>
                <input
                  type="number"
                  step="any"
                  min={0}
                  value={target2r}
                  onChange={(e) => setTarget2r(e.target.value)}
                  className="w-full rounded-md border border-[#334155] bg-[#020617] px-2 py-1.5 font-mono-num text-[#4ADE80]"
                />
              </label>
            </div>
          </div>

          <label className="block">
            <span className="block text-[#94A3B8] mb-1">메모 (진입 근거 / 분할익절 계획 등, 최대 300자)</span>
            <textarea
              rows={2}
              maxLength={300}
              value={memo}
              onChange={(e) => setMemo(e.target.value)}
              placeholder="예: 1주 선제돌파 0.5x 진입, 1차 손절 이탈 시 절반 축소"
              className="w-full rounded-md border border-[#334155] bg-[#020617] px-2.5 py-1.5 text-[#F8FAFC] placeholder:text-[#64748B]"
            />
          </label>

          <div className="flex items-center justify-end gap-2 pt-2 border-t border-[#334155]">
            <button
              type="button"
              onClick={onClose}
              className="rounded-md border border-[#334155] bg-[#1A1E2F] px-3.5 py-1.5 text-[#CBD5E1] hover:bg-[#1E293B] cursor-pointer"
            >
              취소
            </button>
            <button
              type="submit"
              disabled={saving}
              className="rounded-md bg-[#22C55E] px-4 py-1.5 font-semibold text-[#0F172A] hover:bg-[#16A34A] disabled:opacity-60 cursor-pointer"
            >
              {saving ? "저장 중..." : "포트폴리오 저장"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
