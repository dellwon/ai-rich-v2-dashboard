"""Multi-market universe builder: S&P500 + NASDAQ100 + Always-Include US Growth + US ETFs + KOSPI/KOSDAQ."""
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

ALWAYS_INCLUDE_US = [
    # Semi / AI HW / Networking
    "TSM", "ASML", "ARM", "MRVL", "VRT", "CLS", "CIEN", "ALAB", "CRDO", "COHR",
    "LITE", "SMCI", "FN", "MPWR", "LSCC", "RMBS", "ONTO", "TER", "WDC", "STX",
    # AI / Cloud / Security / SaaS / Power / Quantum
    "SNOW", "NET", "CRWD", "DDOG", "ZS", "MDB", "APP", "PLTR", "SHOP", "IOT",
    "GTLB", "MNDY", "ESTC", "CFLT", "PATH", "SOUN", "TEM", "NBIS", "SMR", "OKLO",
    "VST", "CEG", "IONQ", "RGTI",
    # Consumer Tech / Gaming / Fintech / Momentum
    "RBLX", "RDDT", "SPOT", "SE", "DUOL", "U", "HOOD", "SOFI", "AFRM", "COIN",
    "MSTR", "NU", "TOST", "UPST", "CVNA", "HIMS", "DKNG", "CAVA", "MELI",
    # Space / Defense / Robotics
    "RKLB", "ASTS", "KTOS", "AVAV", "SYM",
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

KOSPI_EXTRA_GROWTH = ["042700", "064350", "079550", "272210", "298040"]

KOSDAQ_GROWTH = [
    "196170", "058470", "403870", "039030", "357780", "240810",
    "095340", "277810", "141080", "214150", "247540", "086520",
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
    # Always-Include US Growth & Tech
    "TSM": "TSMC", "ASML": "ASML", "ARM": "Arm Holdings", "MRVL": "Marvell Technology",
    "ALAB": "Astera Labs", "CRDO": "Credo Technology", "COHR": "Coherent", "LITE": "Lumentum",
    "SMCI": "Super Micro Computer", "FN": "Fabrinet", "MPWR": "Monolithic Power Systems",
    "LSCC": "Lattice Semiconductor", "RMBS": "Rambus", "ONTO": "Onto Innovation",
    "TER": "Teradyne", "WDC": "Western Digital", "STX": "Seagate Technology",
    "NET": "Cloudflare", "CRWD": "CrowdStrike", "DDOG": "Datadog", "ZS": "Zscaler",
    "MDB": "MongoDB", "APP": "AppLovin", "SHOP": "Shopify", "IOT": "Samsara",
    "GTLB": "GitLab", "MNDY": "monday.com", "ESTC": "Elastic", "CFLT": "Confluent",
    "PATH": "UiPath", "SOUN": "SoundHound AI", "TEM": "Tempus AI", "NBIS": "Nebius Group",
    "SMR": "NuScale Power", "OKLO": "Oklo", "VST": "Vistra", "CEG": "Constellation Energy",
    "IONQ": "IonQ", "RGTI": "Rigetti Computing",
    "RBLX": "Roblox", "RDDT": "Reddit", "SPOT": "Spotify", "SE": "Sea Limited",
    "DUOL": "Duolingo", "U": "Unity Software", "HOOD": "Robinhood Markets", "SOFI": "SoFi Technologies",
    "AFRM": "Affirm Holdings", "COIN": "Coinbase", "MSTR": "MicroStrategy", "NU": "Nu Holdings",
    "TOST": "Toast", "UPST": "Upstart Holdings", "CVNA": "Carvana", "HIMS": "Hims & Hers Health",
    "DKNG": "DraftKings", "CAVA": "CAVA Group", "MELI": "MercadoLibre",
    "RKLB": "Rocket Lab", "ASTS": "AST SpaceMobile", "KTOS": "Kratos Defense",
    "AVAV": "AeroVironment", "SYM": "Symbotic",
    # KOSPI Extra Growth
    "042700.KS": "한미반도체", "064350.KS": "현대로템", "079550.KS": "LIG넥스원",
    "272210.KS": "한화시스템", "298040.KS": "효성중공업",
    # KOSDAQ Growth
    "196170.KQ": "알테오젠", "058470.KQ": "리노공업", "403870.KQ": "HPSP",
    "039030.KQ": "이오테크닉스", "357780.KQ": "솔브레인", "240810.KQ": "원익IPS",
    "095340.KQ": "ISC", "277810.KQ": "레인보우로보틱스", "141080.KQ": "리가켐바이오",
    "214150.KQ": "클래시스", "247540.KQ": "에코프로비엠", "086520.KQ": "에코프로",
}

GICS_KO: dict[str, str] = {
    "Information Technology": "IT/반도체",
    "Technology": "IT/테크",
    "Health Care": "헬스케어",
    "Financials": "금융",
    "Consumer Discretionary": "경기소비재",
    "Consumer Staples": "필수소비재",
    "Industrials": "산업재",
    "Energy": "에너지",
    "Utilities": "유틸리티",
    "Real Estate": "부동산",
    "Materials": "소재",
    "Basic Materials": "소재",
    "Communication Services": "커뮤니케이션",
    "Telecommunications": "통신",
}

SECTOR_MAP: dict[str, str] = {
    # KOSPI 50
    "005930.KS": "반도체/전자", "000660.KS": "반도체", "373220.KS": "2차전지", "207940.KS": "바이오CDMO",
    "005380.KS": "자동차", "000270.KS": "자동차", "068270.KS": "바이오", "105560.KS": "금융지주",
    "055550.KS": "금융지주", "005490.KS": "철강/소재", "035420.KS": "인터넷/AI", "012330.KS": "자동차부품",
    "028260.KS": "상사/건설", "051910.KS": "화학/전지소재", "006400.KS": "2차전지", "035720.KS": "인터넷/플랫폼",
    "086790.KS": "금융지주", "003670.KS": "전지소재", "066570.KS": "가전/전장", "015760.KS": "전력유틸리티",
    "032830.KS": "보험", "034730.KS": "지주/에너지", "096770.KS": "정유/배터리", "017670.KS": "통신/AI",
    "033780.KS": "필수소비재", "030200.KS": "통신/클라우드", "316140.KS": "금융지주", "009150.KS": "전자부품",
    "010130.KS": "비철금속", "003550.KS": "지주", "011200.KS": "해운", "018260.KS": "IT서비스",
    "034020.KS": "원전/발전", "042660.KS": "조선/방산", "009540.KS": "조선지주", "329180.KS": "조선/엔진",
    "012450.KS": "방산/우주", "267260.KS": "전력기기", "010120.KS": "전력기기", "402340.KS": "반도체투자",
    "047050.KS": "종합상사/에너지", "000810.KS": "손해보험", "024110.KS": "은행", "138040.KS": "금융지주",
    "259960.KS": "게임", "352820.KS": "엔터테인먼트", "011070.KS": "전자부품", "090430.KS": "화장품",
    "323410.KS": "인터넷은행", "000100.KS": "제약/바이오",
    # US ETFs
    "SPY": "지수ETF", "QQQ": "지수ETF", "SMH": "반도체ETF", "SOXX": "반도체ETF",
    "XLK": "섹터ETF", "XLE": "에너지ETF", "XLF": "금융ETF", "XLV": "헬스케어ETF",
    "XLI": "산업재ETF", "XLU": "유틸리티ETF", "XLY": "소비재ETF", "XLP": "소비재ETF",
    "XLB": "소재ETF", "XLRE": "리츠ETF", "GLD": "원자재ETF", "SLV": "원자재ETF",
    "IWM": "지수ETF", "DIA": "지수ETF", "VOO": "지수ETF", "VTI": "지수ETF",
    "TLT": "채권ETF", "IBIT": "가상자산ETF", "XBI": "바이오ETF",
    "ITA": "방산ETF", "URA": "원자력ETF", "COPX": "원자재ETF",
    # US Blue Chips
    "AAPL": "빅테크/하드웨어", "MSFT": "클라우드/AI", "NVDA": "AI반도체", "AMZN": "클라우드/커머스",
    "GOOGL": "검색/AI/클라우드", "META": "소셜/AI광고", "AVGO": "AI반도체/SW", "TSLA": "전기차/로보틱스",
    "BRK-B": "투자지주/보험", "LLY": "제약/비만치료제", "JPM": "투자은행", "V": "결제네트워크",
    "UNH": "헬스케어보험", "XOM": "석유/에너지", "MA": "결제네트워크", "COST": "회원제유통",
    "HD": "홈인테리어유통", "PG": "생활소비재", "NFLX": "스트리밍", "AMD": "반도체/GPU",
    "ORCL": "엔터프라이즈DB/클라우드", "CRM": "클라우드CRM", "ADBE": "크리에이티브SW", "CSCO": "네트워크장비",
    "ABBV": "제약/면역학", "MRK": "제약/항암제", "KO": "음료/필수소비", "PEP": "음료/스낵",
    "TMO": "생명과학장비", "LIN": "산업용가스", "ACN": "IT컨설팅", "MCD": "글로벌외식",
    "QCOM": "모바일반도체", "TXN": "아날로그반도체", "INTU": "세무/핀테크SW", "AMAT": "반도체장비",
    "MU": "메모리반도체(HBM)", "LRCX": "반도체식각장비", "PANW": "사이버보안", "NOW": "엔터프라이즈SaaS",
    "GE": "항공엔진", "CAT": "건설/광산기계", "GEV": "전력터빈/그리드", "VRT": "데이터센터전력/냉각",
    "ANET": "AI네트워크스위치", "CIEN": "광통신네트워크", "CLS": "AI서버EMS제조", "PLTR": "AI데이터플랫폼",
    "UBER": "모빌리티/배달", "SNOW": "데이터클라우드",
    # Always-Include US Growth & Tech
    "TSM": "파운드리반도체", "ASML": "반도체노광장비", "ARM": "반도체설계IP", "MRVL": "AI네트워킹칩",
    "ALAB": "AI데이터연결칩", "CRDO": "고속연결반도체", "COHR": "광트랜시버/레이저", "LITE": "광통신부품",
    "SMCI": "AI서버인프라", "FN": "광패키징EMS", "MPWR": "전력반도체",
    "LSCC": "저전력FPGA", "RMBS": "메모리인터페이스칩", "ONTO": "HBM계측장비",
    "TER": "반도체테스트장비", "WDC": "데이터스토리지", "STX": "대용량스토리지",
    "NET": "클라우드보안/CDN", "CRWD": "사이버보안", "DDOG": "클라우드모니터링", "ZS": "제로트러스트보안",
    "MDB": "개발자DB클라우드", "APP": "모바일애드테크/AI", "SHOP": "이커머스SaaS", "IOT": "산업AI플랫폼",
    "GTLB": "DevSecOps플랫폼", "MNDY": "업무협업SaaS", "ESTC": "검색/AI데이터SW", "CFLT": "실시간데이터스트리밍",
    "PATH": "AI업무자동화", "SOUN": "음성AI플랫폼", "TEM": "의료AI데이터", "NBIS": "AI클라우드인프라",
    "SMR": "소형모듈원전(SMR)", "OKLO": "차세대원전(SMR)", "VST": "AI전력발전", "CEG": "원전/청정전력",
    "IONQ": "양자컴퓨팅", "RGTI": "양자컴퓨팅",
    "RBLX": "메타버스/게임플랫폼", "RDDT": "커뮤니티/AI데이터", "SPOT": "오디오스트리밍", "SE": "글로벌게임/커머스",
    "DUOL": "에듀테크/AI", "U": "3D게임엔진/AI", "HOOD": "리테일핀테크", "SOFI": "디지털핀테크은행",
    "AFRM": "BNPL핀테크", "COIN": "가상자산거래소", "MSTR": "비트코인재무/SW", "NU": "중남미디지털은행",
    "TOST": "외식결제SaaS", "UPST": "AI대출심사핀테크", "CVNA": "온라인중고차플랫폼", "HIMS": "원격헬스케어플랫폼",
    "DKNG": "온라인스포츠베팅", "CAVA": "패스트캐주얼외식", "MELI": "중남미이커머스/핀테크",
    "RKLB": "우주발사체/위성", "ASTS": "위성직접통신", "KTOS": "무인방산드론",
    "AVAV": "드론/배회폭탄방산", "SYM": "AI물류로보틱스",
    # KOSPI Extra Growth
    "042700.KS": "HBM반도체장비", "064350.KS": "방산/철도차량", "079550.KS": "방산/유도무기",
    "272210.KS": "방산전자/위성", "298040.KS": "초고압전력기기",
    # KOSDAQ Growth
    "196170.KQ": "바이오플랫폼", "058470.KQ": "반도체테스트소켓", "403870.KQ": "고압어닐링장비",
    "039030.KQ": "반도체레이저장비", "357780.KQ": "반도체특수가스/소재", "240810.KQ": "반도체증착장비",
    "095340.KQ": "반도체테스트소켓", "277810.KQ": "협동로봇/로보틱스", "141080.KQ": "ADC항암바이오",
    "214150.KQ": "미용의료기기", "247540.KQ": "2차전지양극재", "086520.KQ": "2차전지소재지주",
}

DESC_MAP: dict[str, str] = {
    # KOSPI 50
    "005930.KS": "글로벌 메모리 반도체(DRAM·NAND) 및 스마트폰·가전 선도 기업",
    "000660.KS": "AI 가속기 핵심 HBM 및 고성능 메모리 반도체 주력 제조사",
    "373220.KS": "글로벌 전기차·ESS용 대형 리튬이온 배터리 셀 제조 1위권 기업",
    "207940.KS": "글로벌 최대 규모 바이오의약품 위탁개발생산(CDMO) 기업",
    "005380.KS": "글로벌 완성차·하이브리드·전기차 및 로보틱스 그룹 주력사",
    "000270.KS": "고수익 RV·전기차 라인업을 보유한 글로벌 완성차 제조사",
    "068270.KS": "자가면역·항암 바이오시밀러 및 신약 개발 글로벌 바이오 기업",
    "105560.KS": "국내 최대 리테일·기업금융 네트워크를 보유한 대표 금융지주",
    "055550.KS": "은행·카드·증권·보험 균형 포트폴리오를 갖춘 대형 금융지주",
    "005490.KS": "일관제철 철강과 리튬·양극재 등 2차전지 소재를 영위하는 지주사",
    "035420.KS": "국내 검색·커머스·웹툰 및 하이퍼클로바X AI 플랫폼 기업",
    "012330.KS": "현대차그룹 핵심 전동화·자율주행 모듈 및 A/S 부품 제조사",
    "028260.KS": "건설·상사·바이오(삼바 지분) 포트폴리오를 보유한 삼성 핵심사",
    "051910.KS": "석유화학·첨단소재(양극재)·생명과학을 아우르는 종합 화학 기업",
    "006400.KS": "프리미엄 전기차 배터리 및 전자재료 중심 2차전지 제조사",
    "035720.KS": "메신저·핀테크·모빌리티·엔터 생태계를 보유한 모바일 플랫폼",
    "086790.KS": "외환·기업금융에 강점을 지닌 국내 주요 종합 금융지주",
    "003670.KS": "포스코그룹의 양극재·음극재 등 2차전지 핵심소재 전문 기업",
    "066570.KS": "글로벌 프리미엄 생활가전·TV 및 전기차 전장(VS) 부품 제조사",
    "015760.KS": "국내 전력 송배전·판매를 독점 담당하는 대표 에너지 공기업",
    "032830.KS": "국내 최대 생명보험사 및 삼성전자 지분 보유 금융 계열사",
    "034730.KS": "반도체·에너지·바이오 자회사를 거느린 SK그룹 사업형 지주사",
    "096770.KS": "정유·석유화학 및 SK온 배터리를 보유한 에너지·소재 지주사",
    "017670.KS": "국내 유무선 통신 1위 사업자이자 AI 데이터센터 인프라 기업",
    "033780.KS": "고배당 담배·전자담배 및 홍삼(정관장) 건기식 대표 소비재 기업",
    "030200.KS": "유무선 통신망·IDC·클라우드·B2B AX 사업을 영위하는 통신사",
    "316140.KS": "기업금융·은행 중심의 저평가 고배당 종합 금융지주사",
    "009150.KS": "AI 서버·전장용 MLCC 및 반도체 패키지 기판(FC-BGA) 제조사",
    "010130.KS": "아연·연 등 비철금속 제련 세계 1위 및 2차전지 전구체 소재사",
    "003550.KS": "LG전자·LG화학 등 주력 계열사를 보유한 LG그룹 순수지주사",
    "011200.KS": "글로벌 컨테이너 및 벌크선 해상 운송을 주력으로 하는 국적 선사",
    "018260.KS": "기업용 클라우드·생성형 AI 서비스·글로벌 물류 IT 플랫폼 기업",
    "034020.KS": "대형원전·SMR 주기기와 가스터빈·풍력 발전 설비 제작 선도사",
    "042660.KS": "LNG선·특수선(잠수함·함정) 건조에 강점을 지닌 조선·방산사",
    "009540.KS": "HD현대중공업 등 조선 계열사를 거느린 조선·해양 중간지주사",
    "329180.KS": "선박 건조 및 선박용 대형엔진 글로벌 1위 종합 조선·해양사",
    "012450.KS": "K9 자주포·다연장로켓 및 우주발사체·항공엔진 대표 방산주",
    "267260.KS": "북미 AI 데이터센터·전력망 증설 수혜 초고압 변압기 선도사",
    "010120.KS": "초고압 변압기·배전반 및 자동화 솔루션을 공급하는 전력기기사",
    "402340.KS": "SK하이닉스 최대주주이자 ICT·반도체 포트폴리오 투자 지주사",
    "047050.KS": "글로벌 철강·식량 트레이딩 및 미얀마 가스전·구동모터코아 사업사",
    "000810.KS": "업계 최고 수준의 자본력·수익성을 보유한 국내 1위 손해보험사",
    "024110.KS": "중소기업 대출 특화 및 높은 배당성향을 갖춘 국책 시중은행",
    "138040.KS": "화재·증권 완전자회사 통합 기반 고ROE 주주환원 선도 금융사",
    "259960.KS": "배틀그라운드 글로벌 IP를 보유한 대표 PC·모바일 게임 개발사",
    "352820.KS": "BTS·세븐틴 등 글로벌 멀티레이블 IP를 보유한 K-POP 엔터사",
    "011070.KS": "애플 아이폰 카메라 모듈 및 전장·반도체 기판 주력 부품사",
    "090430.KS": "북미·유럽 등 글로벌 시장 확장을 추진하는 대표 K-뷰티 기업",
    "323410.KS": "카카오 플랫폼 기반의 국내 대표 모바일 전문 인터넷은행",
    "000100.KS": "폐암 신약 '렉라자' 글로벌 상업화 성과를 보유한 전통 제약사",
    # US ETFs
    "SPY": "미국 S&P 500 대형주 지수를 추종하는 대표 패시브 ETF",
    "QQQ": "나스닥 100 기술·성장주 집중 투자 대표 ETF",
    "SMH": "TSMC·엔비디아 등 글로벌 핵심 반도체 기업 집중 ETF",
    "SOXX": "미국 상장 주요 반도체 설계·장비 기업 분산 투자 ETF",
    "XLK": "S&P 500 내 애플·마소·엔비디아 등 IT 섹터 대표 ETF",
    "XLE": "엑슨모빌·셰브론 등 미국 대형 에너지·정유 섹터 ETF",
    "XLF": "JP모건·버크셔 등 미국 대형 은행·금융·보험 섹터 ETF",
    "XLV": "일라이릴리·유나이티드헬스 등 미국 헬스케어 섹터 ETF",
    "XLI": "GE·캐터필러 등 미국 항공방산·전력·산업재 섹터 ETF",
    "XLU": "데이터센터 전력 수요 수혜 미국 전력·유틸리티 섹터 ETF",
    "XLY": "아마존·테슬라 등 미국 경기소비재·리테일 섹터 ETF",
    "XLP": "코스트코·월마트·P&G 등 미국 필수소비재 방어 섹터 ETF",
    "XLB": "린데·프리포트맥모란 등 미국 화학·금속·소재 섹터 ETF",
    "XLRE": "데이터센터 리츠 등 미국 상업용 부동산 리츠 섹터 ETF",
    "GLD": "실물 금 가격을 추종하는 글로벌 대표 금 현물 ETF",
    "SLV": "실물 은 가격을 추종하는 대표 은 현물 ETF",
    "IWM": "미국 중소형주 2,000개(러셀 2000)를 추종하는 대표 ETF",
    "DIA": "미국 다우존스 산업평균 30대 우량주를 추종하는 ETF",
    "VOO": "저보수(0.03%)로 S&P 500 지수를 장기 추종하는 Vanguard ETF",
    "VTI": "미국 대형·중소형 전체 주식시장에 분산 투자하는 ETF",
    "TLT": "만기 20년 이상 미국 장기 국채 가격에 투자하는 채권 ETF",
    "IBIT": "블랙록이 운용하는 미국 대표 비트코인 현물 ETF",
    "XBI": "중소형 혁신 바이오테크 기업 비중이 높은 동일가중 ETF",
    "ITA": "미국 항공우주·방위산업 대표 기업 집중 투자 ETF",
    "URA": "글로벌 원전·우라늄 채굴 및 원자로 관련 기업 테마 ETF",
    "COPX": "AI 전력망·전기차 핵심 원자재인 글로벌 구리 광산주 ETF",
    # US Blue Chips
    "AAPL": "아이폰·맥 생태계와 고마진 서비스 매출을 보유한 빅테크",
    "MSFT": "애저 클라우드·오피스·코파일럿 AI를 이끄는 엔터프라이즈 강자",
    "NVDA": "AI 데이터센터 GPU 및 CUDA 소프트웨어 생태계 독점 선도 기업",
    "AMZN": "글로벌 AWS 클라우드 1위 및 북미 최대 이커머스 플랫폼",
    "GOOGL": "구글 검색·유튜브 광고 및 제미나이 AI·구글클라우드 운영 모회사",
    "META": "페이스북·인스타그램 기반 AI 타겟 광고 및 오픈소스 AI 선도사",
    "AVGO": "빅테크 맞춤형 AI 칩(ASIC)·네트워킹 반도체 및 VMware SW 기업",
    "TSLA": "글로벌 전기차·자율주행 FSD·에너지저장(ESS)·휴머노이드 기업",
    "BRK-B": "워런 버핏의 보험·철도·에너지·우량주 장기 투자 지주회사",
    "LLY": "글로벌 비만·당뇨 치료제(마운자로·젭바운드) 선도 대형 제약사",
    "JPM": "자산·수익성 기준 미국 최대 투자·상업은행 금융 그룹",
    "V": "글로벌 카드 결제 네트워크 수수료 기반 초고마진 핀테크 기업",
    "UNH": "미국 최대 건강보험사 및 Optum 헬스케어 데이터 서비스 기업",
    "XOM": "미국 최대 석유·천연가스 탐사·정제·화학 통합 에너지 기업",
    "MA": "글로벌 전자결제 네트워크 및 크로스보더 결제 인프라 기업",
    "COST": "높은 멤버십 갱신율을 갖춘 글로벌 창고형 회원제 할인점 1위",
    "HD": "미국 최대 주택 개량·건축자재 리테일 체인 기업",
    "PG": "타이드·질레트 등 글로벌 생활필수품 브랜드를 보유한 배당주",
    "NFLX": "전 세계 가입자 1위의 구독형 OTT 스트리밍 및 광고 플랫폼",
    "AMD": "데이터센터 AI 가속기(MI시리즈) 및 서버용 EPYC CPU 설계사",
    "ORCL": "엔터프라이즈 DB 강자이자 AI 데이터센터 OCI 클라우드 급성장주",
    "CRM": "글로벌 1위 클라우드 고객관계관리(CRM) 및 AI 에이전트 SaaS",
    "ADBE": "포토샵·PDF 등 디지털 미디어·마케팅 소프트웨어 글로벌 표준 기업",
    "CSCO": "기업용 네트워크 라우터·스위치 및 사이버보안 인프라 기업",
    "ABBV": "자가면역질환 치료제(스카이리치·린보크) 주력의 대형 바이오파마",
    "MRK": "세계 매출 1위 면역항암제 '키트루다'를 보유한 글로벌 제약사",
    "KO": "전 세계 200여 개국에 음료를 공급하는 대표 배당 필수소비재주",
    "PEP": "음료(펩시)와 스낵(프리토레이)을 동시 보유한 글로벌 소비재 기업",
    "TMO": "제약·바이오 연구 및 진단에 필수적인 생명과학 장비·시약 1위사",
    "LIN": "반도체·화학·수소 공정에 필수적인 세계 최대 산업용 가스 기업",
    "ACN": "글로벌 대기업 대상 IT 컨설팅·클라우드·AI 전환 구축 선도사",
    "MCD": "가맹 로열티·부동산 모델 기반 글로벌 패스트푸드 1위 기업",
    "QCOM": "모바일 AP 스냅드래곤·통신모뎀 및 온디바이스 AI 칩 선도사",
    "TXN": "산업·자동차용 아날로그 및 임베디드 반도체 글로벌 1위 제조사",
    "INTU": "터보택스·퀵북스 등 미국 세무·중소기업 회계 SW 독점 기업",
    "AMAT": "증착·식각 등 전 공정을 아우르는 세계 최대 반도체 제조장비사",
    "MU": "AI 서버용 HBM3E 및 DRAM·NAND를 생산하는 미국 대표 메모리주",
    "LRCX": "HBM·3D NAND 미세공정에 필수적인 반도체 식각(Etch) 장비 강자",
    "PANW": "네트워크·클라우드·AI 보안을 통합 제공하는 글로벌 사이버보안 1위",
    "NOW": "대기업 IT·업무 워크플로우 자동화 및 AI 에이전트 클라우드 플랫폼",
    "GE": "상업용·군용 항공기 제트엔진 제작·정비 분야 글로벌 1위 기업",
    "CAT": "데이터센터·인프라 투자 수혜 글로벌 최대 건설·광산 기계 제조사",
    "GEV": "GE에서 분사한 가스터빈·원전(SMR)·전력망 인프라 글로벌 리더",
    "VRT": "AI 데이터센터용 무정전전원(UPS)·열관리·액체냉각 인프라 1위권",
    "ANET": "하이퍼스케일러 AI 클러스터용 초고속 이더넷 스위치 1위 기업",
    "CIEN": "AI 데이터센터 간 대용량 광전송 네트워크 장비 글로벌 선도사",
    "CLS": "빅테크 하이퍼스케일러용 AI 서버·스위치 위탁설계제조(EMS) 기업",
    "PLTR": "국방·기업용 AI 데이터 분석 및 의사결정(AIP) 플랫폼 선도주",
    "UBER": "글로벌 승차공유·음식배달 플랫폼 및 자율주행 파트너십 생태계",
    "SNOW": "멀티클라우드 기반 기업용 데이터 웨어하우스·AI 데이터 플랫폼",
    # Always-Include US Growth & Tech
    "TSM": "글로벌 파운드리(반도체 위탁생산) 1위 및 AI 칩 제조 핵심 기업",
    "ASML": "초미세 공정에 필수적인 EUV 노광장비를 독점 공급하는 반도체 장비사",
    "ARM": "모바일·AI 데이터센터 CPU 아키텍처 IP 글로벌 표준 설계 기업",
    "MRVL": "데이터센터 맞춤형 AI 가속기(ASIC) 및 고속 광네트워킹 반도체사",
    "ALAB": "AI 서버 PCIe 리타이머·CXL 고속 데이터 연결 칩 선도 기업",
    "CRDO": "하이퍼스케일러 AI 클러스터용 초고속 AEC·광연결 반도체 기업",
    "COHR": "AI 데이터센터용 800G·1.6T 고속 광트랜시버 및 레이저 선도사",
    "LITE": "클라우드·AI 광통신 네트워크용 레이저 칩 및 광모듈 제조 기업",
    "SMCI": "엔비디아 GPU 기반 AI 데이터센터 액체냉각 서버 시스템 제조사",
    "FN": "AI 데이터센터용 초고속 광트랜시버 정밀 위탁생산(EMS) 선도사",
    "MPWR": "AI 서버·전장용 고효율 전력관리반도체(PMIC) 설계 전문 기업",
    "LSCC": "저전력·소형 FPGA 반도체로 서버·엣지 AI 시장을 공략하는 설계사",
    "RMBS": "AI 서버용 DDR5 메모리 인터페이스 칩(RCD) 및 IP 강자",
    "ONTO": "AI·HBM 첨단 패키징 검사·계측 장비를 공급하는 반도체 장비사",
    "TER": "AI 반도체·메모리 자동검사장비(ATE) 및 협동로봇 글로벌 선도사",
    "WDC": "AI 데이터 저장 수요 증가 수혜 기업용 NAND 플래시·HDD 제조사",
    "STX": "클라우드 데이터센터용 고용량 HAMR 하드디스크 드라이브 선도 기업",
    "NET": "글로벌 엣지 네트워크 기반 웹보안·CDN·엣지 AI 추론 플랫폼 기업",
    "CRWD": "AI 기반 클라우드 엔드포인트 사이버보안(Falcon) 글로벌 선도사",
    "DDOG": "클라우드 인프라·AI 워크로드 통합 모니터링 및 관측성(Observability) 1위",
    "ZS": "클라우드 제로트러스트 네트워크 보안 플랫폼 글로벌 선도 기업",
    "MDB": "개발자 중심 문서형 NoSQL 데이터베이스 및 AI 벡터 DB 플랫폼",
    "APP": "AI 광고 매칭 엔진(AXON) 기반 모바일 앱 수익화·애드테크 선도주",
    "SHOP": "글로벌 이커머스 상점 구축·결제·물류 통합 클라우드 SaaS 플랫폼",
    "IOT": "물류·건설 현장 차량 및 설비 데이터를 연결하는 산업용 AI IoT 플랫폼",
    "GTLB": "코드 작성부터 보안·배포까지 통합 관리하는 DevSecOps AI 플랫폼",
    "MNDY": "기업 업무·프로젝트·CRM 워크플로우를 통합하는 클라우드 협업 SaaS",
    "ESTC": "기업 데이터 검색·RAG 기반 생성형 AI 검색 및 보안 분석 플랫폼",
    "CFLT": "아파치 카프카 기반 실시간 엔터프라이즈 데이터 스트리밍 플랫폼",
    "PATH": "기업 반복 업무를 자동화하는 RPA 및 에이전트 AI 워크플로우 기업",
    "SOUN": "자동차·외식·기업용 대화형 음성인식 AI 솔루션을 제공하는 기업",
    "TEM": "임상·유전체 데이터를 AI로 분석해 정밀의료·신약개발을 지원하는 기업",
    "NBIS": "엔비디아 GPU 클러스터 기반 유럽·북미 AI 클라우드 인프라 기업",
    "SMR": "미국 NRC 설계인증을 받은 소형모듈원전(SMR) 기술 선도 기업",
    "OKLO": "데이터센터 전용 차세대 고속원자로(SMR) 전력 공급 개발 기업",
    "VST": "원전·천연가스 발전 자산을 보유한 미국 AI 데이터센터 전력 수혜주",
    "CEG": "미국 최대 원자력 발전사로서 빅테크 장기 전력구매계약(PPA) 수혜주",
    "IONQ": "이온트랩 방식 상용 양자컴퓨터 하드웨어·클라우드 서비스 선도주",
    "RGTI": "초전도 방식 양자 프로세서(QPU) 및 양자 클라우드 시스템을 개발하는 기업",
    "RBLX": "글로벌 유저 창작 게임·가상세계 및 광고 수익화를 확장하는 플랫폼",
    "RDDT": "방대한 커뮤니티 데이터 라이선싱과 광고 성장을 이끄는 소셜 플랫폼",
    "SPOT": "글로벌 음악·팟캐스트 스트리밍 점유율 1위 및 수익성 개선 플랫폼",
    "SE": "동남아·중남미 1위 쇼피(이커머스)·가레나(게임)·핀테크 통합 플랫폼",
    "DUOL": "생성형 AI 기반 외국어 학습 구독 서비스를 운영하는 글로벌 에듀테크 1위",
    "U": "모바일·3D 게임 개발 엔진 및 게임 내 광고 수익화 플랫폼 기업",
    "HOOD": "수수료 무료 주식·옵션·가상자산 거래 및 24시간 거래 리테일 플랫폼",
    "SOFI": "대출·은행·투자·테크 플랫폼을 결합한 미국 대표 디지털 핀테크 은행",
    "AFRM": "아마존·쇼피파이 등과 제휴한 미국 선구매 후결제(BNPL) 핀테크 선도사",
    "COIN": "미국 최대 규제 준수 가상자산 거래소 및 기관 커스터디·스테이블코인 인프라",
    "MSTR": "엔터프라이즈 BI 소프트웨어 및 대규모 비트코인 재무 전략 보유 기업",
    "NU": "브라질·멕시코 1억 명 이상 고객을 확보한 중남미 최대 디지털 은행",
    "TOST": "미국 외식 매장용 POS·주문·결제·인건비 관리 통합 클라우드 SaaS",
    "UPST": "AI 신용평가 모델로 개인·자동차 대출을 중개하는 핀테크 플랫폼",
    "CVNA": "온라인 매입·물류·금융을 수직 계열화한 미국 최대 온라인 중고차 플랫폼",
    "HIMS": "탈모·비만·피부 등 맞춤형 원격 진료 및 정기배송 디지털 헬스케어",
    "DKNG": "미국 온라인 스포츠 베팅·아이게이밍 시장을 선도하는 디지털 엔터주",
    "CAVA": "높은 매장 확장성과 동일매장 매출 성장률을 보이는 지중해식 패스트캐주얼",
    "MELI": "중남미 1위 이커머스 마켓플레이스 및 메르카도파고 핀테크 결제 강자",
    "RKLB": "일렉트론·뉴트론 발사체와 우주선 제작을 수행하는 SpaceX 대항마 기업",
    "ASTS": "일반 스마트폰과 직접 연결되는 저궤도 위성 기지국 통신망 구축 기업",
    "KTOS": "무인 전술 드론·극초음속 시스템·위성 통신을 개발하는 첨단 방산 기업",
    "AVAV": "전술 무인정찰기·스위치블레이드 배회형 정밀타격 드론 글로벌 선도사",
    "SYM": "AI 기반 대형 물류창고 자동화 로봇 시스템을 구축하는 로보틱스 기업",
    # KOSPI Extra Growth
    "042700.KS": "HBM 공정 핵심 TC본더 장비를 글로벌 메모리에 공급하는 반도체 장비주",
    "064350.KS": "K2 전차 수출 호조와 철도차량·방산 성장을 이끄는 방산·모빌리티주",
    "079550.KS": "천궁-II 지대공 유도무기 등 정밀유도무기·방공체계 수출 핵심 방산주",
    "272210.KS": "방산 레이더·전투체계 및 저궤도 위성통신·AESA 레이다 핵심 기업",
    "298040.KS": "북미·유럽 전력망 증설 및 AI 데이터센터 수혜 초고압 변압기 선도사",
    # KOSDAQ Growth
    "196170.KQ": "정맥주사를 피하주사로 전환하는 ALT-B4 플랫폼 글로벌 기술수출 바이오",
    "058470.KQ": "글로벌 반도체·AI 칩 R&D·양산 테스트용 리노핀·소켓 독보적 강자",
    "403870.KQ": "초미세 선단공정 필수 고압 수소 어닐링 반도체 장비를 독점 공급하는 기업",
    "039030.KQ": "HBM·반도체 레이저 어닐링 및 마킹·드릴링 장비를 생산하는 핵심 장비사",
    "357780.KQ": "반도체 식각액·증착용 전구체 및 2차전지 전해액을 생산하는 핵심 소재사",
    "240810.KQ": "삼성·SK하이닉스용 ALD/CVD 증착 장비를 공급하는 대표 반도체 전공정 장비사",
    "095340.KQ": "AI 가속기·서버·모바일 반도체 테스트용 실리콘 러버 소켓 글로벌 선도사",
    "277810.KQ": "삼성전자 자회사로 협동로봇·이족보행 휴머노이드 기술을 보유한 로봇주",
    "141080.KQ": "글로벌 빅파마와 대형 기술이전을 체결한 차세대 ADC 항암 신약 플랫폼 기업",
    "214150.KQ": "슈링크·볼뉴머 등 글로벌 고성장 비침습 미용의료기기 및 소모품 선도사",
    "247540.KQ": "하이니켈 양극재 글로벌 선도 지위를 보유한 에코프로그룹 핵심 소재주",
    "086520.KQ": "양극재·전구체·리튬가공 등 2차전지 밸류체인을 수직 계열화한 지주사",
}


def get_ticker_name(ticker: str) -> str:
    t = str(ticker).strip()
    return NAME_MAP.get(t, NAME_MAP.get(t.replace(".KQ", ".KS"), t))


def get_ticker_sector(ticker: str) -> str:
    t = str(ticker).strip()
    return SECTOR_MAP.get(t, SECTOR_MAP.get(t.replace(".KQ", ".KS"), ""))


def get_ticker_desc(ticker: str) -> str:
    t = str(ticker).strip()
    return DESC_MAP.get(t, DESC_MAP.get(t.replace(".KQ", ".KS"), ""))


TECH_SEMI_TICKERS = {
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "AVGO", "TSLA", "NFLX", "AMD",
    "ORCL", "CRM", "ADBE", "CSCO", "QCOM", "TXN", "INTU", "AMAT", "MU", "LRCX",
    "PANW", "NOW", "ANET", "CIEN", "CLS", "PLTR", "SNOW", "VRT",
    "TSM", "ASML", "ARM", "MRVL", "ALAB", "CRDO", "COHR", "LITE", "SMCI", "FN",
    "MPWR", "LSCC", "RMBS", "ONTO", "TER", "WDC", "STX",
    "NET", "CRWD", "DDOG", "ZS", "MDB", "APP", "SHOP", "IOT", "GTLB", "MNDY",
    "ESTC", "CFLT", "PATH", "SOUN", "TEM", "NBIS", "IONQ", "RGTI",
    "RBLX", "RDDT", "SPOT", "SE", "DUOL", "U", "MELI",
    "RKLB", "ASTS", "SYM",
    "QQQ", "SMH", "SOXX", "XLK",
    "005930.KS", "000660.KS", "035420.KS", "035720.KS", "009150.KS", "018260.KS",
    "402340.KS", "259960.KS", "011070.KS", "042700.KS",
    "058470.KQ", "403870.KQ", "039030.KQ", "357780.KQ", "240810.KQ", "095340.KQ", "277810.KQ",
}

GROWTH_TICKERS = {
    "LLY", "HOOD", "SOFI", "AFRM", "COIN", "MSTR", "NU", "TOST", "UPST", "CVNA",
    "HIMS", "DKNG", "KTOS", "AVAV", "SMR", "OKLO", "VST", "CEG", "GEV", "UBER",
    "XBI", "ITA", "URA", "IBIT",
    "207940.KS", "068270.KS", "373220.KS", "006400.KS", "003670.KS",
    "034020.KS", "042660.KS", "012450.KS", "267260.KS", "010120.KS",
    "064350.KS", "079550.KS", "272210.KS", "298040.KS",
    "196170.KQ", "141080.KQ", "214150.KQ", "247540.KQ", "086520.KQ",
}

_TECH_SEMI_KEYWORDS = (
    "반도체", "AI", "클라우드", "소프트웨어", "SW", "SaaS", "보안", "네트워크",
    "광통신", "광트랜시버", "광패키징", "서버", "빅테크", "IT/", "테크", "검색",
    "소셜", "스트리밍", "게임", "플랫폼", "로보틱스", "로봇", "우주", "양자",
    "데이터", "전자부품", "전기차", "파운드리", "노광", "FPGA", "스토리지",
    "애드테크", "메타버스", "커뮤니티", "CDN", "이커머스SaaS",
    "Information Technology", "Technology", "Semiconductor", "Software", "Interactive",
)

_GROWTH_KEYWORDS = (
    "바이오", "제약", "핀테크", "방산", "전력기기", "전력발전", "원전", "원자력",
    "SMR", "2차전지", "전지소재", "양극재", "가상자산", "결제", "모빌리티",
    "커머스", "미용의료", "원격헬스케어", "드론", "Aerospace", "Defense", "Biotechnology",
)


def classify_sector_group(ticker: str, sector: str = "") -> str:
    """Classify a ticker/sector into TECH_SEMI, GROWTH, or CORE for ranking & cap control."""
    t = str(ticker).strip().upper()
    if t in TECH_SEMI_TICKERS:
        return "TECH_SEMI"
    if t in GROWTH_TICKERS:
        return "GROWTH"
    sec = str(sector or "").strip() or get_ticker_sector(t)
    if sec:
        if any(kw in sec for kw in _TECH_SEMI_KEYWORDS):
            return "TECH_SEMI"
        if any(kw in sec for kw in _GROWTH_KEYWORDS):
            return "GROWTH"
    return "CORE"


def _wiki_tickers(
    url: str,
    col_candidates: List[str],
    name_candidates: Tuple[str, ...] = ("Security", "Company", "Name"),
    sector_candidates: Tuple[str, ...] = ("GICS Sector", "ICB Industry", "Sector", "Industry"),
    sub_candidates: Tuple[str, ...] = ("GICS Sub-Industry", "ICB Subsector", "Sub-Industry", "Subsector"),
) -> List[str]:
    html = requests.get(url, headers=UA, timeout=20).text
    for tbl in pd.read_html(io.StringIO(html)):
        for c in col_candidates:
            if c in tbl.columns:
                ncol = next((nc for nc in name_candidates if nc in tbl.columns), None)
                scol = next((sc for sc in sector_candidates if sc in tbl.columns), None)
                subcol = next((bc for bc in sub_candidates if bc in tbl.columns), None)
                out: List[str] = []
                for _, r in tbl.iterrows():
                    raw_sym = r[c]
                    if pd.isna(raw_sym):
                        continue
                    sym = str(raw_sym).strip().replace(".", "-")
                    out.append(sym)
                    if ncol and pd.notna(r[ncol]) and sym not in NAME_MAP:
                        NAME_MAP[sym] = str(r[ncol]).strip()
                    raw_sec = str(r[scol]).strip() if scol and pd.notna(r[scol]) else ""
                    ko_sec = GICS_KO.get(raw_sec, raw_sec)
                    if ko_sec and sym not in SECTOR_MAP:
                        SECTOR_MAP[sym] = ko_sec
                    raw_sub = str(r[subcol]).strip() if subcol and pd.notna(r[subcol]) else ""
                    if sym not in DESC_MAP and (ko_sec or raw_sub):
                        DESC_MAP[sym] = f"{ko_sec} · {raw_sub}" if (ko_sec and raw_sub) else (ko_sec or raw_sub)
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
    us += ALWAYS_INCLUDE_US
    us += ETF_US
    us = [t for t in dict.fromkeys(us) if not detect_leverage(t)]
    kr_ks = [c + ".KS" for c in dict.fromkeys(KOSPI_LARGE + KOSPI_EXTRA_GROWTH)]
    kr_kq = [c + ".KQ" for c in dict.fromkeys(KOSDAQ_GROWTH)]
    kr = list(dict.fromkeys(kr_ks + kr_kq))
    return us, kr
