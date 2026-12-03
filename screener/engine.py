"""3-stage trend & pullback screener engine and market regime classifier."""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import pandas as pd
import yfinance as yf

from .market_data import _extract, add_indicators, detect_leverage, fetch_chunked, get_usdkrw
from .universe import get_ticker_name


def market_regime(index_ticker: str) -> str:
    """Close < EMA50 -> RISK_OFF; Close > EMA20 > EMA50 -> RISK_ON; else CAUTION."""
    try:
        raw = yf.download(index_ticker, period="1y", progress=False, auto_adjust=False)
        df = _extract(raw, index_ticker, single=True)
        if df is None or len(df) < 50:
            return "CAUTION"
        d = add_indicators(df)
        c = float(d["Close"].iloc[-1])
        e20 = float(d["EMA20"].iloc[-1])
        e50 = float(d["EMA50"].iloc[-1])
        if c < e50:
            return "RISK_OFF"
        return "RISK_ON" if (c > e20 > e50) else "CAUTION"
    except Exception:
        return "CAUTION"


def evaluate(
    t: str,
    df: pd.DataFrame,
    market: str,
    cfg: dict,
    fx: float,
    equity: float,
    factor: float,
) -> Optional[dict]:
    """3-stage funnel:
    1) Safety/liquidity (no leverage, min 20d avg dollar volume)
    2) EMA10 > EMA20 > EMA50 + pullback support + tight box breakout/watch
    3) Position sizing (1st/2nd stop loss, 2R target, 1% risk qty capped at max_pos_pct)
    """
    d = add_indicators(df)
    if len(d) < 80:
        return None
    last = d.iloc[-1]
    close = float(last["Close"])
    if detect_leverage(t):
        return None
    if float((d["Close"] * d["Volume"]).tail(20).mean()) < cfg["min_dollar_vol"][market]:
        return None
    if not (last["EMA10"] > last["EMA20"] > last["EMA50"] and close > last["EMA50"]):
        return None
    if close / float(last["EMA20"]) - 1 > cfg["max_extension"]:
        return None
    win = d.iloc[-26:-1]
    pullback = bool((win["Close"] < win["EMA20"]).any() and (win["Close"] >= win["EMA50"] * 0.99).all())
    box = d.iloc[-11:-1]
    box_high, box_low = float(box["High"].max()), float(box["Low"].min())
    if box_high <= 0:
        return None
    tight = (box_high - box_low) / box_high <= cfg["max_box_range"]
    vol_ratio = float(last["Volume"] / last["VolAvg20"]) if last["VolAvg20"] and last["VolAvg20"] > 0 else 0.0

    if pullback and tight and close > box_high and vol_ratio >= cfg["min_vol_ratio"]:
        sig, entry, stop1 = "BREAKOUT", close, float(last["Low"])
    elif pullback and tight and close >= box_high * (1 - cfg["watch_gap"]) and close <= box_high:
        sig, entry, stop1 = "WATCH", box_high, float(last["EMA20"])
    elif (win["Low"] <= win["EMA20"] * 1.015).any() and (win["Close"] >= win["EMA50"] * 0.98).all():
        sig, entry, stop1 = "TREND_PULLBACK", close, float(last["EMA20"])
    else:
        return None

    stop1 = min(stop1, entry * 0.995)
    stop2 = min(box_low, stop1)
    avg_stop = (stop1 + stop2) / 2.0
    risk_ps = entry - avg_stop
    if risk_ps <= 0:
        return None

    fxm = fx if market == "US" else 1.0
    qty_risk = math.floor(equity * cfg["risk_pct"] * factor / (risk_ps * fxm))
    qty_cap = math.floor(equity * cfg["max_pos_pct"] / (entry * fxm))
    ret60 = float(close / d["Close"].iloc[-61] - 1) if len(d) > 61 else 0.0

    return {
        "market": market,
        "ticker": t,
        "name": get_ticker_name(t),
        "signal": sig,
        "close": round(close, 2),
        "entry": round(entry, 2),
        "stop_1": round(stop1, 2),
        "stop_2": round(stop2, 2),
        "target_2r": round(entry + 2.0 * risk_ps, 2),
        "rec_qty": int(max(0, min(qty_risk, qty_cap))),
        "vol_ratio": round(vol_ratio, 2),
        "ret60_pct": round(ret60 * 100.0, 1),
        "box_range_pct": round((box_high - box_low) / box_high * 100.0, 1),
    }


def serialize_chart(df: pd.DataFrame, bars: int = 140) -> List[dict]:
    """Serialize trailing OHLCV + EMA10/20/50 for lightweight-charts."""
    d = add_indicators(df).tail(bars)
    out: List[dict] = []
    for idx, r in d.iterrows():
        t_str = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
        out.append(
            {
                "time": t_str,
                "open": round(float(r["Open"]), 2),
                "high": round(float(r["High"]), 2),
                "low": round(float(r["Low"]), 2),
                "close": round(float(r["Close"]), 2),
                "volume": int(float(r["Volume"])) if pd.notna(r["Volume"]) else 0,
                "ema10": round(float(r["EMA10"]), 2) if pd.notna(r["EMA10"]) else None,
                "ema20": round(float(r["EMA20"]), 2) if pd.notna(r["EMA20"]) else None,
                "ema50": round(float(r["EMA50"]), 2) if pd.notna(r["EMA50"]) else None,
            }
        )
    return out


def run_screen(
    us: List[str],
    kr: List[str],
    cfg: dict,
) -> Tuple[pd.DataFrame, Dict[str, str], float, bool, Dict[str, pd.DataFrame], List[str]]:
    fx, fx_ok = get_usdkrw()
    reg = {"US": market_regime("SPY"), "KR": market_regime("^KS11")}
    fac = {m: cfg["regime_factor"][r] for m, r in reg.items()}

    rows: List[dict] = []
    failed_all: List[str] = []
    ohlcv_cache: Dict[str, pd.DataFrame] = {}

    for market, tickers in (("US", us), ("KR", kr)):
        data, failed = fetch_chunked(tickers, chunk=cfg["chunk"])
        failed_all.extend(failed)
        for t, df in data.items():
            r = evaluate(t, df, market, cfg, fx, cfg["total_equity_krw"], fac[market])
            if r:
                rows.append(r)
                ohlcv_cache[t] = df

    out = pd.DataFrame(rows)
    if len(out):
        out["_o"] = out["signal"].map({"BREAKOUT": 0, "WATCH": 1, "TREND_PULLBACK": 2})
        out = out.sort_values(["_o", "ret60_pct"], ascending=[True, False]).drop(columns="_o").reset_index(drop=True)
    return out, reg, fx, fx_ok, ohlcv_cache, failed_all
