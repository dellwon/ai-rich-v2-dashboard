"""Configuration defaults for RichSheet v2 Screener (ARCH-PORT-001)."""
from __future__ import annotations

import os

# Generic, non-personal equity baseline. Real account size is supplied through the
# TOTAL_EQUITY_KRW environment variable (GitHub Actions secret) and never committed.
DEFAULT_TOTAL_EQUITY_KRW = 100_000_000


def _env_number(name: str, default: float | int) -> float | int:
    """Read a numeric environment override, falling back to the generic default."""
    raw = os.environ.get(name, "").strip().replace(",", "").replace("_", "")
    if not raw:
        return default
    try:
        val = float(raw)
    except ValueError:
        return default
    return int(val) if val.is_integer() else val


DEFAULT_CONFIG: dict = {
    "sheet_top_n": 50,
    "top_n": 20,
    "gemini_model": "gemini-3.5-flash-lite",
    "gemini_fallback_models": ["gemini-3.8-flash", "gemini-4-hydrogen"],
    "ai_aligned_limit": 15,
    "ai_early_limit": 15,
    "ai_news_limit": 3,
    "gemini_timeout_sec": 60,
    "gemini_max_retries": 2,
    "deep_gemini_model": "gemini-4-hydrogen",
    "deep_gemini_fallback_models": ["gemini-3.8-flash", "gemini-3.5-flash-lite"],
    "deep_thinking_level": "medium",
    "deep_top_n": 3,
    "deep_max_daily": 10,
    "deep_news_limit": 5,
    "deep_timeout_sec": 40,
    "deep_max_retries": 1,
    "deep_deadline_sec": 420,
    "total_equity_krw": _env_number("TOTAL_EQUITY_KRW", DEFAULT_TOTAL_EQUITY_KRW),
    "risk_pct": 0.01,
    "max_pos_pct": 0.10,
    "min_dollar_vol": {"US": 20_000_000, "KR": 10_000_000_000},
    "max_box_range": 0.12,
    "max_box_range_cap": 0.22,
    "box_atr_mult": 4.5,
    "min_vol_ratio": 1.2,
    "watch_gap": 0.03,
    "max_extension": 0.14,
    "max_extension_cap": 0.24,
    "ext_atr_mult": 4.5,
    "surge_min_vol_ratio": 1.5,
    "surge_min_ret20": 0.08,
    "surge_min_52w_ratio": 0.85,
    "early_top_n": 25,
    "early_risk_mult": 0.5,
    "early_min_vol_ratio": 1.3,
    "early_max_extension": 0.20,
    "early_converge_gap": 0.03,
    "aligned_top_n": 30,
    "aligned_lookback_days": 10,
    "aligned_prior_no_align_days": 63,
    "aligned_min_downtrend_days": 15,
    "aligned_max_extension": 0.20,
    "tech_weight_bonus": 12.0,
    "growth_weight_bonus": 6.0,
    "top20_min_ret60_pct": 0.0,
    "top20_min_52w_ratio": 0.80,
    "top20_min_score": 45.0,
    "top20_max_core_per_sector": 3,
    "top20_max_core_total": 8,
    "top50_max_core_per_sector": 8,
    "regime_factor": {"RISK_ON": 1.0, "CAUTION": 0.5, "RISK_OFF": 0.25},
    "chunk": 50,
    "chart_bars": 260,
    "retain_chart_runs": 30,
    "retain_run_docs": 180,
}
