"""AI investment opinion engine: Gemini REST API with 100% deterministic Quant-Rule fallback."""
from __future__ import annotations

import json
import os
from typing import Dict, Tuple

import pandas as pd
import requests
import yfinance as yf


def quant_baseline_opinion(r: dict, news_headline: str = "") -> Tuple[str, str, int]:
    """Deterministic rule-based AI score, grade, and opinion (guaranteed fallback)."""
    sig = r.get("signal", "WATCH")
    base = {
        "BREAKOUT": 78.0,
        "ALIGNED_10D": 76.0,
        "EARLY_1W": 74.0,
        "WATCH": 68.0,
        "EARLY_1M": 66.0,
        "TREND_PULLBACK": 58.0,
    }.get(sig, 60.0)
    vr = float(r.get("vol_ratio", 1.0))
    bx = float(r.get("box_range_pct", 10.0))
    ret = float(r.get("ret60_pct", 0.0))
    score = min(
        99.0,
        max(
            40.0,
            base
            + min(10.0, max(0.0, (vr - 1.0) * 8.0))
            + min(6.0, max(0.0, (12.0 - bx) * 0.6))
            + min(5.0, max(0.0, ret * 0.12)),
        ),
    )
    score_int = int(round(score))
    if score >= 80:
        grade = "★★★ (최우선)"
    elif score >= 68:
        grade = "★★☆ (관심)"
    else:
        grade = "★☆☆ (눌림대기)"

    if sig == "BREAKOUT":
        msg = (
            f"정배열+박스권({bx:.1f}%) 상단 거래량({vr:.2f}배) 돌파 확정. "
            f"1차손절({r['stop_1']}) 준수 시 손익비 1:2 목표({r['target_2r']}) 유효."
        )
    elif sig == "WATCH":
        msg = (
            f"EMA50 지지 후 박스 상단({r['entry']}) 돌파 임박(폭 {bx:.1f}%). "
            f"거래량 1.2배 이상 동반 돌파 시 진입 권장."
        )
    elif sig == "ALIGNED_10D":
        ad = int(r.get("aligned_days", 1))
        msg = (
            f"최근 {ad}거래일 차 EMA 10>20>50 3중 정배열 돌파 완성(거래량 {vr:.2f}배). "
            f"정배열 안착 초입 구간으로 EMA20 1차손절({r['stop_1']}) 준수 시 2R 목표({r['target_2r']}) 유효."
        )
    elif sig == "EARLY_1W":
        msg = (
            f"최근 1주 내 3대 지지선(EMA 10·20·50) 신규 상향 돌파(거래량 {vr:.2f}배). "
            f"초입 고수익 기대 구간이나 가짜 반등 유의 — 0.5x 축소 수량 및 1차손절({r['stop_1']}) 엄수."
        )
    elif sig == "EARLY_1M":
        gap = float(r.get("ema20_50_gap_pct", 0.0))
        msg = (
            f"최근 1개월 내 3대선 정배열 전환/수렴 추세(EMA20-50 격차 {gap:+.1f}%). "
            f"추세 전환 초입 구간으로 0.5x 분할 진입 및 EMA20 손절({r['stop_1']}) 관리 권장."
        )
    else:
        msg = (
            f"EMA 10>20>50 정배열 추세 지속(60일 {ret:+.1f}%). "
            f"EMA20({r['stop_1']}) 지지 확인하며 분할 접근 유효."
        )
    if news_headline:
        msg += f" [최신촉매: {news_headline[:45]}]"
    return grade, f"[AI점수 {score_int}점] {msg}", score_int


def annotate_quant_opinions(df: pd.DataFrame, fetch_news: bool = False) -> pd.DataFrame:
    """Attach deterministic Quant-Rule grades/opinions to a DataFrame (e.g., Early Breakout candidates)."""
    if df is None or len(df) == 0:
        return df
    out = df.copy().reset_index(drop=True)
    grades, opinions, scores, headlines = [], [], [], []
    for _, r in out.iterrows():
        t = str(r["ticker"])
        nh = fetch_recent_news(t) if fetch_news else ""
        g, op, sc = quant_baseline_opinion(r.to_dict(), nh)
        grades.append(g)
        opinions.append(op)
        scores.append(sc)
        headlines.append(nh)
    out["ai_grade"] = grades
    out["ai_opinion"] = opinions
    out["ai_score"] = scores
    out["news_headline"] = headlines
    return out


def fetch_recent_news(ticker: str) -> str:
    try:
        items = getattr(yf.Ticker(ticker), "news", None) or []
        if items and isinstance(items, list):
            first = items[0]
            if isinstance(first, dict):
                if "title" in first:
                    return str(first["title"])
                if "content" in first and isinstance(first["content"], dict):
                    return str(first["content"].get("title", ""))
    except Exception:
        pass
    return ""


def generate_ai_opinions(
    top_df: pd.DataFrame,
    reg: Dict[str, str],
    cfg: dict,
    fetch_news: bool = True,
) -> Tuple[pd.DataFrame, str, str]:
    """Generate AI grades & opinions for Top 20 candidates. Returns (df, ai_source, briefing)."""
    if top_df is None or len(top_df) == 0:
        return top_df, "Quant-Rule Engine", "조건을 통과한 종목이 없습니다."

    df = top_df.copy().reset_index(drop=True)
    news_map: Dict[str, str] = {}
    for _, r in df.iterrows():
        t = str(r["ticker"])
        news_map[t] = fetch_recent_news(t) if fetch_news else ""

    grades, opinions, scores, headlines = [], [], [], []
    for _, r in df.iterrows():
        nh = news_map.get(str(r["ticker"]), "")
        g, op, sc = quant_baseline_opinion(r.to_dict(), nh)
        grades.append(g)
        opinions.append(op)
        scores.append(sc)
        headlines.append(nh)
    df["ai_grade"] = grades
    df["ai_opinion"] = opinions
    df["ai_score"] = scores
    df["news_headline"] = headlines

    lines = []
    for idx, r in df.iterrows():
        nh = news_map.get(str(r["ticker"]), "")
        n_txt = f" | 최신뉴스: {nh}" if nh else ""
        lines.append(
            f"{idx+1}. [{r['market']}] {r['ticker']} ({r.get('name', '')}) | 신호={r['signal']} | "
            f"현재가={r['close']} | 진입가={r['entry']} | 1차손절={r['stop_1']} | 2차손절={r['stop_2']} | "
            f"2R목표={r['target_2r']} | 거래량비={r['vol_ratio']}x | 60일수익률={r['ret60_pct']}% | "
            f"박스폭={r['box_range_pct']}%{n_txt}"
        )

    prompt = (
        "당신은 월스트리트 퀀트 & 추세추종 전문 AI 애널리스트입니다.\n"
        f"현재 시장 국면은 미국(SPY)={reg.get('US', 'CAUTION')}, 한국(KOSPI)={reg.get('KR', 'CAUTION')} 입니다.\n"
        f"아래는 'EMA 10>20>50 정배열 + 눌림목 지지 + 박스권 돌파/임박' 알고리즘으로 추출된 추천 {len(df)}종목입니다:\n\n"
        + "\n".join(lines)
        + "\n\n다음 형식의 순수 JSON으로만 응답하세요(마크다운 코드블록 없이 JSON만 출력):\n"
        '{"briefing": "현재 시장 국면과 추천 20종목 중 최우선 TOP 3~5 핵심 추천 이유 종합 요약 (3~4문장)", '
        '"items": [{"ticker": "종목코드", "ai_grade": "★★★ (최우선) 또는 ★★☆ (관심) 또는 ★☆☆ (관망)", '
        '"ai_opinion": "기술적 돌파/눌림 매력도, 모멘텀/뉴스 촉매, 손절선 기준 진입 전략을 포함한 핵심 의견 (50~80자)"}]}'
    )

    ai_source = "Quant-Rule Engine (내장 정량 AI)"
    briefing = (
        f"[{ai_source}] 정배열·눌림목·거래량 돌파 점수 기준으로 추천 {len(df)}종목의 등급과 "
        "진입/손절 코멘트를 산출했습니다."
    )

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if api_key:
        model = cfg.get("gemini_model", "gemini-2.5-flash")
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            resp = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=45)
            if resp.status_code == 200:
                raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                ai_source = f"Gemini API ({model})"
                cleaned = raw_text.strip()
                if "```" in cleaned:
                    cleaned = cleaned.split("```")[1]
                    if cleaned.startswith("json"):
                        cleaned = cleaned[4:]
                parsed = json.loads(cleaned.strip())
                if isinstance(parsed, dict):
                    briefing = str(parsed.get("briefing", briefing))
                    imap = {
                        str(it.get("ticker", "")).strip(): it
                        for it in parsed.get("items", [])
                        if isinstance(it, dict)
                    }
                    for i, r in df.iterrows():
                        it = imap.get(str(r["ticker"]))
                        if it:
                            if it.get("ai_grade"):
                                df.at[i, "ai_grade"] = str(it["ai_grade"])
                            if it.get("ai_opinion"):
                                df.at[i, "ai_opinion"] = str(it["ai_opinion"])
        except Exception as e:
            print(f"[WARN] Gemini API fallback triggered: {e}")

    return df, ai_source, briefing
