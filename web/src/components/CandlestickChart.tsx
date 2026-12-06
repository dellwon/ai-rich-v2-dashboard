import { useEffect, useRef, useState } from "react";
import {
  ColorType,
  CrosshairMode,
  LineStyle,
  createChart,
  type IChartApi,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import { RotateCcw } from "lucide-react";
import type { Candidate, ChartBar } from "../types";
import { formatPrice } from "../lib/sizing";

function formatShortKoDate(input: string | Time): string {
  let y: number;
  let m: number;
  let d: number;

  if (typeof input === "number") {
    const dt = new Date(input * 1000);
    y = dt.getUTCFullYear();
    m = dt.getUTCMonth() + 1;
    d = dt.getUTCDate();
  } else if (typeof input === "string") {
    const parts = input.slice(0, 10).split("-");
    if (parts.length !== 3) return input;
    y = Number(parts[0]);
    m = Number(parts[1]);
    d = Number(parts[2]);
  } else {
    y = input.year;
    m = input.month;
    d = input.day;
  }

  if (!Number.isFinite(y) || !Number.isFinite(m) || !Number.isFinite(d)) {
    return String(input);
  }
  const dd = String(d).padStart(2, "0");
  const yy = String(y).slice(-2);
  return `${m}월 ${dd} '${yy}`;
}

interface CandlestickChartProps {
  candidate: Candidate;
  bars: ChartBar[];
  loading: boolean;
  avgBuyPrice?: number;
}

export function CandlestickChart({ candidate, bars, loading, avgBuyPrice }: CandlestickChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [hoverBar, setHoverBar] = useState<ChartBar | null>(null);

  const displayBar = hoverBar ?? (bars.length > 0 ? bars[bars.length - 1] : null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || bars.length === 0) return;

    const chart = createChart(el, {
      width: el.clientWidth,
      height: 320,
      layout: {
        background: { type: ColorType.Solid, color: "#0B1020" },
        textColor: "#94A3B8",
        fontFamily: '"Fira Code", monospace',
        fontSize: 11,
      },
      localization: {
        locale: "ko-KR",
        timeFormatter: (time: Time) => formatShortKoDate(time),
      },
      grid: {
        vertLines: { color: "rgba(51, 65, 85, 0.35)" },
        horzLines: { color: "rgba(51, 65, 85, 0.35)" },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
      },
      rightPriceScale: {
        borderColor: "#334155",
      },
      timeScale: {
        borderColor: "#334155",
        timeVisible: false,
        rightOffset: 4,
      },
    });
    chartRef.current = chart;

    const candleSeries = chart.addCandlestickSeries({
      upColor: "#26A69A",
      downColor: "#EF5350",
      borderVisible: false,
      wickUpColor: "#26A69A",
      wickDownColor: "#EF5350",
    });

    const volumeSeries = chart.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "",
    });
    volumeSeries.priceScale().applyOptions({
      scaleMargins: { top: 0.8, bottom: 0 },
    });

    const ema10Series = chart.addLineSeries({
      color: "#22C55E",
      lineWidth: 1,
      lineStyle: LineStyle.Dashed,
      priceLineVisible: false,
      lastValueVisible: false,
    });
    const ema20Series = chart.addLineSeries({
      color: "#F59E0B",
      lineWidth: 1,
      lineStyle: LineStyle.Dashed,
      priceLineVisible: false,
      lastValueVisible: false,
    });
    const ema50Series = chart.addLineSeries({
      color: "#EF4444",
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: false,
    });

    const toTs = (s: string) => Math.floor(new Date(`${s}T00:00:00Z`).getTime() / 1000) as UTCTimestamp;
    const barByTime = new Map<number, ChartBar>();

    const candleData = bars.map((b) => {
      const ts = toTs(b.time);
      barByTime.set(Number(ts), b);
      return { time: ts, open: b.open, high: b.high, low: b.low, close: b.close };
    });

    const volumeData = bars.map((b) => ({
      time: toTs(b.time),
      value: b.volume,
      color: b.close >= b.open ? "rgba(38, 166, 154, 0.40)" : "rgba(239, 83, 80, 0.40)",
    }));

    candleSeries.setData(candleData);
    volumeSeries.setData(volumeData);
    ema10Series.setData(
      bars.filter((b) => b.ema10 !== null).map((b) => ({ time: toTs(b.time), value: b.ema10 as number })),
    );
    ema20Series.setData(
      bars.filter((b) => b.ema20 !== null).map((b) => ({ time: toTs(b.time), value: b.ema20 as number })),
    );
    ema50Series.setData(
      bars.filter((b) => b.ema50 !== null).map((b) => ({ time: toTs(b.time), value: b.ema50 as number })),
    );

    // Key price levels: keep lines clean so the latest candle & right-axis last price stay unobstructed
    if (candidate.target_2r > 0) {
      candleSeries.createPriceLine({
        price: candidate.target_2r,
        color: "#22C55E",
        lineWidth: 1,
        lineStyle: LineStyle.Solid,
        axisLabelVisible: false,
        title: "",
      });
    }
    if (candidate.entry > 0) {
      candleSeries.createPriceLine({
        price: candidate.entry,
        color: "#38BDF8",
        lineWidth: 1,
        lineStyle: LineStyle.Solid,
        axisLabelVisible: false,
        title: "",
      });
    }
    if (avgBuyPrice && avgBuyPrice > 0) {
      candleSeries.createPriceLine({
        price: avgBuyPrice,
        color: "#C084FC",
        lineWidth: 2,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: false,
        title: "",
      });
    }
    if (candidate.stop_1 > 0) {
      candleSeries.createPriceLine({
        price: candidate.stop_1,
        color: "#F59E0B",
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: false,
        title: "",
      });
    }
    if (candidate.stop_2 > 0) {
      candleSeries.createPriceLine({
        price: candidate.stop_2,
        color: "#EF4444",
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: false,
        title: "",
      });
    }

    chart.timeScale().fitContent();

    chart.subscribeCrosshairMove((param) => {
      if (!param.time) {
        setHoverBar(null);
        return;
      }
      const found = barByTime.get(Number(param.time));
      setHoverBar(found ?? null);
    });

    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        chart.applyOptions({ width: Math.floor(entry.contentRect.width) });
      }
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
      chart.remove();
      chartRef.current = null;
    };
  }, [bars, candidate.entry, candidate.stop_1, candidate.stop_2, candidate.target_2r, avgBuyPrice]);

  return (
    <div className="rounded-lg border border-[#334155] bg-[#0B1020] overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 border-b border-[#334155]/80 bg-[#0E1223] text-[11px]">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono-num">
          {displayBar ? (
            <>
              <span className="text-[#94A3B8]">{formatShortKoDate(displayBar.time)}</span>
              <span>
                O <strong className="text-[#F8FAFC]">{formatPrice(displayBar.open, candidate.market)}</strong>
              </span>
              <span>
                H <strong className="text-[#26A69A]">{formatPrice(displayBar.high, candidate.market)}</strong>
              </span>
              <span>
                L <strong className="text-[#EF5350]">{formatPrice(displayBar.low, candidate.market)}</strong>
              </span>
              <span>
                C <strong className="text-[#F8FAFC]">{formatPrice(displayBar.close, candidate.market)}</strong>
              </span>
            </>
          ) : (
            <span className="text-[#94A3B8]">차트 데이터 대기 중</span>
          )}
        </div>

        <div className="flex items-center gap-3">
          <div className="hidden sm:flex items-center gap-2 text-[10px]">
            <span className="inline-flex items-center gap-1 text-[#22C55E]">
              <span className="h-0.5 w-3 border-t border-dashed border-[#22C55E]" /> EMA10
            </span>
            <span className="inline-flex items-center gap-1 text-[#F59E0B]">
              <span className="h-0.5 w-3 border-t border-dashed border-[#F59E0B]" /> EMA20
            </span>
            <span className="inline-flex items-center gap-1 text-[#EF4444]">
              <span className="h-0.5 w-3 bg-[#EF4444]" /> EMA50
            </span>
          </div>
          <button
            type="button"
            onClick={() => chartRef.current?.timeScale().fitContent()}
            className="inline-flex items-center gap-1 rounded border border-[#334155] bg-[#1A1E2F] px-2 py-1 text-[11px] text-[#F8FAFC] hover:bg-[#1E293B] transition-colors"
            aria-label="차트 줌 초기화"
          >
            <RotateCcw className="h-3 w-3" aria-hidden="true" />
            <span>초기화</span>
          </button>
        </div>
      </div>

      {/* Price-level Legend Bar (keeps right price axis & latest candle unobstructed) */}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-1.5 border-b border-[#334155]/60 bg-[#0B1020] text-[10px] font-mono-num">
        {candidate.target_2r > 0 && (
          <span className="inline-flex items-center gap-1 text-[#4ADE80]">
            <span className="h-0.5 w-3 bg-[#22C55E]" />
            2R 목표 {formatPrice(candidate.target_2r, candidate.market)}
          </span>
        )}
        {candidate.entry > 0 && (
          <span className="inline-flex items-center gap-1 text-[#7DD3FC]">
            <span className="h-0.5 w-3 bg-[#38BDF8]" />
            진입가 {formatPrice(candidate.entry, candidate.market)}
          </span>
        )}
        {avgBuyPrice && avgBuyPrice > 0 && (
          <span className="inline-flex items-center gap-1 text-[#D8B4FE]">
            <span className="h-0.5 w-3 border-t-2 border-dashed border-[#C084FC]" />
            내 매입가 {formatPrice(avgBuyPrice, candidate.market)}
          </span>
        )}
        {candidate.stop_1 > 0 && (
          <span className="inline-flex items-center gap-1 text-[#FBBF24]">
            <span className="h-0.5 w-3 border-t border-dotted border-[#F59E0B]" />
            1차손절 {formatPrice(candidate.stop_1, candidate.market)}
          </span>
        )}
        {candidate.stop_2 > 0 && (
          <span className="inline-flex items-center gap-1 text-[#F87171]">
            <span className="h-0.5 w-3 border-t border-dashed border-[#EF4444]" />
            2차손절 {formatPrice(candidate.stop_2, candidate.market)}
          </span>
        )}
      </div>

      {loading ? (
        <div className="h-[320px] flex items-center justify-center text-xs text-[#94A3B8]">
          캔들스틱 차트 로딩 중...
        </div>
      ) : bars.length === 0 ? (
        <div className="h-[320px] flex items-center justify-center text-xs text-[#94A3B8] px-4 text-center">
          이 종목의 일봉 차트 캐시가 아직 Firestore에 저장되지 않았습니다.
        </div>
      ) : (
        <div ref={containerRef} className="w-full h-[320px]" />
      )}
    </div>
  );
}
