"""3-stage trend & pullback screener engine and market regime classifier."""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import pandas as pd
import yfinance as yf

from .market_data import _extract, add_indicators, detect_leverage, fetch_chunked, get_usdkrw
from .universe import classify_sector_group, get_ticker_desc, get_ticker_name, get_ticker_sector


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


def compute_rank_score(
    ticker: str,
    sector: str,
    market: str,
    signal: str,
    ret60_pct: float,
    ret20_pct: float,
    vol_ratio: float,
    box_range: float,
    eff_max_box: float,
    high52w_ratio: float,
    avg_dvol: float,
    cfg: dict,
    aligned_days: Optional[int] = None,
) -> Tuple[float, str, float]:
    """Compute composite ranking score, sector_group ('TECH_SEMI'|'GROWTH'|'CORE'), and tech bonus."""
    sector_group = classify_sector_group(ticker, sector)
    if sector_group == "TECH_SEMI":
        tech_bonus = float(cfg.get("tech_weight_bonus", 12.0))
    elif sector_group == "GROWTH":
        tech_bonus = float(cfg.get("growth_weight_bonus", 6.0))
    else:
        tech_bonus = 0.0

    base = {
        "BREAKOUT": 32.0,
        "MOMENTUM_SURGE": 30.0,
        "ALIGNED_10D": 28.0,
        "EARLY_1W": 26.0,
        "WATCH": 25.0,
        "EARLY_1M": 22.0,
        "TREND_PULLBACK": 20.0,
    }.get(signal, 20.0)

    if signal == "ALIGNED_10D" and aligned_days is not None and 1 <= aligned_days <= 3:
        base += max(0.0, (4 - aligned_days) * 1.5)

    mom = min(18.0, max(-6.0, ret60_pct * 0.45)) + min(10.0, max(-4.0, ret20_pct * 0.50))
    vol = min(15.0, max(0.0, (vol_ratio - 0.8) * 10.0))

    if high52w_ratio >= 0.95:
        high52w = 8.0
    elif high52w_ratio >= 0.90:
        high52w = 6.0
    elif high52w_ratio >= 0.85:
        high52w = 4.0
    elif high52w_ratio >= 0.80:
        high52w = 2.0
    else:
        high52w = 0.0

    tight_bonus = min(5.0, max(0.0, (1.15 - (box_range / max(eff_max_box, 0.08))) * 8.0))

    if market == "US":
        liq_bonus = 4.0 if avg_dvol >= 500_000_000 else (2.0 if avg_dvol >= 100_000_000 else 0.0)
    else:
        liq_bonus = 4.0 if avg_dvol >= 200_000_000_000 else (2.0 if avg_dvol >= 50_000_000_000 else 0.0)

    total = round(base + mom + vol + high52w + tight_bonus + liq_bonus + tech_bonus, 1)
    return total, sector_group, round(tech_bonus, 1)


def evaluate(
    t: str,
    df: pd.DataFrame,
    market: str,
    cfg: dict,
    fx: float,
    equity: float,
    factor: float,
) -> Optional[dict]:
    """3-stage funnel + ATR-adaptive high-beta box & 20d momentum surge detector:
    1) Safety/liquidity (no leverage, min 20d avg dollar volume)
    2) EMA10 > EMA20 > EMA50 + ATR-adaptive extension & box/surge/pullback classification
    3) Position sizing (1st/2nd stop loss, 2R target, 1% risk qty capped at max_pos_pct)
    """
    d = add_indicators(df)
    if len(d) < 80:
        return None
    last = d.iloc[-1]
    close = float(last["Close"])
    if detect_leverage(t):
        return None
    avg_dvol = float((d["Close"] * d["Volume"]).tail(20).mean())
    if avg_dvol < cfg["min_dollar_vol"][market]:
        return None
    if not (last["EMA10"] > last["EMA20"] > last["EMA50"] and close > last["EMA50"]):
        return None

    atrp14 = float(last["ATRP14"]) if "ATRP14" in d.columns and pd.notna(last["ATRP14"]) else 0.0
    eff_max_box = min(
        float(cfg.get("max_box_range_cap", 0.22)),
        max(float(cfg["max_box_range"]), atrp14 * float(cfg.get("box_atr_mult", 4.5))),
    )
    eff_max_ext = min(
        float(cfg.get("max_extension_cap", 0.24)),
        max(float(cfg["max_extension"]), atrp14 * float(cfg.get("ext_atr_mult", 4.5))),
    )

    if close / float(last["EMA20"]) - 1 > eff_max_ext:
        return None

    win = d.iloc[-26:-1]
    pullback = bool((win["Close"] < win["EMA20"]).any() and (win["Close"] >= win["EMA50"] * 0.985).all())
    box = d.iloc[-11:-1]
    box_high, box_low = float(box["High"].max()), float(box["Low"].min())
    if box_high <= 0:
        return None
    box_range = (box_high - box_low) / box_high
    tight = box_range <= eff_max_box

    vol_ratios_s = (d["Volume"] / d["VolAvg20"]).replace([math.inf, -math.inf], 0.0).fillna(0.0)
    vol_ratio = float(vol_ratios_s.iloc[-1])
    max_vr_3d = float(vol_ratios_s.tail(3).max())

    ret20 = float(close / d["Close"].iloc[-21] - 1) if len(d) > 21 else 0.0
    ret60 = float(close / d["Close"].iloc[-61] - 1) if len(d) > 61 else 0.0
    high_52w = float(d["High"].tail(252).max())
    high52w_ratio = close / high_52w if high_52w > 0 else 0.0

    prev_20d_high = float(d["High"].iloc[-21:-1].max())
    bullish_bar = close >= float(last["Open"])
    surge_vol_ok = (vol_ratio >= float(cfg.get("surge_min_vol_ratio", 1.5))) or (
        max_vr_3d >= 1.6 and vol_ratio >= 1.15 and bullish_bar
    )
    is_surge = (
        (close > float(last["EMA10"]))
        and (close > prev_20d_high)
        and surge_vol_ok
        and (ret20 >= float(cfg.get("surge_min_ret20", 0.08)))
        and (high52w_ratio >= float(cfg.get("surge_min_52w_ratio", 0.85)))
    )

    if pullback and tight and close > box_high and vol_ratio >= cfg["min_vol_ratio"]:
        sig, entry, stop1, stop2_anchor = "BREAKOUT", close, float(last["Low"]), box_low
    elif is_surge:
        stop1 = min(max(float(last["EMA10"]), float(last["EMA20"])), close * 0.995)
        sig, entry, stop2_anchor = "MOMENTUM_SURGE", close, min(float(last["EMA20"]), box_low, stop1)
    elif pullback and tight and close >= box_high * (1 - cfg["watch_gap"]) and close <= box_high:
        sig, entry, stop1, stop2_anchor = "WATCH", box_high, float(last["EMA20"]), box_low
    elif (win["Low"] <= win["EMA20"] * 1.02).any() and (win["Close"] >= win["EMA50"] * 0.98).all():
        sig, entry, stop1, stop2_anchor = "TREND_PULLBACK", close, float(last["EMA20"]), box_low
    else:
        return None

    stop1 = min(stop1, entry * 0.995)
    stop2 = min(stop2_anchor, stop1)
    avg_stop = (stop1 + stop2) / 2.0
    risk_ps = entry - avg_stop
    if risk_ps <= 0:
        return None

    fxm = fx if market == "US" else 1.0
    qty_risk = math.floor(equity * cfg["risk_pct"] * factor / (risk_ps * fxm))
    qty_cap = math.floor(equity * cfg["max_pos_pct"] / (entry * fxm))
    ret60_pct = round(ret60 * 100.0, 1)
    ret20_pct = round(ret20 * 100.0, 1)
    sector = get_ticker_sector(t)
    rank_score, sector_group, tech_bonus = compute_rank_score(
        ticker=t,
        sector=sector,
        market=market,
        signal=sig,
        ret60_pct=ret60_pct,
        ret20_pct=ret20_pct,
        vol_ratio=vol_ratio,
        box_range=box_range,
        eff_max_box=eff_max_box,
        high52w_ratio=high52w_ratio,
        avg_dvol=avg_dvol,
        cfg=cfg,
    )

    return {
        "market": market,
        "ticker": t,
        "name": get_ticker_name(t),
        "sector": sector,
        "company_desc": get_ticker_desc(t),
        "signal": sig,
        "close": round(close, 2),
        "entry": round(entry, 2),
        "stop_1": round(stop1, 2),
        "stop_2": round(stop2, 2),
        "target_2r": round(entry + 2.0 * risk_ps, 2),
        "rec_qty": int(max(0, min(qty_risk, qty_cap))),
        "vol_ratio": round(vol_ratio, 2),
        "ret60_pct": ret60_pct,
        "ret20_pct": ret20_pct,
        "atrp14_pct": round(atrp14 * 100.0, 2),
        "high52w_ratio": round(high52w_ratio, 3),
        "box_range_pct": round(box_range * 100.0, 1),
        "sector_group": sector_group,
        "tech_bonus": tech_bonus,
        "rank_score": rank_score,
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
    avg_dvol = float((d["Close"] * d["Volume"]).tail(20).mean())
    if avg_dvol < cfg["min_dollar_vol"][market]:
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
    box_range = (box_high - box_low) / box_high if box_high > 0 else 0.0
    box_range_pct = round(box_range * 100.0, 1)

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
    ret20 = float(close / d["Close"].iloc[-21] - 1) if len(d) > 21 else 0.0
    ret60 = float(close / d["Close"].iloc[-61] - 1) if len(d) > 61 else 0.0
    ret60_pct = round(ret60 * 100.0, 1)
    ret20_pct = round(ret20 * 100.0, 1)
    atrp14 = float(last["ATRP14"]) if "ATRP14" in d.columns and pd.notna(last["ATRP14"]) else 0.0
    high_52w = float(d["High"].tail(252).max())
    high52w_ratio = close / high_52w if high_52w > 0 else 0.0
    sector = get_ticker_sector(t)
    eff_max_box = float(cfg.get("max_box_range_cap", 0.22))
    rank_score, sector_group, tech_bonus = compute_rank_score(
        ticker=t,
        sector=sector,
        market=market,
        signal=sig,
        ret60_pct=ret60_pct,
        ret20_pct=ret20_pct,
        vol_ratio=vol_ratio,
        box_range=box_range,
        eff_max_box=eff_max_box,
        high52w_ratio=high52w_ratio,
        avg_dvol=avg_dvol,
        cfg=cfg,
    )

    return {
        "market": market,
        "ticker": t,
        "name": get_ticker_name(t),
        "sector": sector,
        "company_desc": get_ticker_desc(t),
        "signal": sig,
        "close": round(close, 2),
        "entry": round(entry, 2),
        "stop_1": round(stop1, 2),
        "stop_2": round(stop2, 2),
        "target_2r": round(entry + 2.0 * risk_ps, 2),
        "rec_qty": int(max(0, min(qty_risk, qty_cap))),
        "vol_ratio": round(vol_ratio, 2),
        "ret60_pct": ret60_pct,
        "ret20_pct": ret20_pct,
        "atrp14_pct": round(atrp14 * 100.0, 2),
        "high52w_ratio": round(high52w_ratio, 3),
        "box_range_pct": box_range_pct,
        "days_above_ema50": int(days_above),
        "ema20_50_gap_pct": round((e20 / e50 - 1.0) * 100.0, 2),
        "sector_group": sector_group,
        "tech_bonus": tech_bonus,
        "rank_score": rank_score,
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
    avg_dvol_a = float((d["Close"] * d["Volume"]).tail(20).mean())
    if avg_dvol_a < cfg["min_dollar_vol"][market]:
        return None

    last = d.iloc[-1]
    close = float(last["Close"])
    e10, e20, e50 = float(last["EMA10"]), float(last["EMA20"]), float(last["EMA50"])
    if e20 <= 0 or e50 <= 0:
        return None
    if not (close > e10 > e20 > e50):
        return None
    if close / e20 - 1 > float(cfg.get("aligned_max_extension", 0.20)):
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
    box_range = (box_high - box_low) / box_high if box_high > 0 else 0.0
    box_range_pct = round(box_range * 100.0, 1)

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
    ret20 = float(close / d["Close"].iloc[-21] - 1) if len(d) > 21 else 0.0
    ret60 = float(close / d["Close"].iloc[-61] - 1) if len(d) > 61 else 0.0
    ret60_pct = round(ret60 * 100.0, 1)
    ret20_pct = round(ret20 * 100.0, 1)
    atrp14 = float(last["ATRP14"]) if "ATRP14" in d.columns and pd.notna(last["ATRP14"]) else 0.0
    high_52w = float(d["High"].tail(252).max())
    high52w_ratio = close / high_52w if high_52w > 0 else 0.0
    sector = get_ticker_sector(t)
    eff_max_box = float(cfg.get("max_box_range_cap", 0.22))
    rank_score, sector_group, tech_bonus = compute_rank_score(
        ticker=t,
        sector=sector,
        market=market,
        signal="ALIGNED_10D",
        ret60_pct=ret60_pct,
        ret20_pct=ret20_pct,
        vol_ratio=vol_ratio,
        box_range=box_range,
        eff_max_box=eff_max_box,
        high52w_ratio=high52w_ratio,
        avg_dvol=avg_dvol_a,
        cfg=cfg,
        aligned_days=aligned_days,
    )

    return {
        "market": market,
        "ticker": t,
        "name": get_ticker_name(t),
        "sector": sector,
        "company_desc": get_ticker_desc(t),
        "signal": "ALIGNED_10D",
        "close": round(close, 2),
        "entry": round(entry, 2),
        "stop_1": round(stop1, 2),
        "stop_2": round(stop2, 2),
        "target_2r": round(entry + 2.0 * risk_ps, 2),
        "rec_qty": int(max(0, min(qty_risk, qty_cap))),
        "vol_ratio": round(vol_ratio, 2),
        "ret60_pct": ret60_pct,
        "ret20_pct": ret20_pct,
        "atrp14_pct": round(atrp14 * 100.0, 2),
        "high52w_ratio": round(high52w_ratio, 3),
        "box_range_pct": box_range_pct,
        "aligned_days": int(aligned_days),
        "days_above_ema50": int(days_above),
        "ema20_50_gap_pct": round((e20 / e50 - 1.0) * 100.0, 2),
        "sector_group": sector_group,
        "tech_bonus": tech_bonus,
        "rank_score": rank_score,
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


def select_top_buckets(screen_df: pd.DataFrame, cfg: dict) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Select diversified, quality-gated TOP 20 and TOP 50 buckets (TOP 20 is prefix of TOP 50)."""
    top_n = max(1, int(cfg.get("top_n", 20)))
    sheet_n = max(top_n, int(cfg.get("sheet_top_n", 50)))
    if screen_df is None or len(screen_df) == 0:
        empty = pd.DataFrame() if screen_df is None else screen_df.copy()
        return empty, empty.copy()

    ranked = screen_df.copy()
    for col, default in (("rank_score", 0.0), ("ret60_pct", 0.0), ("vol_ratio", 0.0)):
        if col not in ranked.columns:
            ranked[col] = default
    ranked = ranked.sort_values(
        by=["rank_score", "ret60_pct", "vol_ratio"],
        ascending=[False, False, False],
    ).reset_index(drop=True)

    min_ret60 = float(cfg.get("top20_min_ret60_pct", 0.0))
    min_52w = float(cfg.get("top20_min_52w_ratio", 0.80))
    min_score = float(cfg.get("top20_min_score", 45.0))
    max_core_sec_20 = int(cfg.get("top20_max_core_per_sector", 3))
    max_core_tot_20 = int(cfg.get("top20_max_core_total", 8))
    max_core_sec_50 = int(cfg.get("top50_max_core_per_sector", 8))

    rows = ranked.to_dict(orient="records")

    def _sector_key(row: dict) -> str:
        return str(row.get("sector") or "기타").strip() or "기타"

    def _is_core(row: dict) -> bool:
        sg = str(
            row.get("sector_group")
            or classify_sector_group(str(row.get("ticker", "")), str(row.get("sector", "")))
        )
        return sg == "CORE"

    def _passes_quality(row: dict) -> bool:
        return (
            float(row.get("ret60_pct", 0.0)) >= min_ret60
            and float(row.get("high52w_ratio", 1.0)) >= min_52w
            and float(row.get("rank_score", 0.0)) >= min_score
        )

    selected_indices: List[int] = []
    used: set[int] = set()
    core_sec_counts: Dict[str, int] = {}
    core_total = 0

    def _try_pick_top20(require_quality: bool, enforce_caps: bool) -> None:
        nonlocal core_total
        for idx, row in enumerate(rows):
            if len(selected_indices) >= top_n:
                break
            if idx in used:
                continue
            if require_quality and not _passes_quality(row):
                continue
            is_c = _is_core(row)
            skey = _sector_key(row)
            if enforce_caps and is_c:
                if core_total >= max_core_tot_20 or core_sec_counts.get(skey, 0) >= max_core_sec_20:
                    continue
            used.add(idx)
            selected_indices.append(idx)
            if is_c:
                core_total += 1
                core_sec_counts[skey] = core_sec_counts.get(skey, 0) + 1

    # TOP 20 Pass 1: quality + CORE sector/total cap
    _try_pick_top20(require_quality=True, enforce_caps=True)
    # TOP 20 Pass 2: relax quality gate while maintaining CORE caps
    if len(selected_indices) < top_n:
        _try_pick_top20(require_quality=False, enforce_caps=True)
    # TOP 20 Pass 3: fill remaining slots cleanly in rank_score order if breadth is narrow
    if len(selected_indices) < top_n:
        _try_pick_top20(require_quality=False, enforce_caps=False)

    top20_indices = list(selected_indices)
    top50_indices = list(top20_indices)

    def _try_fill_top50(enforce_caps: bool) -> None:
        for idx, row in enumerate(rows):
            if len(top50_indices) >= sheet_n:
                break
            if idx in used:
                continue
            is_c = _is_core(row)
            skey = _sector_key(row)
            if enforce_caps and is_c and core_sec_counts.get(skey, 0) >= max_core_sec_50:
                continue
            used.add(idx)
            top50_indices.append(idx)
            if is_c:
                core_sec_counts[skey] = core_sec_counts.get(skey, 0) + 1

    _try_fill_top50(enforce_caps=True)
    if len(top50_indices) < sheet_n:
        _try_fill_top50(enforce_caps=False)

    top20_df = ranked.iloc[top20_indices].reset_index(drop=True)
    top50_df = ranked.iloc[top50_indices].reset_index(drop=True)
    return top20_df, top50_df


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
        out = out.sort_values(
            ["rank_score", "ret60_pct", "vol_ratio"],
            ascending=[False, False, False],
        ).reset_index(drop=True)

    aligned_out = pd.DataFrame(aligned_rows)
    if len(aligned_out):
        aligned_out = aligned_out.sort_values(
            ["rank_score", "aligned_days", "vol_ratio"],
            ascending=[False, True, False],
        ).reset_index(drop=True)

    early_out = pd.DataFrame(early_rows)
    if len(early_out):
        early_out = early_out.sort_values(
            ["rank_score", "vol_ratio", "ret60_pct"],
            ascending=[False, False, False],
        ).reset_index(drop=True)

    return out, aligned_out, early_out, price_map, reg, fx, fx_ok, ohlcv_cache, failed_all
