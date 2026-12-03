"""Multi-market universe builder: S&P500 + NASDAQ100 + US ETFs (26) + KOSPI Large 50."""
from __future__ import annotations

import io
from typing import List, Tuple

import pandas as pd
import requests

from .market_data import detect_leverage

UA = {"User-Agent": "Mozilla/5.0"}

FALLBACK_US = [
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "AVGO", "TSLA", "BRK-B", "LLY",
    "JPM", "V", "UNH", "XOM", "MA", "COST", "HD", "PG", "NFLX", "AMD",
    "ORCL", "CRM", "ADBE", "CSCO", "ABBV", "MRK", "KO", "PEP", "TMO", "LIN",
    "ACN", "MCD", "QCOM", "TXN", "INTU", "AMAT", "MU", "LRCX", "PANW", "NOW",
    "GE", "CAT", "GEV", "VRT", "ANET", "CIEN", "CLS", "PLTR", "UBER", "SNOW",
]

ETF_US = [
    "SPY", "QQQ", "SMH", "SOXX", "XLK", "XLE", "XLF", "XLV", "XLI", "XLU",
    "XLY", "XLP", "XLB", "XLRE", "GLD", "SLV", "IWM", "DIA", "VOO", "VTI",
    "TLT", "IBIT", "XBI", "ITA", "URA", "COPX",
]

KOSPI_LARGE = [
    "005930", "000660", "373220", "207940", "005380", "000270", "068270", "105560", "055550", "005490",
    "035420", "012330", "028260", "051910", "006400", "035720", "086790", "003670", "066570", "015760",
    "032830", "034730", "096770", "017670", "033780", "030200", "316140", "009150", "010130", "003550",
    "011200", "018260", "034020", "042660", "009540", "329180", "012450", "267260", "010120", "402340",
    "047050", "000810", "024110", "138040", "259960", "352820", "011070", "090430", "323410", "000100",
]

NAME_MAP: dict[str, str] = {
    # KOSPI 50
    "005930.KS": "삼성전자", "000660.KS": "SK하이닉스", "373220.KS": "LG에너지솔루션", "207940.KS": "삼성바이오로직스",
    "005380.KS": "현대차", "000270.KS": "기아", "068270.KS": "셀트리온", "105560.KS": "KB금융",
    "055550.KS": "신한지주", "005490.KS": "POSCO홀딩스", "035420.KS": "NAVER", "012330.KS": "현대모비스",
    "028260.KS": "삼성물산", "051910.KS": "LG화학", "006400.KS": "삼성SDI", "035720.KS": "카카오",
    "086790.KS": "하나금융지주", "003670.KS": "포스코퓨처엠", "066570.KS": "LG전자", "015760.KS": "한국전력",
    "032830.KS": "삼성생명", "034730.KS": "SK", "096770.KS": "SK이노베이션", "017670.KS": "SK텔레콤",
    "033780.KS": "KT&G", "030200.KS": "KT", "316140.KS": "우리금융지주", "009150.KS": "삼성전기",
    "010130.KS": "고려아연", "003550.KS": "LG", "011200.KS": "HMM", "018260.KS": "삼성에스디에스",
    "034020.KS": "두산에너빌리티", "042660.KS": "한화오션", "009540.KS": "HD한국조선해양", "329180.KS": "HD현대중공업",
    "012450.KS": "한화에어로스페이스", "267260.KS": "HD현대일렉트릭", "010120.KS": "LS ELECTRIC", "402340.KS": "SK스퀘어",
    "047050.KS": "포스코인터내셔널", "000810.KS": "삼성화재", "024110.KS": "기업은행", "138040.KS": "메리츠금융지주",
    "259960.KS": "크래프톤", "352820.KS": "하이브", "011070.KS": "LG이노텍", "090430.KS": "아모레퍼시픽",
    "323410.KS": "카카오뱅크", "000100.KS": "유한양행",
    # US ETFs
    "SPY": "SPDR S&P 500 ETF", "QQQ": "Invesco QQQ (나스닥100)", "SMH": "VanEck 반도체 ETF", "SOXX": "iShares 반도체 ETF",
    "XLK": "SPDR 기술주 ETF", "XLE": "SPDR 에너지 ETF", "XLF": "SPDR 금융 ETF", "XLV": "SPDR 헬스케어 ETF",
    "XLI": "SPDR 산업재 ETF", "XLU": "SPDR 유틸리티 ETF", "XLY": "SPDR 경기소비재 ETF", "XLP": "SPDR 필수소비재 ETF",
    "XLB": "SPDR 소재 ETF", "XLRE": "SPDR 리츠 ETF", "GLD": "SPDR 금 ETF", "SLV": "iShares 은 ETF",
    "IWM": "iShares 러셀2000 ETF", "DIA": "SPDR 다우존스 ETF", "VOO": "Vanguard S&P 500 ETF", "VTI": "Vanguard 미국 전체시장 ETF",
    "TLT": "iShares 미국 장기국채 ETF", "IBIT": "iShares 비트코인 현물 ETF", "XBI": "SPDR 바이오테크 ETF",
    "ITA": "iShares 미국 항공우주·방산 ETF", "URA": "Global X 우라늄 ETF", "COPX": "Global X 구리 광산 ETF",
    # US Blue Chips
    "AAPL": "Apple", "MSFT": "Microsoft", "NVDA": "NVIDIA", "AMZN": "Amazon", "GOOGL": "Alphabet (Google)",
    "META": "Meta Platforms", "AVGO": "Broadcom", "TSLA": "Tesla", "BRK-B": "Berkshire Hathaway", "LLY": "Eli Lilly",
    "JPM": "JPMorgan Chase", "V": "Visa", "UNH": "UnitedHealth", "XOM": "ExxonMobil", "MA": "Mastercard",
    "COST": "Costco", "HD": "Home Depot", "PG": "Procter & Gamble", "NFLX": "Netflix", "AMD": "AMD",
    "ORCL": "Oracle", "CRM": "Salesforce", "ADBE": "Adobe", "CSCO": "Cisco", "ABBV": "AbbVie",
    "MRK": "Merck", "KO": "Coca-Cola", "PEP": "PepsiCo", "TMO": "Thermo Fisher", "LIN": "Linde",
    "ACN": "Accenture", "MCD": "McDonald's", "QCOM": "Qualcomm", "TXN": "Texas Instruments", "INTU": "Intuit",
    "AMAT": "Applied Materials", "MU": "Micron Technology", "LRCX": "Lam Research", "PANW": "Palo Alto Networks", "NOW": "ServiceNow",
    "GE": "GE Aerospace", "CAT": "Caterpillar", "GEV": "GE Vernova", "VRT": "Vertiv Holdings", "ANET": "Arista Networks",
    "CIEN": "Ciena", "CLS": "Celestica", "PLTR": "Palantir", "UBER": "Uber", "SNOW": "Snowflake",
}


def get_ticker_name(ticker: str) -> str:
    t = str(ticker).strip()
    return NAME_MAP.get(t, NAME_MAP.get(t.replace(".KQ", ".KS"), t))


def _wiki_tickers(
    url: str,
    col_candidates: List[str],
    name_candidates: Tuple[str, ...] = ("Security", "Company", "Name"),
) -> List[str]:
    html = requests.get(url, headers=UA, timeout=20).text
    for tbl in pd.read_html(io.StringIO(html)):
        for c in col_candidates:
            if c in tbl.columns:
                ncol = next((nc for nc in name_candidates if nc in tbl.columns), None)
                out: List[str] = []
                for _, r in tbl.iterrows():
                    raw_sym = r[c]
                    if pd.isna(raw_sym):
                        continue
                    sym = str(raw_sym).strip().replace(".", "-")
                    out.append(sym)
                    if ncol and pd.notna(r[ncol]) and sym not in NAME_MAP:
                        NAME_MAP[sym] = str(r[ncol]).strip()
                return out
    return []


def build_universe() -> Tuple[List[str], List[str]]:
    us: List[str] = []
    try:
        us += _wiki_tickers("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", ["Symbol"])
    except Exception as e:
        print("[WARN] S&P500 list fetch failed -> using fallback:", e)
    try:
        us += _wiki_tickers("https://en.wikipedia.org/wiki/Nasdaq-100", ["Ticker", "Symbol"])
    except Exception as e:
        print("[WARN] NASDAQ100 list fetch failed:", e)
    if len(us) < 100:
        us += FALLBACK_US
    us += ETF_US
    us = [t for t in dict.fromkeys(us) if not detect_leverage(t)]
    kr = [c + ".KS" for c in KOSPI_LARGE]
    return us, kr
