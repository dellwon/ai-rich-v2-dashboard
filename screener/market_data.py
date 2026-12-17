"""Market data helpers, leverage detection, chunked Yahoo Finance fetcher, and EMA indicators."""
from __future__ import annotations

import datetime as dt
import math
import re
import time
import warnings
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf

warnings.filterwarnings("ignore")

LEV_TICKERS = {
    "SOXL", "SOXS", "TQQQ", "SQQQ", "UPRO", "SPXL", "SPXS", "TECL", "TECS",
    "FNGU", "FNGD", "WEBL", "WEBS", "LABU", "LABD", "TNA", "TZA", "UDOW",
    "SDOW", "QLD", "SSO", "SDS", "QID", "NVDL", "TSLL", "CONL", "BITX",
    "MSTU", "MSTX", "FAS", "FAZ", "YINN", "YANG", "BULZ",
}
LEV_PATTERN = re.compile(
    r"레버리지|인버스|\b2X\b|\b3X\b|Bull 3X|Bear 3X|ProShares Ultra|단일종목",
    re.I,
)


def to_num(x, default: float = 0.0) -> float:
    """Convert formatted numeric string ('1,234.5', '12.3%') or number to float."""
    if x is None:
        return default
    if isinstance(x, (int, float, np.number)):
        return default if (isinstance(x, float) and math.isnan(x)) else float(x)
    s = re.sub(r"[^0-9.\-]", "", str(x).replace(",", ""))
    if s in ("", "-", ".", "-."):
        return default
    try:
        return float(s)
    except ValueError:
        return default


def detect_leverage(ticker: str, name: str = "") -> bool:
    return (str(ticker).upper() in LEV_TICKERS) or bool(LEV_PATTERN.search(str(name or "")))


def is_kr_ticker(ticker: str) -> bool:
    return str(ticker or "").upper().endswith((".KS", ".KQ"))


def _last_bar_date(df: pd.DataFrame) -> Optional[dt.date]:
    """Return the date of the last OHLCV bar, or None when it cannot be read."""
    try:
        if df is None or len(df) == 0:
            return None
        last = df.index[-1]
        if hasattr(last, "date"):
            return last.date()
        return dt.date.fromisoformat(str(last)[:10])
    except Exception:
        return None


def resolve_scan_date(
    ohlcv_cache: Dict[str, pd.DataFrame],
    now_kst: Optional[dt.datetime] = None,
    prefer: str = "US",
) -> str:
    """Resolve scanDate from the trading session the data actually covers.

    GitHub Actions cron (22:30 UTC) can start 5-18 hours late, so deriving scanDate from
    the run's wall clock shifted it by a day and skipped dates. The latest session present
    in the fetched OHLCV bars is stable whenever the job runs: a delayed run re-scans the
    same session and overwrites the same screener_runs document instead of creating a new
    (shifted) one. US sessions are preferred because regime and universe are US-led;
    KR-only runs fall back to Korean sessions, and an empty cache to the KST wall clock.
    """
    now = now_kst or dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
    today = now.date()
    us_dates: List[dt.date] = []
    kr_dates: List[dt.date] = []
    for ticker, df in (ohlcv_cache or {}).items():
        d = _last_bar_date(df)
        if d is None or d > today:
            continue
        (kr_dates if is_kr_ticker(ticker) else us_dates).append(d)

    if str(prefer).upper() == "KR":
        primary, secondary = kr_dates, us_dates
    else:
        primary, secondary = us_dates, kr_dates

    if primary:
        chosen, basis = max(primary), ("KR" if prefer.upper() == "KR" else "US")
    elif secondary:
        chosen, basis = max(secondary), ("US" if prefer.upper() == "KR" else "KR")
    else:
        chosen, basis = today, "wall-clock"

    print(
        f"[SCANDATE] scanDate={chosen.isoformat()} (latest {basis} session close | "
        f"run at {now.strftime('%Y-%m-%d %H:%M')} KST)",
        flush=True,
    )
    return chosen.isoformat()


def _extract(raw: Optional[pd.DataFrame], t: str, single: bool) -> Optional[pd.DataFrame]:
    """Extract single-ticker OHLCV DataFrame regardless of yfinance MultiIndex shape."""
    if raw is None or len(raw) == 0:
        return None
    cols = raw.columns
    if isinstance(cols, pd.MultiIndex):
        lvl0 = cols.get_level_values(0)
        if t in lvl0:
            df = raw[t]
        elif single and cols.nlevels == 2:
            df = raw.droplevel(1, axis=1)
        else:
            return None
    else:
        if not single:
            return None
        df = raw
    df = df.copy()
    if "Close" not in df.columns:
        return None
    df = df.dropna(subset=["Close"])
    return df if len(df) else None


def fetch_chunked(
    tickers: List[str],
    period: str = "1y",
    chunk: int = 50,
    pause: float = 0.5,
    retries: int = 2,
    min_bars: int = 20,
) -> Tuple[Dict[str, pd.DataFrame], List[str]]:
    """Chunked batch download with exponential backoff (2s/4s). Never aborts on single failure."""
    tickers = list(dict.fromkeys(tickers))
    out: Dict[str, pd.DataFrame] = {}
    failed: List[str] = []
    for i in range(0, len(tickers), chunk):
        part = tickers[i : i + chunk]
        raw = None
        for att in range(retries + 1):
            try:
                raw = yf.download(
                    part if len(part) > 1 else part[0],
                    period=period,
                    group_by="ticker",
                    threads=True,
                    progress=False,
                    auto_adjust=False,
                )
                if raw is not None and len(raw):
                    break
            except Exception:
                pass
            if att < retries:
                time.sleep(2 ** (att + 1))
        for t in part:
            df = _extract(raw, t, single=(len(part) == 1))
            if df is not None and len(df) >= min_bars:
                out[t] = df
            else:
                failed.append(t)
        if i + chunk < len(tickers):
            time.sleep(pause)
    return out, failed


def get_usdkrw(default: float = 1400.0) -> Tuple[float, bool]:
    try:
        raw = yf.download("USDKRW=X", period="5d", progress=False, auto_adjust=False)
        df = _extract(raw, "USDKRW=X", single=True)
        if df is not None and len(df):
            v = float(df["Close"].iloc[-1])
            if 900 < v < 2500:
                return v, True
    except Exception:
        pass
    return default, False


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    for n in (10, 20, 50):
        d[f"EMA{n}"] = d["Close"].ewm(span=n, adjust=False).mean()
    d["VolAvg20"] = d["Volume"].rolling(20).mean()
    prev_close = d["Close"].shift(1)
    tr = pd.concat(
        [
            (d["High"] - d["Low"]).abs(),
            (d["High"] - prev_close).abs(),
            (d["Low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    d["ATR14"] = tr.rolling(14, min_periods=5).mean()
    d["ATRP14"] = (d["ATR14"] / d["Close"]).replace([math.inf, -math.inf], 0.0).fillna(0.0)
    return d
