"""3-stage trend & pullback screener engine and market regime classifier."""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import pandas as pd
import yfinance as yf

from .market_data import _extract, add_indicators, detect_leverage, fetch_chunked, get_usdkrw
from .universe import get_ticker_desc, get_ticker_name, get_ticker_sector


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
        "sector": get_ticker_sector(t),
        "company_desc": get_ticker_desc(t),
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


def evaluate_early_breakout(
    t: str,
    df: pd.DataFrame,
    market: str,
    cfg: dict,
    fx: float,
    equity: float,
    factor: float,
    exclude_core: bool = True,
) -> Optional[dict]:
    """High-risk / high-reward early 3-EMA (10/20/50) breakout & imminent alignment detector.
    - Excludes leveraged/inverse ETFs, illiquid names, and (by default) stocks already in core funnel.
    - EARLY_1W: Newly broke above all 3 EMAs (10/20/50) within past 5 trading days with >=1.3x volume.
    - EARLY_1M: Newly completed 3-EMA alignment within 20 trading days OR EMA20 within -3% of EMA50
      with rising EMA10 & EMA20 and >=1.2x recent volume.
    - Applies early_risk_mult (default 0.5x) to recommended position size.
    """
    d = add_indicators(df)
    if len(d) < 80:
        return None
    if detect_leverage(t):
        return None
    if float((d["Close"] * d["Volume"]).tail(20).mean()) < cfg["min_dollar_vol"][market]:
        return None
    if exclude_core and evaluate(t, df, market, cfg, fx, equity, factor) is not None:
        return None

    last = d.iloc[-1]
    close = float(last["Close"])
    e10, e20, e50 = float(last["EMA10"]), float(last["EMA20"]), float(last["EMA50"])
    if e20 <= 0 or e50 <= 0:
        return None
    if close / e20 - 1 > float(cfg.get("early_max_extension", 0.15)):
        return None

    vol_ratios = (d["Volume"] / d["VolAvg20"]).replace([math.inf, -math.inf], 0.0).fillna(0.0)
    vol_ratio = float(vol_ratios.iloc[-1])
    max_vr_5d = float(vol_ratios.tail(5).max())
    max_vr_10d = float(vol_ratios.tail(10).max())

    above_all_now = (close > e10) and (close > e20) and (close > e50) and (e10 > e20)
    prev5 = d.iloc[-6]
    above_all_prev5 = (
        float(prev5["Close"]) > float(prev5["EMA10"])
        and float(prev5["Close"]) > float(prev5["EMA20"])
        and float(prev5["Close"]) > float(prev5["EMA50"])
    )

    prev20 = d.iloc[-21]
    aligned_now = e10 > e20 > e50
    aligned_prev20 = float(prev20["EMA10"]) > float(prev20["EMA20"]) > float(prev20["EMA50"])
    emas_rising = e10 > float(d["EMA10"].iloc[-5]) and e20 > float(d["EMA20"].iloc[-5])
    converge_gap = float(cfg.get("early_converge_gap", 0.03))
    imminent_cross = (e20 <= e50) and (e20 >= e50 * (1.0 - converge_gap))

    sig: Optional[str] = None
    if above_all_now and (not above_all_prev5) and max_vr_5d >= float(cfg.get("early_min_vol_ratio", 1.3)):
        sig = "EARLY_1W"
    elif (
        close > e50
        and close > e20
        and e10 > e20
        and emas_rising
        and ((aligned_now and not aligned_prev20) or imminent_cross)
        and max_vr_10d >= 1.2
    ):
        sig = "EARLY_1M"
    else:
        return None

    entry = close
    stop1 = min(e20, entry * 0.995)
    recent_10d_low = float(d["Low"].tail(10).min())
    stop2 = min(e50 * 0.99, recent_10d_low, stop1)
    avg_stop = (stop1 + stop2) / 2.0
    risk_ps = entry - avg_stop
    if risk_ps <= 0:
        return None

    box = d.iloc[-11:-1]
    box_high, box_low = float(box["High"].max()), float(box["Low"].min())
    box_range_pct = round((box_high - box_low) / box_high * 100.0, 1) if box_high > 0 else 0.0

    above_50_flags = (d["Close"] > d["EMA50"]).to_numpy()
    days_above = 0
    for flag in reversed(above_50_flags):
        if flag:
            days_above += 1
        else:
            break

    fxm = fx if market == "US" else 1.0
    risk_mult = float(cfg.get("early_risk_mult", 0.5))
    qty_risk = math.floor(equity * cfg["risk_pct"] * risk_mult * factor / (risk_ps * fxm))
    qty_cap = math.floor(equity * cfg["max_pos_pct"] / (entry * fxm))
    ret60 = float(close / d["Close"].iloc[-61] - 1) if len(d) > 61 else 0.0

    return {
        "market": market,
        "ticker": t,
        "name": get_ticker_name(t),
        "sector": get_ticker_sector(t),
        "company_desc": get_ticker_desc(t),
        "signal": sig,
        "close": round(close, 2),
        "entry": round(entry, 2),
        "stop_1": round(stop1, 2),
        "stop_2": round(stop2, 2),
        "target_2r": round(entry + 2.0 * risk_ps, 2),
        "rec_qty": int(max(0, min(qty_risk, qty_cap))),
        "vol_ratio": round(vol_ratio, 2),
        "ret60_pct": round(ret60 * 100.0, 1),
        "box_range_pct": box_range_pct,
        "days_above_ema50": int(days_above),
        "ema20_50_gap_pct": round((e20 / e50 - 1.0) * 100.0, 2),
    }


def evaluate_aligned_breakout(
    t: str,
    df: pd.DataFrame,
    market: str,
    cfg: dict,
    fx: float,
    equity: float,
    factor: float,
) -> Optional[dict]:
    """Fresh 3-EMA (10 > 20 > 50) alignment breakout detector within the past N trading days (default 10).
    Captures stocks promoted from early breakout into confirmed full 3-EMA alignment.
    Applies standard 1.0x risk sizing.
    """
    d = add_indicators(df)
    if len(d) < 80:
        return None
    if detect_leverage(t):
        return None
    if float((d["Close"] * d["Volume"]).tail(20).mean()) < cfg["min_dollar_vol"][market]:
        return None

    last = d.iloc[-1]
    close = float(last["Close"])
    e10, e20, e50 = float(last["EMA10"]), float(last["EMA20"]), float(last["EMA50"])
    if e20 <= 0 or e50 <= 0:
        return None
    if not (close > e10 > e20 > e50):
        return None
    if close / e20 - 1 > float(cfg.get("aligned_max_extension", 0.15)):
        return None

    # Count consecutive trading days in full 3-EMA alignment (EMA10 > EMA20 > EMA50)
    aligned_flags = ((d["EMA10"] > d["EMA20"]) & (d["EMA20"] > d["EMA50"])).to_numpy()
    aligned_days = 0
    for flag in reversed(aligned_flags):
        if flag:
            aligned_days += 1
        else:
            break

    lookback = int(cfg.get("aligned_lookback_days", 10))
    if aligned_days < 1 or aligned_days > lookback:
        return None

    # Require prior ~3 months (63 trading days) with zero 3-EMA alignment and clear downtrend
    prior_days = int(cfg.get("aligned_prior_no_align_days", 63))
    start_idx = len(d) - aligned_days
    if start_idx < prior_days:
        return None
    if aligned_flags[start_idx - prior_days : start_idx].any():
        return None
    prior_df = d.iloc[start_idx - prior_days : start_idx]
    below_ema50_days = int((prior_df["Close"] < prior_df["EMA50"]).sum())
    min_down = int(cfg.get("aligned_min_downtrend_days", 15))
    ema50_declined = float(prior_df["EMA50"].iloc[-1]) < float(prior_df["EMA50"].iloc[0])
    if below_ema50_days < min_down or not ema50_declined:
        return None

    # Require short/mid EMAs trending upward
    if not (e10 > float(d["EMA10"].iloc[-4]) and e20 >= float(d["EMA20"].iloc[-4])):
        return None

    vol_ratios = (d["Volume"] / d["VolAvg20"]).replace([math.inf, -math.inf], 0.0).fillna(0.0)
    vol_ratio = float(vol_ratios.iloc[-1])

    entry = close
    stop1 = min(e20, entry * 0.995)
    recent_10d_low = float(d["Low"].tail(10).min())
    stop2 = min(e50 * 0.99, recent_10d_low, stop1)
    avg_stop = (stop1 + stop2) / 2.0
    risk_ps = entry - avg_stop
    if risk_ps <= 0:
        return None

    box = d.iloc[-11:-1]
    box_high, box_low = float(box["High"].max()), float(box["Low"].min())
    box_range_pct = round((box_high - box_low) / box_high * 100.0, 1) if box_high > 0 else 0.0

    above_50_flags = (d["Close"] > d["EMA50"]).to_numpy()
    days_above = 0
    for flag in reversed(above_50_flags):
        if flag:
            days_above += 1
        else:
            break

    fxm = fx if market == "US" else 1.0
    qty_risk = math.floor(equity * cfg["risk_pct"] * factor / (risk_ps * fxm))
    qty_cap = math.floor(equity * cfg["max_pos_pct"] / (entry * fxm))
    ret60 = float(close / d["Close"].iloc[-61] - 1) if len(d) > 61 else 0.0

    return {
        "market": market,
        "ticker": t,
        "name": get_ticker_name(t),
        "sector": get_ticker_sector(t),
        "company_desc": get_ticker_desc(t),
        "signal": "ALIGNED_10D",
        "close": round(close, 2),
        "entry": round(entry, 2),
        "stop_1": round(stop1, 2),
        "stop_2": round(stop2, 2),
        "target_2r": round(entry + 2.0 * risk_ps, 2),
        "rec_qty": int(max(0, min(qty_risk, qty_cap))),
        "vol_ratio": round(vol_ratio, 2),
        "ret60_pct": round(ret60 * 100.0, 1),
        "box_range_pct": box_range_pct,
        "aligned_days": int(aligned_days),
        "days_above_ema50": int(days_above),
        "ema20_50_gap_pct": round((e20 / e50 - 1.0) * 100.0, 2),
    }


def extract_price_snapshot(df: pd.DataFrame) -> Optional[dict]:
    """Extract lightweight closing price + EMA10/20/50 snapshot for portfolio valuation & alerts."""
    if df is None or len(df) == 0:
        return None
    d = add_indicators(df)
    last = d.iloc[-1]
    return {
        "close": round(float(last["Close"]), 2),
        "ema10": round(float(last["EMA10"]), 2) if pd.notna(last["EMA10"]) else None,
        "ema20": round(float(last["EMA20"]), 2) if pd.notna(last["EMA20"]) else None,
        "ema50": round(float(last["EMA50"]), 2) if pd.notna(last["EMA50"]) else None,
    }


def serialize_chart(df: pd.DataFrame, bars: int = 260) -> List[dict]:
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
    extra_tickers: Optional[List[str]] = None,
) -> Tuple[
    pd.DataFrame,
    pd.DataFrame,
    pd.DataFrame,
    Dict[str, dict],
    Dict[str, str],
    float,
    bool,
    Dict[str, pd.DataFrame],
    List[str],
]:
    fx, fx_ok = get_usdkrw()
    reg = {"US": market_regime("SPY"), "KR": market_regime("^KS11")}
    fac = {m: cfg["regime_factor"][r] for m, r in reg.items()}

    rows: List[dict] = []
    aligned_rows: List[dict] = []
    early_rows: List[dict] = []
    price_map: Dict[str, dict] = {}
    failed_all: List[str] = []
    ohlcv_cache: Dict[str, pd.DataFrame] = {}

    for market, tickers in (("US", us), ("KR", kr)):
        data, failed = fetch_chunked(tickers, chunk=cfg["chunk"])
        failed_all.extend(failed)
        for t, df in data.items():
            snap = extract_price_snapshot(df)
            if snap:
                price_map[t] = snap
            r = evaluate(t, df, market, cfg, fx, cfg["total_equity_krw"], fac[market])
            if r:
                rows.append(r)
                ohlcv_cache[t] = df
            ar = evaluate_aligned_breakout(t, df, market, cfg, fx, cfg["total_equity_krw"], fac[market])
            if ar:
                aligned_rows.append(ar)
                ohlcv_cache[t] = df
            elif not r:
                er = evaluate_early_breakout(
                    t, df, market, cfg, fx, cfg["total_equity_krw"], fac[market], exclude_core=False
                )
                if er:
                    early_rows.append(er)
                    ohlcv_cache[t] = df

    # Fetch any custom portfolio tickers outside the default universe so P&L and charts stay synced
    if extra_tickers:
        missing = [t for t in dict.fromkeys(extra_tickers) if t and t not in price_map]
        if missing:
            extra_data, _ = fetch_chunked(missing, chunk=cfg["chunk"])
            for t, df in extra_data.items():
                snap = extract_price_snapshot(df)
                if snap:
                    price_map[t] = snap
                    ohlcv_cache[t] = df

    out = pd.DataFrame(rows)
    if len(out):
        out["_o"] = out["signal"].map({"BREAKOUT": 0, "WATCH": 1, "TREND_PULLBACK": 2})
        out = out.sort_values(["_o", "ret60_pct"], ascending=[True, False]).drop(columns="_o").reset_index(drop=True)

    aligned_out = pd.DataFrame(aligned_rows)
    if len(aligned_out):
        aligned_out = aligned_out.sort_values(
            ["aligned_days", "vol_ratio", "ret60_pct"],
            ascending=[True, False, False],
        ).reset_index(drop=True)

    early_out = pd.DataFrame(early_rows)
    if len(early_out):
        early_out["_o"] = early_out["signal"].map({"EARLY_1W": 0, "EARLY_1M": 1})
        early_out = (
            early_out.sort_values(["_o", "vol_ratio", "ret60_pct"], ascending=[True, False, False])
            .drop(columns="_o")
            .reset_index(drop=True)
        )

    return out, aligned_out, early_out, price_map, reg, fx, fx_ok, ohlcv_cache, failed_all
