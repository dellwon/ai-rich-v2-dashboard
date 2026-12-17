"""Offline unit tests for RichSheet v2 Screener (mirrors ARCH-PORT-001 validation)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from screener.ai_opinion import (
    annotate_quant_opinions,
    generate_ai_opinions,
    generate_breakout_ai_opinions,
    generate_portfolio_ai_opinions,
    quant_baseline_opinion,
    quant_structured_opinion,
)
from screener.config import DEFAULT_CONFIG
from screener.deep_analysis import generate_deep_report, select_deep_analysis_targets
from screener.engine import (
    evaluate,
    evaluate_aligned_breakout,
    evaluate_early_breakout,
    extract_price_snapshot,
    select_top_buckets,
    serialize_chart,
)
from screener.market_data import detect_leverage, to_num
from screener.publish_firestore import cleanup_old_runs, preserve_existing_ai_fields
from screener.ticker_profiles import enrich_missing_profiles
from screener.universe import (
    build_universe,
    classify_sector_group,
    get_ticker_desc,
    get_ticker_sector,
)

# Neutral sizing baseline for tests (never a real account size).
TEST_EQUITY = 100_000_000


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
    assert evaluate("TQQQ", df, "US", DEFAULT_CONFIG, 1400.0, TEST_EQUITY, 1.0) is None


def test_evaluate_breakout_and_position_sizing():
    df = _make_breakout_df()
    res = evaluate("NVDA", df, "US", DEFAULT_CONFIG, 1400.0, TEST_EQUITY, 1.0)
    assert res is not None
    assert res["signal"] == "BREAKOUT"
    assert res["entry"] > res["stop_1"] >= res["stop_2"]
    assert res["target_2r"] > res["entry"]
    assert res["rec_qty"] > 0
    assert res["vol_ratio"] >= 1.2
    assert res["sector"] == "AI반도체"
    assert "GPU" in res["company_desc"]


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
    assert evaluate("PLTR", df, "US", DEFAULT_CONFIG, 1400.0, TEST_EQUITY, 1.0) is None
    res_half = evaluate_early_breakout("PLTR", df, "US", DEFAULT_CONFIG, 1400.0, TEST_EQUITY, 1.0)
    assert res_half is not None
    assert res_half["signal"] == "EARLY_1W"
    assert res_half["days_above_ema50"] >= 1
    assert res_half["rec_qty"] > 0

    cfg_full = {**DEFAULT_CONFIG, "early_risk_mult": 1.0}
    res_full = evaluate_early_breakout("PLTR", df, "US", cfg_full, 1400.0, TEST_EQUITY, 1.0)
    assert res_full is not None
    assert res_half["rec_qty"] <= res_full["rec_qty"] // 2 + 1


def test_early_1m_alignment_and_non_duplication():
    df_1m = _make_early_1m_df()
    res = evaluate_early_breakout("AMD", df_1m, "US", DEFAULT_CONFIG, 1400.0, TEST_EQUITY, 1.0)
    assert res is not None
    assert res["signal"] == "EARLY_1M"

    # Core BREAKOUT stock must be excluded from early breakout when exclude_core=True
    core_df = _make_breakout_df()
    assert evaluate("NVDA", core_df, "US", DEFAULT_CONFIG, 1400.0, TEST_EQUITY, 1.0) is not None
    assert evaluate_early_breakout("NVDA", core_df, "US", DEFAULT_CONFIG, 1400.0, TEST_EQUITY, 1.0) is None


def test_price_snapshot_and_early_ai_opinion():
    df = _make_early_1w_df()
    snap = extract_price_snapshot(df)
    assert snap is not None
    assert set(snap.keys()) == {"close", "ema10", "ema20", "ema50"}

    res = evaluate_early_breakout("PLTR", df, "US", DEFAULT_CONFIG, 1400.0, TEST_EQUITY, 1.0)
    assert res is not None
    early_df = annotate_quant_opinions(pd.DataFrame([res]), fetch_news=False)
    assert len(early_df) == 1
    assert "0.5x" in early_df.iloc[0]["ai_opinion"]
    assert early_df.iloc[0]["ai_score"] >= 65


def test_cleanup_old_runs_dual_retention():
    class _FakeDocRef:
        def __init__(
            self,
            doc_id: str,
            charts: dict[str, "_FakeDocRef"] | None = None,
            deep_reports: dict[str, "_FakeDocRef"] | None = None,
        ):
            self.id = doc_id
            self._charts = charts if charts is not None else {}
            self._deep_reports = deep_reports if deep_reports is not None else {}

        def collection(self, name: str):
            assert name in {"charts", "deep_reports"}
            return _FakeCollection(self._charts if name == "charts" else self._deep_reports)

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
        d: _FakeDocRef(
            d,
            {"AAPL": _FakeDocRef(f"{d}:AAPL"), "NVDA": _FakeDocRef(f"{d}:NVDA")},
            {"NVDA": _FakeDocRef(f"{d}:deep:NVDA")},
        )
        for d in dates
    }
    db = _FakeDB(runs)

    stats = cleanup_old_runs(db, retain_charts=2, retain_runs=4)
    deleted_ids = {ref.id for ref in db.deleted_refs}

    assert stats == {"deleted_charts": 6, "deleted_deep_reports": 3, "deleted_runs": 1}
    # Latest 2 runs (11-05, 11-04): untouched
    assert "2026-11-05" not in deleted_ids
    assert "2026-11-04" not in deleted_ids
    assert "2026-11-05:AAPL" not in deleted_ids
    assert "2026-11-04:NVDA" not in deleted_ids
    assert "2026-11-04:deep:NVDA" not in deleted_ids
    # Middle runs (11-03, 11-02): charts & deep_reports deleted, run docs retained
    assert "2026-11-03" not in deleted_ids
    assert "2026-11-02" not in deleted_ids
    assert {
        "2026-11-03:AAPL",
        "2026-11-03:NVDA",
        "2026-11-03:deep:NVDA",
        "2026-11-02:AAPL",
        "2026-11-02:NVDA",
        "2026-11-02:deep:NVDA",
    }.issubset(deleted_ids)
    # Oldest run (11-01): charts, deep_reports, and run doc deleted
    assert {"2026-11-01", "2026-11-01:AAPL", "2026-11-01:NVDA", "2026-11-01:deep:NVDA"}.issubset(
        deleted_ids
    )


def test_aligned_10d_breakout():
    # 1) _make_early_1m_df recovers from a 3-month downtrend (no prior alignment) and completes 3-EMA alignment within 10 bars
    df_recent = _make_early_1m_df(120)
    res = evaluate_aligned_breakout("MTD", df_recent, "US", DEFAULT_CONFIG, 1400.0, TEST_EQUITY, 1.0)
    assert res is not None
    assert res["signal"] == "ALIGNED_10D"
    assert 1 <= res["aligned_days"] <= 10
    assert res["rec_qty"] > 0

    # 2) Long-established uptrend (>10 trading days already aligned) must be excluded
    df_old_trend = _make_breakout_df(120)
    assert evaluate_aligned_breakout("NVDA", df_old_trend, "US", DEFAULT_CONFIG, 1400.0, TEST_EQUITY, 1.0) is None

    # 3) Pullback & re-alignment after prior alignment within the past 3 months must be excluded
    n = 140
    dates_re = pd.bdate_range("2026-01-02", periods=n)
    up_prior = np.linspace(90.0, 130.0, n - 25)
    dip = np.linspace(128.0, 118.0, 15)
    rebound = np.linspace(120.0, 133.0, 10)
    c_re = np.concatenate([up_prior, dip, rebound])
    df_realign = pd.DataFrame(
        {"Open": c_re * 0.997, "High": c_re * 1.008, "Low": c_re * 0.992, "Close": c_re, "Volume": np.full(n, 2_000_000.0)},
        index=dates_re,
    )
    assert evaluate_aligned_breakout("AAPL", df_realign, "US", DEFAULT_CONFIG, 1400.0, TEST_EQUITY, 1.0) is None

    # 4) Flat sideways base without a prior downtrend must be excluded
    dates_flat = pd.bdate_range("2026-01-02", periods=120)
    flat_base = np.full(108, 100.0) + np.sin(np.arange(108)) * 0.3
    pop = np.linspace(101.0, 108.0, 12)
    c_flat = np.concatenate([flat_base, pop])
    df_flat = pd.DataFrame(
        {"Open": c_flat * 0.998, "High": c_flat * 1.005, "Low": c_flat * 0.995, "Close": c_flat, "Volume": np.full(120, 2_000_000.0)},
        index=dates_flat,
    )
    assert evaluate_aligned_breakout("IBM", df_flat, "US", DEFAULT_CONFIG, 1400.0, TEST_EQUITY, 1.0) is None


def _sample_candidates_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "market": "US",
                "ticker": "NVDA",
                "name": "NVIDIA",
                "signal": "BREAKOUT",
                "close": 147.5,
                "entry": 147.5,
                "stop_1": 144.0,
                "stop_2": 141.0,
                "target_2r": 157.5,
                "rec_qty": 10,
                "vol_ratio": 2.1,
                "ret60_pct": 24.5,
                "box_range_pct": 4.2,
            },
            {
                "market": "KR",
                "ticker": "005930.KS",
                "name": "삼성전자",
                "signal": "WATCH",
                "close": 72000.0,
                "entry": 73000.0,
                "stop_1": 70500.0,
                "stop_2": 69000.0,
                "target_2r": 79500.0,
                "rec_qty": 5,
                "vol_ratio": 1.35,
                "ret60_pct": 11.2,
                "box_range_pct": 5.5,
            },
        ]
    )


class _FakeGeminiResp:
    def __init__(self, status_code: int, payload: dict | None = None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("invalid json body")
        return self._payload


def test_generate_ai_opinions_missing_key_fallback(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    df, ai_source, briefing, fallback_reason = generate_ai_opinions(
        _sample_candidates_df(),
        {"US": "RISK_ON", "KR": "CAUTION"},
        DEFAULT_CONFIG,
        fetch_news=False,
    )
    assert "Quant-Rule Engine" in ai_source
    assert "GEMINI_API_KEY" in fallback_reason
    assert len(df) == 2
    assert set(df["ai_source"]) == {"quant"}
    assert df["ai_summary"].str.len().min() > 0
    assert df["ai_catalyst"].str.len().min() > 0
    assert df["ai_risk"].str.len().min() > 0
    assert "Quant-Rule" in briefing


def test_generate_ai_opinions_gemini_success_and_headers(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key")
    captured: dict = {}

    def _fake_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers or {}
        captured["json"] = json or {}
        captured["timeout"] = timeout
        return _FakeGeminiResp(
            200,
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": (
                                        '{"briefing": "미국 위험선호 국면에서 NVDA 돌파 최우선.", '
                                        '"top3_picks": [{"ticker": "NVDA", "reason": "거래량 동반 박스 돌파 및 AI 수요 촉매"}], '
                                        '"items": [{"ticker": "NVDA", "ai_grade": "★★★ (최우선)", '
                                        '"ai_summary": "박스권 상단 거래량 돌파로 추세 확장 기대.", '
                                        '"ai_catalyst": "차세대 AI 서버 수요 모멘텀.", '
                                        '"ai_risk": "144달러 1차손절 이탈 시 단기 차익매물 경계."}]}'
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr("screener.ai_opinion.requests.post", _fake_post)
    df, ai_source, briefing, fallback_reason = generate_ai_opinions(
        _sample_candidates_df(),
        {"US": "RISK_ON", "KR": "CAUTION"},
        DEFAULT_CONFIG,
        fetch_news=False,
    )

    assert "test-secret-key" not in captured["url"]
    assert captured["headers"].get("x-goog-api-key") == "test-secret-key"
    assert captured["json"]["generationConfig"]["responseMimeType"] == "application/json"
    assert ai_source == f"Gemini API ({DEFAULT_CONFIG['gemini_model']})"
    assert fallback_reason == ""
    assert "NVDA 돌파 최우선" in briefing
    # NVDA matched by Gemini, 005930.KS retained quant fallback
    nvda_row = df[df["ticker"] == "NVDA"].iloc[0]
    kr_row = df[df["ticker"] == "005930.KS"].iloc[0]
    assert nvda_row["ai_source"] == "gemini"
    assert "차세대 AI 서버" in nvda_row["ai_catalyst"]
    assert "GPU" in nvda_row["company_desc"]
    assert kr_row["ai_source"] == "quant"
    assert kr_row["sector"] == "반도체/전자"
    assert "메모리" in kr_row["company_desc"]
    # top3_picks: NVDA selected by Gemini, shortfall filled from Quant (005930.KS)
    top3 = df.attrs.get("ai_top3")
    assert isinstance(top3, list) and len(top3) == 2
    assert top3[0]["ticker"] == "NVDA"
    assert top3[0]["source"] == "gemini"
    assert top3[1]["ticker"] == "005930.KS"
    assert top3[1]["source"] == "quant"


def test_generate_ai_opinions_http_error_and_retry(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key")
    monkeypatch.setattr("screener.ai_opinion.time.sleep", lambda _s: None)

    def _fake_403(*args, **kwargs):
        return _FakeGeminiResp(403, {"error": {"message": "API key not valid"}})

    monkeypatch.setattr("screener.ai_opinion.requests.post", _fake_403)
    df, ai_source, _, reason = generate_ai_opinions(
        _sample_candidates_df(),
        {"US": "RISK_ON", "KR": "CAUTION"},
        DEFAULT_CONFIG,
        fetch_news=False,
    )
    assert "Quant-Rule Engine" in ai_source
    assert "403" in reason
    assert set(df["ai_source"]) == {"quant"}

    calls = {"n": 0}

    def _fake_429_then_200(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return _FakeGeminiResp(429, {"error": {"message": "Rate limit"}})
        return _FakeGeminiResp(
            200,
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": (
                                        '{"briefing": "재시도 성공 브리핑", '
                                        '"items": [{"ticker": "NVDA", "ai_grade": "★★★ (최우선)", '
                                        '"ai_summary": "재시도 후 돌파 의견.", '
                                        '"ai_catalyst": "AI 수요.", '
                                        '"ai_risk": "손절 준수."}]}'
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr("screener.ai_opinion.requests.post", _fake_429_then_200)
    df2, ai_source2, briefing2, reason2 = generate_ai_opinions(
        _sample_candidates_df(),
        {"US": "RISK_ON", "KR": "CAUTION"},
        DEFAULT_CONFIG,
        fetch_news=False,
    )
    assert calls["n"] == 2
    assert ai_source2.startswith("Gemini API")
    assert reason2 == ""
    assert briefing2 == "재시도 성공 브리핑"
    assert df2[df2["ticker"] == "NVDA"].iloc[0]["ai_source"] == "gemini"


def test_generate_ai_opinions_malformed_json_fallback(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key")
    monkeypatch.setattr(
        "screener.ai_opinion.requests.post",
        lambda *a, **kw: _FakeGeminiResp(
            200, {"candidates": [{"content": {"parts": [{"text": "not valid json {"}]}}]}
        ),
    )
    df, ai_source, _, reason = generate_ai_opinions(
        _sample_candidates_df(),
        {"US": "RISK_ON", "KR": "CAUTION"},
        DEFAULT_CONFIG,
        fetch_news=False,
    )
    assert "Quant-Rule Engine" in ai_source
    assert "파싱" in reason
    assert set(df["ai_source"]) == {"quant"}


def test_breakout_and_portfolio_ai_opinions(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key")

    def _fake_post(url, headers=None, json=None, timeout=None):
        prompt_text = json["contents"][0]["parts"][0]["text"]
        if "포트폴리오" in prompt_text:
            body = (
                '{"portfolio_briefing": "보유 종목 1차손절 이탈 점검 및 목표달성 익절 권고.", '
                '"items": ['
                '{"ticker": "AAPL", "action": "부분익절", "grade": "★★★ (목표달성)", '
                '"summary": "2R 목표 도달로 절반 익절 유효.", "catalyst": "실적 호조.", "risk": "과열 경계."},'
                '{"ticker": "MSFT", "action": "손절주의", "grade": "★☆☆ (경계)", '
                '"summary": "1차 손절 이탈로 비중 축소 점검.", "catalyst": "클라우드 성장.", "risk": "추가 하락 주의."}'
                "]}"
            )
        else:
            body = (
                '{"briefing": "초입 돌파 요약", '
                '"items": [{"ticker": "PLTR", "ai_grade": "★★☆ (관심)", '
                '"ai_summary": "0.5x 축소 진입 유효.", "catalyst": "수주 확대.", "risk": "가짜 반등 유의."}]}'
            )
        return _FakeGeminiResp(200, {"candidates": [{"content": {"parts": [{"text": body}]}}]})

    monkeypatch.setattr("screener.ai_opinion.requests.post", _fake_post)

    early_df = pd.DataFrame(
        [
            {
                "market": "US",
                "ticker": "PLTR",
                "name": "Palantir",
                "signal": "EARLY_1W",
                "close": 45.0,
                "entry": 45.0,
                "stop_1": 42.0,
                "stop_2": 40.0,
                "target_2r": 53.0,
                "rec_qty": 10,
                "vol_ratio": 1.8,
                "ret60_pct": 18.0,
                "box_range_pct": 8.0,
                "days_above_ema50": 3,
            }
        ]
    )
    out_early, cnt_early, err_early = generate_breakout_ai_opinions(
        early_df, "EARLY", {"US": "RISK_ON", "KR": "CAUTION"}, DEFAULT_CONFIG, fetch_news=False
    )
    assert cnt_early == 1
    assert err_early == ""
    assert out_early.iloc[0]["ai_source"] == "gemini"
    assert "0.5x" in out_early.iloc[0]["ai_summary"]

    positions = [
        {
            "ticker": "AAPL",
            "name": "Apple",
            "market": "US",
            "avgPrice": 200.0,
            "quantity": 10,
            "stop1": 195.0,
            "stop2": 190.0,
            "target2r": 220.0,
        },
        {
            "ticker": "MSFT",
            "name": "Microsoft",
            "market": "US",
            "avgPrice": 400.0,
            "quantity": 5,
            "stop1": 390.0,
            "stop2": 380.0,
            "target2r": 430.0,
        },
    ]
    price_map = {
        "AAPL": {"close": 225.0, "ema10": 218.0, "ema20": 212.0, "ema50": 205.0},
        "MSFT": {"close": 388.0, "ema10": 395.0, "ema20": 396.0, "ema50": 392.0},
    }
    p_ops, p_briefing, p_cnt, p_err = generate_portfolio_ai_opinions(
        positions, price_map, {"US": "RISK_ON", "KR": "CAUTION"}, DEFAULT_CONFIG, fetch_news=False
    )
    assert p_cnt == 2
    assert p_err == ""
    assert "익절" in p_briefing
    assert p_ops["AAPL"]["action"] == "부분익절"
    assert p_ops["AAPL"]["ai_source"] == "gemini"
    assert p_ops["MSFT"]["action"] == "손절주의"

    # Also verify deterministic fallback for portfolio when key is absent
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    p_ops_q, _, p_cnt_q, _ = generate_portfolio_ai_opinions(
        positions, price_map, {"US": "RISK_ON", "KR": "CAUTION"}, DEFAULT_CONFIG, fetch_news=False
    )
    assert p_cnt_q == 0
    assert p_ops_q["AAPL"]["action"] == "부분익절"
    assert p_ops_q["AAPL"]["ai_source"] == "quant"
    assert p_ops_q["MSFT"]["action"] == "손절주의"


def test_generate_ai_opinions_model_404_fallback(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key")
    monkeypatch.setattr("screener.ai_opinion.time.sleep", lambda _s: None)
    tried_urls: list[str] = []
    captured_thinking: list[dict] = []

    def _fake_404_then_fallback(url, headers=None, json=None, timeout=None):
        tried_urls.append(url)
        captured_thinking.append((json or {}).get("generationConfig", {}).get("thinkingConfig"))
        if "gemini-3.5-flash-lite" in url:
            return _FakeGeminiResp(404, {"error": {"message": "Model no longer available"}})
        return _FakeGeminiResp(
            200,
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": (
                                        '{"briefing": "폴백 모델 성공 브리핑", '
                                        '"items": [{"ticker": "NVDA", "ai_grade": "★★★ (최우선)", '
                                        '"ai_summary": "폴백 모델 분석 완료.", '
                                        '"ai_catalyst": "AI 인프라 수요.", '
                                        '"ai_risk": "손절선 준수."}]}'
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr("screener.ai_opinion.requests.post", _fake_404_then_fallback)
    df, ai_source, briefing, reason = generate_ai_opinions(
        _sample_candidates_df(),
        {"US": "RISK_ON", "KR": "CAUTION"},
        DEFAULT_CONFIG,
        fetch_news=False,
    )
    assert len(tried_urls) == 2
    assert "gemini-3.5-flash-lite" in tried_urls[0]
    assert captured_thinking[0] == {"thinkingLevel": "minimal"}
    assert "gemini-3.8-flash" in tried_urls[1]
    assert captured_thinking[1] == {"thinkingLevel": "low"}
    assert ai_source == "Gemini API (gemini-3.8-flash)"
    assert reason == ""
    assert briefing == "폴백 모델 성공 브리핑"
    assert df[df["ticker"] == "NVDA"].iloc[0]["ai_source"] == "gemini"


def test_select_deep_analysis_targets_priority_and_cap():
    run_doc = {
        "portfolioOpinions": {
            "MSFT": {"action": "손절주의"},
            "AAPL": {"action": "보유유지"},
            "TSLA": {"action": "부분익절"},
        },
        "top20": [
            {"ticker": "NVDA", "signal": "BREAKOUT"},
            {"ticker": "MSFT", "signal": "BREAKOUT"},
            {"ticker": "AMD", "signal": "WATCH"},
            {"ticker": "AVGO", "signal": "BREAKOUT"},
        ],
    }
    watchlist = [
        {"ticker": "005930.KS", "name": "삼성전자"},
        {"ticker": "TSLA", "name": "Tesla"},
        {"ticker": "META", "name": "Meta"},
    ]
    targets = select_deep_analysis_targets(run_doc, watchlist, max_daily=5, top_n=3)
    tickers = [t["ticker"] for t in targets]
    sources = {t["ticker"]: t["triggerSource"] for t in targets}

    # Priority: alert holdings (MSFT, TSLA) -> watchlist (005930.KS, META) -> top_pick (NVDA; capped at 5)
    assert tickers == ["MSFT", "TSLA", "005930.KS", "META", "NVDA"]
    assert sources["MSFT"] == "alert_holding"
    assert sources["TSLA"] == "alert_holding"
    assert sources["005930.KS"] == "watchlist"
    assert sources["NVDA"] == "top_pick"

    # When aiTop3 is present, it takes precedence over raw top20 order
    run_doc_ai = {
        **run_doc,
        "aiTop3": [
            {"ticker": "AVGO", "reason": "AI pick 1", "source": "gemini"},
            {"ticker": "AMD", "reason": "AI pick 2", "source": "gemini"},
            {"ticker": "NVDA", "reason": "AI pick 3", "source": "gemini"},
        ],
    }
    targets_ai = select_deep_analysis_targets(run_doc_ai, [], max_daily=5, top_n=2)
    assert [t["ticker"] for t in targets_ai] == ["MSFT", "TSLA", "AVGO", "AMD"]


def test_generate_deep_report_gemini_and_fallback(monkeypatch):
    context = {
        "ticker": "NVDA",
        "name": "NVIDIA",
        "market": "US",
        "scanDate": "2026-12-07",
        "triggerSource": "top_pick",
        "usRegime": "RISK_ON",
        "krRegime": "CAUTION",
        "candidate": {
            "ticker": "NVDA",
            "signal": "BREAKOUT",
            "close": 147.5,
            "entry": 147.5,
            "stop_1": 144.0,
            "stop_2": 141.0,
            "target_2r": 157.5,
            "vol_ratio": 2.1,
            "ret60_pct": 24.5,
            "box_range_pct": 4.2,
        },
        "priceSnap": {"close": 147.5, "ema10": 144.0, "ema20": 141.0, "ema50": 132.0},
        "holding": None,
        "fundamentals": {"sector": "Technology", "forwardPE": 32.5, "nextEarningsDate": "2027-02-20", "daysToEarnings": 75},
        "headlines": ["NVIDIA unveils next-gen rack architecture"],
    }

    # 1) Offline Quant fallback when key is absent
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    q_rep = generate_deep_report(context, DEFAULT_CONFIG)
    assert "Quant-Rule" in q_rep["aiSource"]
    assert q_rep["verdict"] == "GO"
    assert len(q_rep["bearCase"]) == 3
    assert len(q_rep["checklist"]) == 5

    # 2) Gemini 4 Hydrogen with medium thinkingLevel
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key")
    captured: dict = {}

    def _fake_deep_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["thinking"] = (json or {}).get("generationConfig", {}).get("thinkingConfig")
        body = (
            '{"verdict": "GO", "confidence": 86, '
            '"thesis": "정배열 돌파와 데이터센터 수주 모멘텀이 결합된 최우선 진입 구간.", '
            '"technicalDiagnosis": {"trendStructure": "EMA 10>20>50 정배열 확장", "volumeProfile": "2.1x 거래량 돌파", "fakeoutRisk": "LOW"}, '
            '"fundamentalAndCatalyst": {"catalysts": ["AI 랙 신제품 출시"], "earningsRisk": "실적 D-75로 여유", "macroAlignment": "RISK_ON 적합"}, '
            '"bearCase": ["매크로 금리 급등", "단기 과열 차익매물", "경쟁사 가격 인하"], '
            '"executionPlan": {"entryStrategy": "147.5 돌파 매수", "stopProtocol": "144 이탈 50% 축소", "trailingPlan": "2R 후 EMA20 트레일링"}, '
            '"checklist": [{"item": "시장 국면", "status": "PASS", "note": "RISK_ON"}]}'
        )
        return _FakeGeminiResp(200, {"candidates": [{"content": {"parts": [{"text": body}]}}]})

    monkeypatch.setattr("screener.ai_opinion.requests.post", _fake_deep_post)
    g_rep = generate_deep_report(context, DEFAULT_CONFIG)
    assert "gemini-4-hydrogen" in captured["url"]
    assert captured["thinking"] == {"thinkingLevel": "medium"}
    assert g_rep["aiSource"] == "Gemini API (gemini-4-hydrogen)"
    assert g_rep["fallbackReason"] == ""
    assert g_rep["confidence"] == 86
    assert g_rep["technicalDiagnosis"]["fakeoutRisk"] == "LOW"
    assert len(g_rep["bearCase"]) == 3


def test_enrich_missing_profiles_uses_cache_and_only_calls_gemini_for_unknown(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key")
    called_prompts: list[str] = []

    def _fake_profile_post(url, headers=None, json=None, timeout=None):
        prompt_text = json["contents"][0]["parts"][0]["text"]
        called_prompts.append(prompt_text)
        body = (
            '{"items": [{"ticker": "ZZZTEST", "sector": "모바일애드테크", '
            '"desc": "AI 기반 모바일 앱 광고 매칭 및 수익화 플랫폼 선도 기업"}]}'
        )
        return _FakeGeminiResp(200, {"candidates": [{"content": {"parts": [{"text": body}]}}]})

    monkeypatch.setattr("screener.ai_opinion.requests.post", _fake_profile_post)

    existing = {
        "CRWD": {
            "name": "CrowdStrike",
            "sector": "사이버보안",
            "desc": "AI 기반 클라우드 엔드포인트 보안 플랫폼 선도 기업",
            "source": "gemini",
        }
    }
    targets = [
        {"ticker": "CRWD", "name": "CrowdStrike", "market": "US", "sectorHint": "IT/반도체"},
        {"ticker": "NVDA", "name": "NVIDIA", "market": "US", "sectorHint": "AI반도체"},
        {"ticker": "ZZZTEST", "name": "TestGrowth", "market": "US", "sectorHint": "IT/반도체"},
    ]
    merged, added, err = enrich_missing_profiles(existing, targets, DEFAULT_CONFIG, use_gemini=True)
    assert err == ""
    assert added == 1
    # Only ZZZTEST should be sent to Gemini; CRWD is cached and NVDA is static
    assert len(called_prompts) == 1
    assert "ZZZTEST" in called_prompts[0]
    assert "CRWD" not in called_prompts[0]
    assert "NVDA" not in called_prompts[0]
    assert merged["ZZZTEST"]["source"] == "gemini"
    assert merged["ZZZTEST"]["sector"] == "모바일애드테크"
    assert merged["NVDA"]["source"] == "static"
    assert merged["CRWD"]["source"] == "gemini"


def test_preserve_existing_ai_fields_for_screen_only():
    new_doc = {
        "scanDate": "2026-12-07",
        "aiSource": "Quant-Rule Engine (내장 정량 AI)",
        "aiBriefing": "quant briefing",
        "aiTop3": [{"ticker": "NVDA", "reason": "quant", "source": "quant"}],
        "top20": [
            {
                "ticker": "NVDA",
                "close": 150.0,
                "ai_source": "quant",
                "ai_summary": "quant summary",
            }
        ],
    }
    existing_doc = {
        "scanDate": "2026-12-07",
        "aiSource": "Gemini API (gemini-3.5-flash-lite)",
        "aiBriefing": "gemini briefing",
        "aiTop3": [{"ticker": "NVDA", "reason": "AI pick", "source": "gemini"}],
        "deepReportTickers": ["NVDA"],
        "top20": [
            {
                "ticker": "NVDA",
                "close": 148.0,
                "ai_source": "gemini",
                "ai_summary": "gemini summary",
                "ai_grade": "★★★ (최우선)",
            }
        ],
    }
    merged = preserve_existing_ai_fields(new_doc, existing_doc)
    assert merged["aiSource"] == "Gemini API (gemini-3.5-flash-lite)"
    assert merged["aiBriefing"] == "gemini briefing"
    assert merged["aiTop3"][0]["source"] == "gemini"
    assert merged["deepReportTickers"] == ["NVDA"]
    assert merged["top20"][0]["close"] == 150.0
    assert merged["top20"][0]["ai_source"] == "gemini"
    assert merged["top20"][0]["ai_summary"] == "gemini summary"


def test_build_universe_always_includes_growth_and_kosdaq(monkeypatch):
    def _fake_wiki(url, col_candidates, **kwargs):
        if "S%26P_500" in url:
            return [f"SP{i}" for i in range(110)]
        return ["QQQ_MEMBER"]

    monkeypatch.setattr("screener.universe._wiki_tickers", _fake_wiki)
    us, kr = build_universe()

    for t in ("RBLX", "TSM", "SNOW", "NET", "VRT"):
        assert t in us
        assert get_ticker_sector(t) != ""
        assert get_ticker_desc(t) != ""

    for t in ("196170.KQ", "058470.KQ", "042700.KS"):
        assert t in kr
        assert get_ticker_sector(t) != ""
        assert get_ticker_desc(t) != ""


def test_classify_sector_group_tiers():
    for t in ("NVDA", "RBLX", "TSM", "058470.KQ"):
        assert classify_sector_group(t) == "TECH_SEMI"
    for t in ("196170.KQ", "LLY", "012450.KS"):
        assert classify_sector_group(t) == "GROWTH"
    for t in ("CAT", "JPM", "XOM"):
        assert classify_sector_group(t) == "CORE"
    # Traditional telco string '통신' must stay CORE unless AI/광통신 keyword present
    assert classify_sector_group("VZ_FAKE", "통신") == "CORE"


def test_evaluate_adaptive_box_momentum_surge_and_extension_cap():
    n = 120
    dates = pd.bdate_range("2026-01-02", periods=n)

    # 1) High-beta tech stock with ~15% 10d box width (ATR-adaptive should accept, fixed 12% would reject)
    base = np.linspace(80.0, 118.0, n - 16)
    pb = np.array([115.0, 110.0, 108.0, 110.0, 112.0])
    # 10-day box: low ~110, high ~128 -> ~14.1% box range; last bar breaks out above 128 on 1.8x volume
    box = np.array([114.0, 126.0, 113.0, 125.0, 114.5, 126.5, 115.0, 127.0, 116.0, 126.0])
    brk = np.array([130.0])
    c1 = np.concatenate([base, pb, box, brk])
    h1 = c1 * 1.022
    l1 = c1 * 0.978
    # Keep high/low envelope around box ~15% while maintaining high ATR
    o1 = c1 * 0.992
    v1 = np.full(n, 2_000_000.0)
    v1[-1] = 3_600_000.0
    df_wide_box = pd.DataFrame({"Open": o1, "High": h1, "Low": l1, "Close": c1, "Volume": v1}, index=dates)
    res_wide = evaluate("RBLX", df_wide_box, "US", DEFAULT_CONFIG, 1400.0, TEST_EQUITY, 1.0)
    assert res_wide is not None
    assert res_wide["box_range_pct"] > 12.0
    assert res_wide["sector_group"] == "TECH_SEMI"
    assert res_wide["tech_bonus"] == DEFAULT_CONFIG["tech_weight_bonus"]

    # 2) Steady momentum stair-step without deep pullback -> strong 20d high volume surge => MOMENTUM_SURGE
    surge_base = np.linspace(80.0, 120.0, n - 20)
    stair = np.linspace(120.5, 134.0, 19)
    surge_day = np.array([141.0])
    c2 = np.concatenate([surge_base, stair, surge_day])
    h2 = c2 * 1.01
    l2 = c2 * 0.99
    o2 = c2 * 0.99
    v2 = np.full(n, 2_000_000.0)
    v2[-1] = 3_600_000.0
    df_surge = pd.DataFrame({"Open": o2, "High": h2, "Low": l2, "Close": c2, "Volume": v2}, index=dates)
    res_surge = evaluate("TSM", df_surge, "US", DEFAULT_CONFIG, 1400.0, TEST_EQUITY, 1.0)
    assert res_surge is not None
    assert res_surge["signal"] == "MOMENTUM_SURGE"
    assert res_surge["ret20_pct"] >= 8.0
    assert res_surge["high52w_ratio"] >= 0.85

    # 3) >24% parabolic overextension above EMA20 must still be rejected
    c3 = np.concatenate([np.linspace(100.0, 110.0, n - 1), np.array([150.0])])
    df_ext = pd.DataFrame(
        {"Open": c3 * 0.99, "High": c3 * 1.01, "Low": c3 * 0.99, "Close": c3, "Volume": np.full(n, 3_000_000.0)},
        index=dates,
    )
    assert evaluate("NVDA", df_ext, "US", DEFAULT_CONFIG, 1400.0, TEST_EQUITY, 1.0) is None


def test_select_top_buckets_tech_bonus_quality_and_core_caps():
    rows = []
    # 12 CORE industrials across "산업재" and "건설" with high score
    for i in range(6):
        rows.append(
            {
                "ticker": f"IND_A_{i}",
                "sector": "산업재",
                "sector_group": "CORE",
                "signal": "BREAKOUT",
                "ret60_pct": 18.0 - i * 0.2,
                "high52w_ratio": 0.96,
                "vol_ratio": 1.6,
                "rank_score": 82.0 - i,
            }
        )
    for i in range(6):
        rows.append(
            {
                "ticker": f"IND_B_{i}",
                "sector": "건설/기계",
                "sector_group": "CORE",
                "signal": "BREAKOUT",
                "ret60_pct": 17.0 - i * 0.2,
                "high52w_ratio": 0.95,
                "vol_ratio": 1.5,
                "rank_score": 80.0 - i,
            }
        )
    # 15 TECH_SEMI stocks meeting quality gates
    for i in range(15):
        rows.append(
            {
                "ticker": f"TECH_{i}",
                "sector": "AI반도체",
                "sector_group": "TECH_SEMI",
                "signal": "MOMENTUM_SURGE",
                "ret60_pct": 22.0,
                "high52w_ratio": 0.97,
                "vol_ratio": 1.9,
                "rank_score": 79.0 - i * 0.5,
            }
        )
    # Weak ret60 negative tech stock (should fail Pass 1 quality gate for TOP 20 when others qualify)
    rows.append(
        {
            "ticker": "WEAK_TECH",
            "sector": "AI반도체",
            "sector_group": "TECH_SEMI",
            "signal": "WATCH",
            "ret60_pct": -5.0,
            "high52w_ratio": 0.72,
            "vol_ratio": 1.2,
            "rank_score": 85.0,
        }
    )

    df = pd.DataFrame(rows)
    top20, top50 = select_top_buckets(df, DEFAULT_CONFIG)

    assert len(top20) == 20
    assert len(top50) == len(rows)
    # TOP 20 must be exact prefix of TOP 50
    assert list(top20["ticker"]) == list(top50["ticker"][:20])
    # Quality gate excludes negative-60d / deep-off-52w-high WEAK_TECH from TOP 20
    assert "WEAK_TECH" not in set(top20["ticker"])
    # CORE caps in TOP 20: total <= 8 and max 3 per sector
    top20_core = top20[top20["sector_group"] == "CORE"]
    assert len(top20_core) <= DEFAULT_CONFIG["top20_max_core_total"]
    assert (top20_core["sector"].value_counts() <= DEFAULT_CONFIG["top20_max_core_per_sector"]).all()

    # Equal-stat TECH_SEMI vs CORE: tech_bonus lifts TECH_SEMI above CORE
    eq_df = pd.DataFrame(
        [
            {"ticker": "CAT_EQ", "sector": "산업재", "sector_group": "CORE", "ret60_pct": 15.0, "high52w_ratio": 0.92, "vol_ratio": 1.5, "rank_score": 60.0},
            {"ticker": "RBLX_EQ", "sector": "메타버스/게임플랫폼", "sector_group": "TECH_SEMI", "ret60_pct": 15.0, "high52w_ratio": 0.92, "vol_ratio": 1.5, "rank_score": 72.0},
        ]
    )
    eq_20, _ = select_top_buckets(eq_df, DEFAULT_CONFIG)
    assert list(eq_20["ticker"]) == ["RBLX_EQ", "CAT_EQ"]


def test_quant_opinion_supports_momentum_surge():
    row = {
        "signal": "MOMENTUM_SURGE",
        "vol_ratio": 2.3,
        "box_range_pct": 14.0,
        "ret60_pct": 32.0,
        "tech_bonus": 12.0,
        "stop_1": 135.0,
        "target_2r": 153.0,
        "entry": 141.0,
    }
    grade, op, score = quant_baseline_opinion(row, news_headline="TSMC Q4 AI chip demand surges")
    assert "★★★" in grade
    assert score >= 80
    assert "20일 신고가" in op

    structured = quant_structured_opinion(row, ["TSMC Q4 AI chip demand surges"])
    assert "20일 고점" in structured["ai_summary"]
    assert "EMA10/20" in structured["ai_risk"]


# ---------------------------------------------------------------------------
# scanDate anchoring (cron delay) / deep-analysis budget / equity default
# ---------------------------------------------------------------------------


def _bar_frame(last_date: str) -> pd.DataFrame:
    idx = pd.DatetimeIndex([pd.Timestamp(last_date)])
    return pd.DataFrame({"Open": [1.0], "High": [1.0], "Low": [1.0], "Close": [1.0], "Volume": [1.0]}, index=idx)


def _kst(y, m, d, hh=0, mm=0):
    import datetime as dt

    return dt.datetime(y, m, d, hh, mm, tzinfo=dt.timezone(dt.timedelta(hours=9)))


def test_resolve_scan_date_uses_latest_session_not_wall_clock():
    from screener.market_data import resolve_scan_date

    # Normal 07:30 KST run after the US close: US bars end Monday 12-15
    cache = {"NVDA": _bar_frame("2026-12-15"), "005930.KS": _bar_frame("2026-12-16")}
    assert resolve_scan_date(cache, _kst(2026, 12, 17, 7, 30)) == "2026-12-15"


def test_resolve_scan_date_does_not_drift_on_delayed_cron():
    from screener.market_data import resolve_scan_date

    # Same session (US 12-11 close) scanned 5 days late must keep the session date.
    cache = {"NVDA": _bar_frame("2026-12-11"), "SPY": _bar_frame("2026-12-11"), "005930.KS": _bar_frame("2026-12-16")}
    assert resolve_scan_date(cache, _kst(2026, 12, 16, 9, 55)) == "2026-12-11"
    # An 18h late cron run re-scans the same session and overwrites the same document.
    assert resolve_scan_date(cache, _kst(2026, 12, 12, 1, 0)) == "2026-12-11"


def test_resolve_scan_date_prefers_us_then_kr_then_wall_clock():
    from screener.market_data import resolve_scan_date

    kst_now = _kst(2026, 12, 17, 7, 30)
    assert resolve_scan_date({"005930.KS": _bar_frame("2026-12-16")}, kst_now) == "2026-12-16"
    assert resolve_scan_date({}, kst_now) == "2026-12-17"
    # Future-dated bars are ignored so a data glitch cannot move the date forward.
    assert resolve_scan_date({"NVDA": _bar_frame("2026-12-20")}, kst_now) == "2026-12-17"


def test_deep_analysis_budget_defaults_are_set():
    assert DEFAULT_CONFIG["deep_timeout_sec"] == 40
    assert DEFAULT_CONFIG["deep_max_retries"] == 1
    assert DEFAULT_CONFIG["deep_deadline_sec"] == 420


def test_generate_deep_report_applies_deep_budget_overrides(monkeypatch):
    captured: dict = {}

    def _fake_call(prompt, schema, cfg, thinking_level=None):
        captured.update(cfg)
        captured["thinking_level"] = thinking_level
        return None, "", "stub"

    monkeypatch.setattr("screener.deep_analysis._call_gemini_json", _fake_call)
    context = {
        "ticker": "NVDA",
        "name": "NVIDIA",
        "market": "US",
        "scanDate": "2026-12-15",
        "triggerSource": "top_pick",
        "candidate": {"ticker": "NVDA", "signal": "BREAKOUT", "close": 147.5},
        "priceSnap": {"close": 147.5},
        "fundamentals": {},
        "headlines": [],
    }
    rep = generate_deep_report(context, DEFAULT_CONFIG)
    assert captured["gemini_timeout_sec"] == 40
    assert captured["gemini_max_retries"] == 1
    assert captured["gemini_model"] == "gemini-4-hydrogen"
    assert "Quant-Rule" in rep["aiSource"]


def test_default_total_equity_is_generic_and_env_overridable(monkeypatch):
    import importlib

    import screener.config as config_mod

    assert config_mod.DEFAULT_TOTAL_EQUITY_KRW == 100_000_000
    assert DEFAULT_CONFIG["total_equity_krw"] == 100_000_000

    monkeypatch.setenv("TOTAL_EQUITY_KRW", "250_000_000")
    reloaded = importlib.reload(config_mod)
    try:
        assert reloaded.DEFAULT_CONFIG["total_equity_krw"] == 250_000_000
    finally:
        monkeypatch.delenv("TOTAL_EQUITY_KRW", raising=False)
        importlib.reload(config_mod)


class _FakeCollection:
    def __init__(self):
        self.docs = {}

    def document(self, doc_id):
        if doc_id not in self.docs:
            self.docs[doc_id] = _FakeDoc(doc_id)
        return self.docs[doc_id]

    def list_documents(self):
        return [self.document(d) for d in list(self.docs)]


class _FakeDoc:
    def __init__(self, doc_id):
        self.id = doc_id
        self.store = {}
        self.subs = {}

    def set(self, data, merge=False):
        if merge:
            self.store.update(data)
        else:
            self.store = dict(data)

    def collection(self, name):
        return self.subs.setdefault(name, _FakeCollection())


class _FakeDB:
    def __init__(self):
        self.colls = {}

    def collection(self, name):
        return self.colls.setdefault(name, _FakeCollection())


def test_save_deep_report_persists_each_ticker_immediately():
    from screener.deep_analysis import _save_deep_report

    db = _FakeDB()
    run_ref = db.collection("screener_runs").document("2026-12-15")
    saved: set = set()

    assert _save_deep_report(run_ref, "NVDA", {"verdict": "GO"}, saved) is True
    assert _save_deep_report(run_ref, "AMD", {"verdict": "WAIT"}, saved) is True

    reports = run_ref.subs["deep_reports"].docs
    assert reports["NVDA"].store["verdict"] == "GO"
    assert reports["AMD"].store["verdict"] == "WAIT"
    assert run_ref.store["deepReportTickers"] == ["AMD", "NVDA"]
    assert saved == {"NVDA", "AMD"}


def test_deep_batch_stops_at_deadline_and_keeps_finished_reports(monkeypatch):
    import screener.deep_analysis as deep

    db = _FakeDB()
    monkeypatch.setattr(deep, "_init_firestore_db", lambda: db)
    monkeypatch.setattr(
        deep,
        "_load_target_run_doc",
        lambda db_, scan_date="": {"scanDate": "2026-12-15", "usRegime": "RISK_ON", "krRegime": "CAUTION"},
    )
    monkeypatch.setattr(deep, "_fetch_portfolio_positions", lambda enabled=True: [])
    monkeypatch.setattr(deep, "_fetch_watchlist_items", lambda db_: [])
    monkeypatch.setattr(
        deep,
        "select_deep_analysis_targets",
        lambda run_doc, watchlist, max_daily=10, top_n=3: [
            {"ticker": "NVDA", "triggerSource": "top_pick", "candidate": None},
            {"ticker": "AMD", "triggerSource": "top_pick", "candidate": None},
        ],
    )
    monkeypatch.setattr(deep, "_build_context_for_ticker", lambda t, *a, **k: {"ticker": t})
    monkeypatch.setattr(
        deep, "generate_deep_report", lambda ctx, cfg: {"ticker": ctx["ticker"], "verdict": "GO", "confidence": 80, "aiSource": "stub"}
    )

    ticks = iter([0.0, 0.0, 500.0, 500.0])
    monkeypatch.setattr(deep.time, "monotonic", lambda: next(ticks, 500.0))
    monkeypatch.setattr("sys.argv", ["deep_analysis", "--batch"])

    deep.main()

    run_ref = db.collection("screener_runs").document("2026-12-15")
    reports = run_ref.subs["deep_reports"].docs
    assert list(reports) == ["NVDA"]  # AMD never started: deadline hit
    assert run_ref.store["deepReportTickers"] == ["NVDA"]
