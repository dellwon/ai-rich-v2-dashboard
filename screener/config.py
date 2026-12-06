"""Configuration defaults for RichSheet v2 Screener (ARCH-PORT-001)."""
from __future__ import annotations

DEFAULT_CONFIG: dict = {
    "sheet_top_n": 50,
    "top_n": 20,
    "gemini_model": "gemini-2.5-flash",
    "total_equity_krw": 264_000_000,
    "risk_pct": 0.01,
    "max_pos_pct": 0.10,
    "min_dollar_vol": {"US": 20_000_000, "KR": 10_000_000_000},
    "max_box_range": 0.12,
    "min_vol_ratio": 1.2,
    "watch_gap": 0.03,
    "max_extension": 0.12,
    "early_top_n": 25,
    "early_risk_mult": 0.5,
    "early_min_vol_ratio": 1.3,
    "early_max_extension": 0.15,
    "early_converge_gap": 0.03,
    "aligned_top_n": 30,
    "aligned_lookback_days": 10,
    "aligned_max_extension": 0.15,
    "regime_factor": {"RISK_ON": 1.0, "CAUTION": 0.5, "RISK_OFF": 0.25},
    "chunk": 50,
    "chart_bars": 260,
    "retain_chart_runs": 30,
    "retain_run_docs": 180,
}
