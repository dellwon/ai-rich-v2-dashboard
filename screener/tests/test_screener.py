"""Offline unit tests for RichSheet v2 Screener (mirrors ARCH-PORT-001 validation)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from screener.ai_opinion import annotate_quant_opinions, quant_baseline_opinion
from screener.config import DEFAULT_CONFIG
from screener.engine import (
    evaluate,
    evaluate_aligned_breakout,
    evaluate_early_breakout,
    extract_price_snapshot,
    serialize_chart,
)
from screener.market_data import detect_leverage, to_num
from screener.publish_firestore import cleanup_old_runs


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


def _make_early_1w_df(n: int = 120) -> pd.DataFrame:
    dates = pd.bdate_range("2026-01-02", periods=n)
    # Downtrend below EMA50 up to 4 bars ago, then sharp 4-day volume thrust above EMA10/20/50
    decline = np.linspace(125.0, 94.0, n - 4)
    thrust = np.array([99.0, 103.0, 106.0, 108.0])
    close = np.concatenate([decline, thrust])
    high = close * 1.01
    low = close * 0.99
    open_ = close * 0.995
    vol = np.full(n, 2_000_000.0)
    vol[-2:] = 3_600_000.0  # 1.8x volume surge
    return pd.DataFrame(
        {"Open": open_, "High": high, "Low": low, "Close": close, "Volume": vol},
        index=dates,
    )


def _make_early_1m_df(n: int = 120) -> pd.DataFrame:
    dates = pd.bdate_range("2026-01-02", periods=n)
    # Downtrend until 14 bars ago (inverse alignment at -21), steady 3-week recovery (>5d above EMAs)
    decline = np.linspace(130.0, 92.0, n - 14)
    recovery = np.linspace(95.0, 111.0, 14)
    close = np.concatenate([decline, recovery])
    high = close * 1.008
    low = close * 0.992
    open_ = close * 0.997
    vol = np.full(n, 2_000_000.0)
    vol[-8] = 3_000_000.0  # >=1.2x volume within 10d
    return pd.DataFrame(
        {"Open": open_, "High": high, "Low": low, "Close": close, "Volume": vol},
        index=dates,
    )


def test_early_1w_breakout_and_half_risk_sizing():
    df = _make_early_1w_df()
    # Should not be picked by conservative core funnel, but picked as EARLY_1W
    assert evaluate("PLTR", df, "US", DEFAULT_CONFIG, 1400.0, 264_000_000, 1.0) is None
    res_half = evaluate_early_breakout("PLTR", df, "US", DEFAULT_CONFIG, 1400.0, 264_000_000, 1.0)
    assert res_half is not None
    assert res_half["signal"] == "EARLY_1W"
    assert res_half["days_above_ema50"] >= 1
    assert res_half["rec_qty"] > 0

    cfg_full = {**DEFAULT_CONFIG, "early_risk_mult": 1.0}
    res_full = evaluate_early_breakout("PLTR", df, "US", cfg_full, 1400.0, 264_000_000, 1.0)
    assert res_full is not None
    assert res_half["rec_qty"] <= res_full["rec_qty"] // 2 + 1


def test_early_1m_alignment_and_non_duplication():
    df_1m = _make_early_1m_df()
    res = evaluate_early_breakout("AMD", df_1m, "US", DEFAULT_CONFIG, 1400.0, 264_000_000, 1.0)
    assert res is not None
    assert res["signal"] == "EARLY_1M"

    # Core BREAKOUT stock must be excluded from early breakout when exclude_core=True
    core_df = _make_breakout_df()
    assert evaluate("NVDA", core_df, "US", DEFAULT_CONFIG, 1400.0, 264_000_000, 1.0) is not None
    assert evaluate_early_breakout("NVDA", core_df, "US", DEFAULT_CONFIG, 1400.0, 264_000_000, 1.0) is None


def test_price_snapshot_and_early_ai_opinion():
    df = _make_early_1w_df()
    snap = extract_price_snapshot(df)
    assert snap is not None
    assert set(snap.keys()) == {"close", "ema10", "ema20", "ema50"}

    res = evaluate_early_breakout("PLTR", df, "US", DEFAULT_CONFIG, 1400.0, 264_000_000, 1.0)
    assert res is not None
    early_df = annotate_quant_opinions(pd.DataFrame([res]), fetch_news=False)
    assert len(early_df) == 1
    assert "0.5x" in early_df.iloc[0]["ai_opinion"]
    assert early_df.iloc[0]["ai_score"] >= 65


def test_cleanup_old_runs_dual_retention():
    class _FakeDocRef:
        def __init__(self, doc_id: str, charts: dict[str, "_FakeDocRef"] | None = None):
            self.id = doc_id
            self._charts = charts if charts is not None else {}

        def collection(self, name: str):
            assert name == "charts"
            return _FakeCollection(self._charts)

    class _FakeCollection:
        def __init__(self, store: dict[str, _FakeDocRef]):
            self._store = store

        def list_documents(self):
            return list(self._store.values())

    class _FakeBatch:
        def __init__(self, deleted_log: list[_FakeDocRef]):
            self._deleted_log = deleted_log
            self._ops: list[_FakeDocRef] = []

        def delete(self, ref: _FakeDocRef):
            self._ops.append(ref)

        def commit(self):
            self._deleted_log.extend(self._ops)
            self._ops.clear()

    class _FakeDB:
        def __init__(self, runs: dict[str, _FakeDocRef]):
            self._runs = runs
            self.deleted_refs: list[_FakeDocRef] = []

        def collection(self, name: str):
            assert name == "screener_runs"
            return _FakeCollection(self._runs)

        def batch(self):
            return _FakeBatch(self.deleted_refs)

    dates = ["2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05"]
    runs = {
        d: _FakeDocRef(d, {"AAPL": _FakeDocRef(f"{d}:AAPL"), "NVDA": _FakeDocRef(f"{d}:NVDA")})
        for d in dates
    }
    db = _FakeDB(runs)

    stats = cleanup_old_runs(db, retain_charts=2, retain_runs=4)
    deleted_ids = {ref.id for ref in db.deleted_refs}

    assert stats == {"deleted_charts": 6, "deleted_runs": 1}
    # Latest 2 runs (11-05, 11-04): untouched
    assert "2026-11-05" not in deleted_ids
    assert "2026-11-04" not in deleted_ids
    assert "2026-11-05:AAPL" not in deleted_ids
    assert "2026-11-04:NVDA" not in deleted_ids
    # Middle runs (11-03, 11-02): charts deleted, run docs retained
    assert "2026-11-03" not in deleted_ids
    assert "2026-11-02" not in deleted_ids
    assert {"2026-11-03:AAPL", "2026-11-03:NVDA", "2026-11-02:AAPL", "2026-11-02:NVDA"}.issubset(deleted_ids)
    # Oldest run (11-01): both charts and run doc deleted
    assert {"2026-11-01", "2026-11-01:AAPL", "2026-11-01:NVDA"}.issubset(deleted_ids)


def test_aligned_10d_breakout():
    # _make_early_1m_df recovers from a downtrend and completes 3-EMA alignment within recent 10 bars
    df_recent = _make_early_1m_df(120)
    res = evaluate_aligned_breakout("MTD", df_recent, "US", DEFAULT_CONFIG, 1400.0, 264_000_000, 1.0)
    assert res is not None
    assert res["signal"] == "ALIGNED_10D"
    assert 1 <= res["aligned_days"] <= 10
    assert res["rec_qty"] > 0

    # Long-established uptrend (>10 trading days already aligned) must be excluded
    df_old_trend = _make_breakout_df(120)
    assert evaluate_aligned_breakout("NVDA", df_old_trend, "US", DEFAULT_CONFIG, 1400.0, 264_000_000, 1.0) is None
