"""Offline unit tests for RichSheet v2 Screener (mirrors ARCH-PORT-001 validation)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from screener.ai_opinion import quant_baseline_opinion
from screener.config import DEFAULT_CONFIG
from screener.engine import evaluate, serialize_chart
from screener.market_data import detect_leverage, to_num


def _make_breakout_df(n: int = 120) -> pd.DataFrame:
    dates = pd.bdate_range("2026-01-02", periods=n)
    # Strong uptrend -> pullback below EMA20 above EMA50 -> tight 10-day box -> volume breakout
    prices = np.linspace(100.0, 145.0, n - 18)
    pullback = np.array([143.0, 140.0, 138.5, 139.0, 140.5, 141.5, 142.0])
    box = np.array([143.0, 143.8, 142.5, 144.0, 143.2, 144.2, 143.5, 144.1, 143.9, 144.3])
    breakout = np.array([147.5])
    close = np.concatenate([prices, pullback, box, breakout])
    high = close * 1.008
    low = close * 0.992
    open_ = close * 0.998
    vol = np.full(n, 2_000_000.0)
    vol[-1] = 4_000_000.0  # 2.0x volume breakout
    return pd.DataFrame(
        {"Open": open_, "High": high, "Low": low, "Close": close, "Volume": vol},
        index=dates,
    )


def test_to_num_and_leverage():
    assert to_num("1,234.50") == 1234.5
    assert to_num("12.3%") == 12.3
    assert to_num(None, 5.0) == 5.0
    assert detect_leverage("TQQQ") is True
    assert detect_leverage("SOXL") is True
    assert detect_leverage("005930.KS", "삼성전자") is False
    assert detect_leverage("122630.KS", "KODEX 레버리지") is True


def test_evaluate_excludes_leverage():
    df = _make_breakout_df()
    assert evaluate("TQQQ", df, "US", DEFAULT_CONFIG, 1400.0, 264_000_000, 1.0) is None


def test_evaluate_breakout_and_position_sizing():
    df = _make_breakout_df()
    res = evaluate("NVDA", df, "US", DEFAULT_CONFIG, 1400.0, 264_000_000, 1.0)
    assert res is not None
    assert res["signal"] == "BREAKOUT"
    assert res["entry"] > res["stop_1"] >= res["stop_2"]
    assert res["target_2r"] > res["entry"]
    assert res["rec_qty"] > 0
    assert res["vol_ratio"] >= 1.2


def test_quant_baseline_opinion():
    grade, op, score = quant_baseline_opinion(
        {
            "signal": "BREAKOUT",
            "vol_ratio": 2.1,
            "box_range_pct": 4.2,
            "ret60_pct": 25.0,
            "stop_1": 144.0,
            "target_2r": 156.0,
            "entry": 147.5,
        },
        news_headline="NVIDIA announces next-gen AI rack",
    )
    assert "★★★" in grade
    assert score >= 80
    assert "AI점수" in op
    assert "최신촉매" in op


def test_serialize_chart():
    df = _make_breakout_df(150)
    bars = serialize_chart(df, bars=140)
    assert len(bars) == 140
    assert set(bars[-1].keys()) == {"time", "open", "high", "low", "close", "volume", "ema10", "ema20", "ema50"}
