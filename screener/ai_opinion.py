"""AI investment opinion engine: Gemini REST API with 100% deterministic Quant-Rule fallback."""
from __future__ import annotations

import json
import os
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import pandas as pd
import requests
import yfinance as yf

from .universe import get_ticker_desc, get_ticker_sector

QUANT_ENGINE_LABEL = "Quant-Rule Engine (내장 정량 AI)"
_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def quant_baseline_opinion(r: dict, news_headline: str = "") -> Tuple[str, str, int]:
    """Deterministic rule-based AI score, grade, and opinion (guaranteed fallback)."""
    sig = r.get("signal", "WATCH")
    base = {
        "BREAKOUT": 78.0,
        "MOMENTUM_SURGE": 77.0,
        "ALIGNED_10D": 76.0,
        "EARLY_1W": 74.0,
        "WATCH": 68.0,
        "EARLY_1M": 66.0,
        "TREND_PULLBACK": 58.0,
    }.get(sig, 60.0)
    vr = float(r.get("vol_ratio", 1.0))
    bx = float(r.get("box_range_pct", 10.0))
    ret = float(r.get("ret60_pct", 0.0))
    tech_boost = min(3.0, max(0.0, float(r.get("tech_bonus", 0.0)) * 0.25))
    score = min(
        99.0,
        max(
            40.0,
            base
            + min(10.0, max(0.0, (vr - 1.0) * 8.0))
            + min(6.0, max(0.0, (12.0 - bx) * 0.6))
            + min(5.0, max(0.0, ret * 0.12))
            + tech_boost,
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
    elif sig == "MOMENTUM_SURGE":
        msg = (
            f"정배열 상태에서 거래량({vr:.2f}배) 동반 20일 신고가 급등 돌파(60일 {ret:+.1f}%). "
            f"EMA10/20 1차손절({r['stop_1']}) 준수 시 손익비 1:2 목표({r['target_2r']}) 추세 추종 유효."
        )
    elif sig == "WATCH":
        msg = (
            f"EMA50 지지 후 박스 상단({r['entry']}) 돌파 임박(폭 {bx:.1f}%). "
            f"거래량 1.2배 이상 동반 돌파 시 진입 권장."
        )
    elif sig == "ALIGNED_10D":
        ad = int(r.get("aligned_days", 1))
        msg = (
            f"3개월 무정배열 하락 후 최근 {ad}거래일 차 EMA 10>20>50 3중 정배열 신규 전환(거래량 {vr:.2f}배). "
            f"추세 반전 초입 구간으로 EMA20 1차손절({r['stop_1']}) 준수 시 2R 목표({r['target_2r']}) 유효."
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


def fetch_recent_news_list(ticker: str, limit: int = 3) -> List[str]:
    """Fetch up to `limit` unique recent news headlines for a ticker via yfinance."""
    max_items = max(1, int(limit))
    headlines: List[str] = []
    seen: set[str] = set()
    try:
        items = getattr(yf.Ticker(ticker), "news", None) or []
        if isinstance(items, list):
            for item in items:
                if not isinstance(item, dict):
                    continue
                title = ""
                if "title" in item and item["title"]:
                    title = str(item["title"]).strip()
                elif isinstance(item.get("content"), dict) and item["content"].get("title"):
                    title = str(item["content"]["title"]).strip()
                if title and title not in seen:
                    seen.add(title)
                    headlines.append(title)
                    if len(headlines) >= max_items:
                        break
    except Exception:
        pass
    return headlines


def fetch_recent_news(ticker: str) -> str:
    """Return the latest news headline for a ticker (backward-compatible helper)."""
    items = fetch_recent_news_list(ticker, limit=1)
    return items[0] if items else ""


def quant_structured_opinion(r: dict, headlines: Optional[List[str]] = None) -> Dict[str, Any]:
    """Build structured deterministic opinion fields (summary, catalyst, risk) alongside baseline score."""
    clean_headlines = [str(h).strip() for h in (headlines or []) if str(h).strip()]
    first_headline = clean_headlines[0] if clean_headlines else ""
    grade, op, score_int = quant_baseline_opinion(r, first_headline)

    sig = r.get("signal", "WATCH")
    vr = float(r.get("vol_ratio", 1.0))
    bx = float(r.get("box_range_pct", 10.0))
    ret = float(r.get("ret60_pct", 0.0))
    stop1 = r.get("stop_1", "-")
    target2r = r.get("target_2r", "-")

    if sig == "BREAKOUT":
        summary = f"정배열 박스권({bx:.1f}%) 상단 돌파 확정. 1차손절({stop1}) 기준 손익비 1:2 목표({target2r}) 추세 진입 구간."
        risk = f"돌파 직후 단기 되돌림 및 거래량 급감 시 가짜돌파 가능성 유의 (1차손절 {stop1} 이탈 경계)."
    elif sig == "MOMENTUM_SURGE":
        summary = f"정배열 강세 구간에서 거래량({vr:.2f}x)을 동반해 20일 고점을 급등 돌파한 모멘텀 주도주 (목표 {target2r})."
        risk = f"단기 급등 이격 확대에 따른 차익실현 매물 경계 — EMA10/20 1차손절({stop1}) 이탈 시 즉시 축소."
    elif sig == "WATCH":
        summary = f"EMA50 지지 기반 박스 상단({r.get('entry', '-')}) 돌파 임박 구간(박스폭 {bx:.1f}%)."
        risk = "거래량 1.2배 미달 상태에서 선진입 시 박스 상단 저항 재차 하락 위험."
    elif sig == "ALIGNED_10D":
        ad = int(r.get("aligned_days", 1))
        summary = f"3개월 무정배열 하락 후 최근 {ad}거래일 차 EMA 10>20>50 3중 정배열 신규 전환. 추세 반전 모멘텀 형성."
        risk = f"추세 반전 직후 단기 변동성 확대 및 EMA20({stop1}) 지지 훼손 여부 점검 필요."
    elif sig == "EARLY_1W":
        summary = f"최근 1주 내 3대 지지선(EMA 10·20·50) 신규 돌파. 고수익 추세 초입이나 0.5x 축소 비중 권장."
        risk = f"중기 추세(EMA50) 정배열 미완성 구간으로 가짜 반등(Fakeout) 위험 높음 — 0.5x 수량 및 손절({stop1}) 엄수."
    elif sig == "EARLY_1M":
        gap = float(r.get("ema20_50_gap_pct", 0.0))
        summary = f"최근 1개월 내 정배열 전환/수렴 추세(EMA20-50 격차 {gap:+.1f}%). 0.5x 분할 진입 후보."
        risk = f"EMA20-50 골든크로스 완전 안착 전 재차 역배열 회귀 가능성 유의 (손절 {stop1})."
    else:
        summary = f"EMA 10>20>50 정배열 눌림목 지지 구간. EMA20({stop1}) 방어 확인 후 분할 접근 유효."
        risk = f"눌림 지지 실패 및 EMA50 하향 이탈 시 추세 약화 경계."

    if clean_headlines:
        catalyst = f"최신 뉴스 촉매: {' / '.join(h[:60] for h in clean_headlines[:2])} (거래량 {vr:.2f}x, 60일 {ret:+.1f}%)."
    else:
        catalyst = f"최근 거래량 {vr:.2f}배 유입 및 60일 수익률 {ret:+.1f}%의 기술적 모멘텀 유지."

    return {
        "ai_grade": grade,
        "ai_opinion": op,
        "ai_score": score_int,
        "ai_summary": summary,
        "ai_catalyst": catalyst,
        "ai_risk": risk,
        "ai_source": "quant",
        "news_headline": first_headline,
        "news_headlines": clean_headlines,
    }


def annotate_quant_opinions(
    df: pd.DataFrame,
    fetch_news: bool = False,
    news_limit: int = 3,
) -> pd.DataFrame:
    """Attach deterministic Quant-Rule grades and structured opinions to a DataFrame."""
    if df is None or len(df) == 0:
        return df
    out = df.copy().reset_index(drop=True)
    rows: List[Dict[str, Any]] = []
    for _, r in out.iterrows():
        t = str(r["ticker"])
        hl = fetch_recent_news_list(t, limit=news_limit) if fetch_news else []
        rows.append(quant_structured_opinion(r.to_dict(), hl))

    for col in (
        "ai_grade",
        "ai_opinion",
        "ai_score",
        "ai_summary",
        "ai_catalyst",
        "ai_risk",
        "ai_source",
        "news_headline",
        "news_headlines",
    ):
        out[col] = [item[col] for item in rows]

    out["sector"] = [
        str(r.get("sector") or "").strip() or get_ticker_sector(str(r["ticker"]))
        for _, r in out.iterrows()
    ]
    out["company_desc"] = [
        str(r.get("company_desc") or "").strip() or get_ticker_desc(str(r["ticker"]))
        for _, r in out.iterrows()
    ]
    return out


def _extract_gemini_error_message(resp: requests.Response) -> str:
    """Safely extract concise API error details without leaking secrets."""
    try:
        data = resp.json()
        if isinstance(data, dict) and isinstance(data.get("error"), dict):
            msg = str(data["error"].get("message", "")).strip()
            if msg:
                return msg[:140]
    except Exception:
        pass
    text = (getattr(resp, "text", "") or "").strip().replace("\n", " ")
    return text[:140] if text else "Unknown API error"


def _strip_json_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if "```" in cleaned:
        parts = cleaned.split("```")
        if len(parts) >= 2:
            cleaned = parts[1].strip()
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:].strip()
    return cleaned


def _resolve_gemini_models(cfg: dict) -> List[str]:
    """Return ordered, deduplicated Gemini model candidates (env override -> primary -> fallbacks)."""
    raw_candidates: List[str] = []
    env_model = os.environ.get("GEMINI_MODEL", "").strip()
    if env_model:
        raw_candidates.append(env_model)
    primary = str(cfg.get("gemini_model", "gemini-3.5-flash-lite")).strip()
    if primary:
        raw_candidates.append(primary)
    fallbacks = cfg.get("gemini_fallback_models", ["gemini-3.8-flash", "gemini-4-hydrogen"])
    if isinstance(fallbacks, (list, tuple)):
        for m in fallbacks:
            ms = str(m).strip()
            if ms:
                raw_candidates.append(ms)
    if not raw_candidates:
        raw_candidates = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-4-hydrogen"]
    return list(dict.fromkeys(raw_candidates))


def _initial_thinking_config(model: str, thinking_level: Optional[str] = None) -> Optional[dict]:
    """Pick a fast, compatible thinkingConfig for the target Gemini generation."""
    m = model.lower()
    if "2.5" in m:
        return {"thinkingBudget": 0}
    if thinking_level and ("3." in m or "4-" in m):
        return {"thinkingLevel": thinking_level}
    if "flash-lite" in m:
        return {"thinkingLevel": "minimal"}
    if "3." in m or "4-" in m:
        return {"thinkingLevel": "low"}
    return None


def _request_single_model_json(
    model: str,
    prompt: str,
    schema: dict,
    api_key: str,
    timeout_sec: int,
    max_retries: int,
    sleep_fn: Callable[[float], None],
    thinking_level: Optional[str] = None,
) -> Tuple[Optional[dict], str, bool]:
    """Call a single Gemini model. Returns (parsed_dict, error_reason, can_try_fallback)."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    gen_config: Dict[str, Any] = {
        "responseMimeType": "application/json",
        "responseSchema": schema,
        "temperature": 0.3,
    }
    thinking_cfg = _initial_thinking_config(model, thinking_level=thinking_level)
    if thinking_cfg:
        gen_config["thinkingConfig"] = thinking_cfg

    last_reason = "알 수 없는 오류"
    thinking_fallback_used = False

    for attempt in range(max_retries + 1):
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": dict(gen_config),
        }
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout_sec)
        except requests.RequestException as exc:
            last_reason = f"네트워크/타임아웃 오류 ({type(exc).__name__})"
            if attempt < max_retries:
                sleep_fn(1.5 * (attempt + 1))
                continue
            return None, last_reason, True

        if resp.status_code == 200:
            try:
                body = resp.json()
                raw_text = body["candidates"][0]["content"]["parts"][0]["text"]
                parsed = json.loads(_strip_json_fences(raw_text))
                if isinstance(parsed, dict):
                    return parsed, "", False
                last_reason = "JSON 응답이 객체 형식이 아님"
            except Exception as exc:
                last_reason = f"응답 JSON 파싱 실패 ({type(exc).__name__})"
            return None, last_reason, False

        err_msg = _extract_gemini_error_message(resp)
        if (
            resp.status_code == 400
            and not thinking_fallback_used
            and "thinkingConfig" in gen_config
            and ("thinking" in err_msg.lower())
        ):
            thinking_fallback_used = True
            gen_config.pop("thinkingConfig", None)
            continue

        last_reason = f"HTTP {resp.status_code}: {err_msg}"
        if resp.status_code in _RETRYABLE_STATUS_CODES and attempt < max_retries:
            sleep_fn(1.5 * (attempt + 1))
            continue

        if resp.status_code in (401, 403):
            return None, last_reason, False
        can_fallback = resp.status_code == 404 or resp.status_code in _RETRYABLE_STATUS_CODES
        return None, last_reason, can_fallback

    return None, last_reason, True


def _call_gemini_json(
    prompt: str,
    schema: dict,
    cfg: dict,
    sleep_fn: Callable[[float], None] = time.sleep,
    thinking_level: Optional[str] = None,
) -> Tuple[Optional[dict], str, str]:
    """Call Gemini REST generateContent across candidate models with retries and fallback.

    Returns (parsed_json, used_model, error_reason).
    """
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None, "", "GEMINI_API_KEY 미설정 (GitHub Secrets 확인 필요)"

    models = _resolve_gemini_models(cfg)
    timeout_sec = int(cfg.get("gemini_timeout_sec", 60))
    max_retries = max(0, int(cfg.get("gemini_max_retries", 2)))

    last_reason = "알 수 없는 오류"
    for idx, model in enumerate(models):
        parsed, reason, can_fallback = _request_single_model_json(
            model=model,
            prompt=prompt,
            schema=schema,
            api_key=api_key,
            timeout_sec=timeout_sec,
            max_retries=max_retries,
            sleep_fn=sleep_fn,
            thinking_level=thinking_level,
        )
        if parsed is not None:
            return parsed, model, ""
        last_reason = reason
        if can_fallback and idx + 1 < len(models):
            print(f"[WARN] Gemini model '{model}' unavailable ({reason}); trying '{models[idx + 1]}'")
            continue
        print(f"[WARN] Gemini API error ({reason})")
        return None, "", reason

    return None, "", last_reason


def _format_candidate_prompt_lines(df: pd.DataFrame) -> List[str]:
    lines: List[str] = []
    for idx, r in df.iterrows():
        hl_list = r.get("news_headlines") or []
        if not isinstance(hl_list, list):
            hl_list = [str(r.get("news_headline", ""))] if r.get("news_headline") else []
        n_txt = f" | 최신뉴스: {' / '.join(str(h)[:70] for h in hl_list[:3])}" if hl_list else ""
        extra = ""
        if r.get("sector"):
            extra += f" | 섹터={r['sector']}"
        if r.get("sector_group"):
            extra += f" | 섹터군={r['sector_group']}"
        if pd.notna(r.get("rank_score")):
            extra += f" | 선정점수={float(r['rank_score']):.1f}"
        if pd.notna(r.get("ret20_pct")):
            extra += f" | 20일={float(r['ret20_pct']):+.1f}%"
        if pd.notna(r.get("high52w_ratio")):
            extra += f" | 52주대비={float(r['high52w_ratio']) * 100:.0f}%"
        if pd.notna(r.get("aligned_days")):
            extra += f" | 정배열일차={int(r['aligned_days'])}일"
        if pd.notna(r.get("days_above_ema50")):
            extra += f" | EMA50상회={int(r['days_above_ema50'])}일"
        if pd.notna(r.get("ema20_50_gap_pct")):
            extra += f" | EMA20-50격차={float(r['ema20_50_gap_pct']):+.1f}%"
        lines.append(
            f"{idx+1}. [{r['market']}] {r['ticker']} ({r.get('name', '')}) | 신호={r['signal']} | "
            f"현재가={r['close']} | 진입가={r['entry']} | 1차손절={r['stop_1']} | 2차손절={r['stop_2']} | "
            f"2R목표={r['target_2r']} | 거래량비={r['vol_ratio']}x | 60일수익률={r['ret60_pct']}% | "
            f"박스폭={r['box_range_pct']}%{extra}{n_txt}"
        )
    return lines


def _apply_structured_items(df: pd.DataFrame, items: Any) -> int:
    """Merge Gemini structured item fields into df rows. Returns number of matched rows."""
    if not isinstance(items, list):
        return 0
    imap: Dict[str, dict] = {}
    for it in items:
        if isinstance(it, dict):
            key = str(it.get("ticker", "")).strip().upper()
            if key:
                imap[key] = it

    matched = 0
    for i, r in df.iterrows():
        key = str(r["ticker"]).strip().upper()
        it = imap.get(key)
        if not it:
            continue
        summary = str(it.get("ai_summary", "")).strip()
        catalyst = str(it.get("ai_catalyst", "")).strip()
        risk = str(it.get("ai_risk", "")).strip()
        grade = str(it.get("ai_grade", "")).strip()
        if not (summary or catalyst or risk):
            continue

        if grade:
            df.at[i, "ai_grade"] = grade
        if summary:
            df.at[i, "ai_summary"] = summary
        if catalyst:
            df.at[i, "ai_catalyst"] = catalyst
        if risk:
            df.at[i, "ai_risk"] = risk

        combined = summary or str(df.at[i, "ai_summary"])
        if risk:
            combined = f"{combined} (리스크: {risk})"
        df.at[i, "ai_opinion"] = combined
        df.at[i, "ai_source"] = "gemini"
        matched += 1
    return matched


_CANDIDATE_LIST_SCHEMA: dict = {
    "type": "OBJECT",
    "properties": {
        "briefing": {"type": "STRING"},
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "ticker": {"type": "STRING"},
                    "ai_grade": {"type": "STRING"},
                    "ai_summary": {"type": "STRING"},
                    "ai_catalyst": {"type": "STRING"},
                    "ai_risk": {"type": "STRING"},
                },
                "required": ["ticker", "ai_grade", "ai_summary", "ai_catalyst", "ai_risk"],
            },
        },
    },
    "required": ["briefing", "items"],
}

_TOP20_AI_SCHEMA: dict = {
    "type": "OBJECT",
    "properties": {
        "briefing": {"type": "STRING"},
        "top3_picks": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "ticker": {"type": "STRING"},
                    "reason": {"type": "STRING"},
                },
                "required": ["ticker", "reason"],
            },
        },
        "items": _CANDIDATE_LIST_SCHEMA["properties"]["items"],
    },
    "required": ["briefing", "top3_picks", "items"],
}


def select_quant_top3_picks(df: pd.DataFrame, limit: int = 3) -> List[Dict[str, str]]:
    """Deterministically select Top N picks from df by ai_score -> vol_ratio -> ret60_pct."""
    if df is None or len(df) == 0 or limit <= 0:
        return []
    ranked = df.copy()
    for col, default in (("ai_score", 0.0), ("vol_ratio", 0.0), ("ret60_pct", 0.0)):
        if col not in ranked.columns:
            ranked[col] = default
    ranked = ranked.sort_values(
        by=["ai_score", "vol_ratio", "ret60_pct"],
        ascending=[False, False, False],
    )
    picks: List[Dict[str, str]] = []
    seen: set[str] = set()
    for _, r in ranked.iterrows():
        t = str(r.get("ticker", "")).strip()
        key = t.upper()
        if not t or key in seen:
            continue
        seen.add(key)
        reason = str(r.get("ai_summary") or r.get("ai_opinion") or "").strip()
        picks.append({"ticker": t, "reason": reason, "source": "quant"})
        if len(picks) >= limit:
            break
    return picks


def generate_ai_opinions(
    top_df: pd.DataFrame,
    reg: Dict[str, str],
    cfg: dict,
    fetch_news: bool = True,
    use_gemini: bool = True,
) -> Tuple[pd.DataFrame, str, str, str]:
    """Generate AI grades & structured opinions for Top 20 candidates.

    Returns (df, ai_source, briefing, fallback_reason).
    Also stores selected top 3 picks on `df.attrs['ai_top3']`.
    """
    if top_df is None or len(top_df) == 0:
        return top_df, "Quant-Rule Engine", "조건을 통과한 종목이 없습니다.", ""

    news_limit = int(cfg.get("ai_news_limit", 3))
    df = annotate_quant_opinions(top_df, fetch_news=fetch_news, news_limit=news_limit)
    quant_top3 = select_quant_top3_picks(df, limit=3)
    df.attrs["ai_top3"] = quant_top3

    ai_source = QUANT_ENGINE_LABEL
    briefing = (
        f"[{ai_source}] 정배열·눌림목·거래량 돌파 점수 기준으로 추천 {len(df)}종목의 등급과 "
        "진입/손절 코멘트를 산출했습니다."
    )
    if not use_gemini:
        return df, ai_source, briefing, ""

    lines = _format_candidate_prompt_lines(df)
    prompt = (
        "당신은 월스트리트 퀀트 & 추세추종 전문 AI 애널리스트입니다.\n"
        f"현재 시장 국면은 미국(SPY)={reg.get('US', 'CAUTION')}, 한국(KOSPI)={reg.get('KR', 'CAUTION')} 입니다.\n"
        f"아래는 'EMA 10>20>50 정배열 + 변동성 적응형 박스 돌파(BREAKOUT) / 20일 신고가 급등돌파(MOMENTUM_SURGE) / 돌파임박(WATCH) / 눌림지지(TREND_PULLBACK)'와 "
        f"테크·모멘텀 복합 선정점수(rank_score) 기준으로 추출된 추천 {len(df)}종목입니다:\n\n"
        + "\n".join(lines)
        + "\n\n작성 원칙:\n"
        "1) 단순 수치 반복을 피하고, 섹터/성장성·뉴스 촉매·추세 완성도·손절선 대비 리스크-리워드를 해석하세요.\n"
        "2) top3_picks에는 돌파 품질·모멘텀·거래량·섹터 주도력·뉴스 촉매 기준으로 실전 최우선 3종목과 선정 이유(1문장)를 정확히 3개 선별하세요.\n"
        "3) ai_grade는 반드시 '★★★ (최우선)', '★★☆ (관심)', '★☆☆ (눌림대기)' 중 하나를 사용하세요.\n"
        "4) 각 종목의 ai_summary(핵심 전략 1문장), ai_catalyst(뉴스·모멘텀 촉매), ai_risk(추격/이탈 경계점)를 한국어로 간결하게 작성하세요.\n"
        "5) briefing은 현재 미·한 시장 국면과 위 top3_picks 3종목의 핵심 추천 이유를 3~4문장으로 일관되게 요약하세요."
    )

    parsed, used_model, err_reason = _call_gemini_json(prompt, _TOP20_AI_SCHEMA, cfg)
    if parsed is None:
        return df, ai_source, briefing, err_reason

    matched = _apply_structured_items(df, parsed.get("items"))
    gem_briefing = str(parsed.get("briefing", "")).strip()

    valid_by_upper = {str(t).strip().upper(): str(t).strip() for t in df["ticker"]}
    selected_top3: List[Dict[str, str]] = []
    seen_top3: set[str] = set()
    raw_top3 = parsed.get("top3_picks")
    if isinstance(raw_top3, list):
        for item in raw_top3:
            if not isinstance(item, dict):
                continue
            key = str(item.get("ticker", "")).strip().upper()
            if key in valid_by_upper and key not in seen_top3:
                seen_top3.add(key)
                selected_top3.append(
                    {
                        "ticker": valid_by_upper[key],
                        "reason": str(item.get("reason", "")).strip(),
                        "source": "gemini",
                    }
                )
                if len(selected_top3) >= 3:
                    break

    if len(selected_top3) < 3:
        refreshed_quant = select_quant_top3_picks(df, limit=3)
        for q_item in refreshed_quant:
            q_key = q_item["ticker"].upper()
            if q_key not in seen_top3:
                seen_top3.add(q_key)
                selected_top3.append(q_item)
                if len(selected_top3) >= 3:
                    break
    df.attrs["ai_top3"] = selected_top3

    if matched > 0 or gem_briefing:
        ai_source = f"Gemini API ({used_model})"
        if gem_briefing:
            briefing = gem_briefing
        return df, ai_source, briefing, ""

    return df, ai_source, briefing, "Gemini 응답에서 유효한 종목/브리핑을 추출하지 못함"


def generate_breakout_ai_opinions(
    df: pd.DataFrame,
    track_label: str,
    reg: Dict[str, str],
    cfg: dict,
    fetch_news: bool = True,
    use_gemini: bool = True,
) -> Tuple[pd.DataFrame, int, str]:
    """Attach Quant structured opinions to ALIGNED/EARLY track and enrich top N via Gemini.

    Returns (annotated_df, gemini_applied_count, error_reason).
    """
    if df is None or len(df) == 0:
        return df, 0, ""

    news_limit = int(cfg.get("ai_news_limit", 3))
    out = annotate_quant_opinions(df, fetch_news=fetch_news, news_limit=news_limit)
    if not use_gemini:
        return out, 0, ""

    limit_key = "ai_aligned_limit" if track_label.upper() == "ALIGNED" else "ai_early_limit"
    target_limit = max(0, int(cfg.get(limit_key, 15)))
    if target_limit == 0:
        return out, 0, ""

    subset = out.head(target_limit)
    lines = _format_candidate_prompt_lines(subset)
    if track_label.upper() == "ALIGNED":
        focus = (
            "최근 3개월간 정배열 없이 하락 추세를 거친 뒤 최근 10거래일 내 EMA 10>20>50 3중 정배열로 신규 전환된 추세 반전 종목입니다.\n"
            "하락 추세 탈출 신뢰도, 단기 이격 과열 여부, EMA20 손절 기준 진입 전략을 중심으로 분석하세요."
        )
    else:
        focus = (
            "최근 1주/1개월 내 3대 지지선(EMA 10/20/50)을 선제 돌파·전환 중인 고위험·고수익 후보입니다.\n"
            "가짜 반등(Fakeout) 위험 신호와 0.5x 축소 비중 준수 필요성을 반드시 짚어주세요."
        )

    prompt = (
        "당신은 추세추종 전문 퀀트 AI 애널리스트입니다.\n"
        f"시장 국면: 미국(SPY)={reg.get('US', 'CAUTION')}, 한국(KOSPI)={reg.get('KR', 'CAUTION')}\n"
        f"{focus}\n\n"
        + "\n".join(lines)
        + "\n\nai_grade는 '★★★ (최우선)', '★★☆ (관심)', '★☆☆ (눌림대기)' 중 하나를 선택하고, "
        "모든 종목에 대해 한국어로 ai_summary, ai_catalyst, ai_risk를 작성하세요."
    )

    parsed, _used_model, err_reason = _call_gemini_json(prompt, _CANDIDATE_LIST_SCHEMA, cfg)
    if parsed is None:
        return out, 0, err_reason

    matched = _apply_structured_items(out, parsed.get("items"))
    return out, matched, "" if matched > 0 else "Gemini 응답 종목 매칭 0건"


def _evaluate_holding_status(pos: dict, snap: Optional[dict]) -> Tuple[str, float, float]:
    """Compute holding status, live/fallback price, and PnL% matching frontend sizing.ts rules."""
    avg_price = float(pos.get("avgPrice") or 0.0)
    stop1 = float(pos.get("stop1") or 0.0)
    stop2 = float(pos.get("stop2") or 0.0)
    target2r = float(pos.get("target2r") or 0.0)

    has_live = bool(snap and float(snap.get("close") or 0.0) > 0.0)
    close = float(snap["close"]) if has_live else avg_price
    pnl_pct = ((close - avg_price) / avg_price * 100.0) if avg_price > 0 else 0.0

    if not has_live:
        return "PENDING_SYNC", close, pnl_pct
    ema50 = snap.get("ema50") if snap else None
    if stop2 > 0 and close <= stop2:
        return "STOP2_BREACH", close, pnl_pct
    if stop1 > 0 and close <= stop1:
        return "STOP1_BREACH", close, pnl_pct
    if ema50 is not None and close < float(ema50):
        return "EMA50_BREACH", close, pnl_pct
    if target2r > 0 and close >= target2r:
        return "TARGET_HIT", close, pnl_pct
    return "HOLDING", close, pnl_pct


def _quant_portfolio_item(
    pos: dict,
    status: str,
    close: float,
    pnl_pct: float,
    headlines: List[str],
) -> Dict[str, Any]:
    ticker = str(pos["ticker"])
    stop1 = float(pos.get("stop1") or 0.0)
    stop2 = float(pos.get("stop2") or 0.0)
    target2r = float(pos.get("target2r") or 0.0)

    if status == "STOP2_BREACH":
        action = "손절주의"
        grade = "★☆☆ (경계)"
        summary = f"2차 손절선({stop2}) 이하 이탈(수익률 {pnl_pct:+.1f}%). 원칙에 따른 잔여 물량 손절·비중 축소 검토 필요."
        risk = "하락 추세 가속 및 손실 확대 위험이 가장 높은 구간입니다."
    elif status == "STOP1_BREACH":
        action = "손절주의"
        grade = "★☆☆ (경계)"
        summary = f"1차 손절선({stop1}) 하회(수익률 {pnl_pct:+.1f}%). 50% 비중 축소 및 2차 손절({stop2}) 방어 여부 주시."
        risk = "지지선 회복 실패 시 2차 손절선까지 추가 하락 가능성 유의."
    elif status == "EMA50_BREACH":
        action = "리스크점검"
        grade = "★☆☆ (점검)"
        summary = f"중기 추세선 EMA50 하회 중(수익률 {pnl_pct:+.1f}%). 추가매수 보류 및 추세 복귀 확인 필요."
        risk = "추세 이탈 장기화 시 기회비용 및 손절선 터치 위험."
    elif status == "TARGET_HIT":
        action = "부분익절"
        grade = "★★★ (목표달성)"
        summary = f"2R 목표가({target2r}) 도달(수익률 {pnl_pct:+.1f}%). 분할 익절 후 잔량은 EMA20 트레일링 스톱 권장."
        risk = "목표가 도달 이후 단기 차익실현 매물 출회 가능성."
    elif status == "PENDING_SYNC":
        action = "관망"
        grade = "★★☆ (대기)"
        summary = "신규 편입 종목으로 최신 시세·EMA 스캔 반영 대기 중입니다."
        risk = "차기 배치 스캔에서 손절선/EMA50 대비 위치 점검 필요."
    else:
        action = "보유유지"
        grade = "★★★ (양호)" if pnl_pct >= 5.0 else "★★☆ (보유)"
        summary = f"손절선({stop1}) 상회하며 추세 유지 중(수익률 {pnl_pct:+.1f}%). 2R 목표({target2r})까지 추세 보유 유효."
        risk = f"1차 손절({stop1}) 또는 EMA50 이탈 시 즉각 대응 원칙 유지."

    catalyst = (
        f"최신 뉴스: {' / '.join(h[:60] for h in headlines[:2])}"
        if headlines
        else "기술적 추세 및 손익비 기준에 따라 보유 상태를 모니터링 중입니다."
    )

    return {
        "ticker": ticker,
        "action": action,
        "grade": grade,
        "summary": summary,
        "catalyst": catalyst,
        "risk": risk,
        "opinion": f"[{action}] {summary}",
        "news_headlines": headlines,
        "ai_source": "quant",
    }


_PORTFOLIO_SCHEMA: dict = {
    "type": "OBJECT",
    "properties": {
        "portfolio_briefing": {"type": "STRING"},
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "ticker": {"type": "STRING"},
                    "action": {"type": "STRING"},
                    "grade": {"type": "STRING"},
                    "summary": {"type": "STRING"},
                    "catalyst": {"type": "STRING"},
                    "risk": {"type": "STRING"},
                },
                "required": ["ticker", "action", "grade", "summary", "catalyst", "risk"],
            },
        },
    },
    "required": ["portfolio_briefing", "items"],
}


def generate_portfolio_ai_opinions(
    positions: List[dict],
    price_map: Dict[str, dict],
    reg: Dict[str, str],
    cfg: dict,
    fetch_news: bool = True,
    use_gemini: bool = True,
) -> Tuple[Dict[str, dict], str, int, str]:
    """Generate daily AI checkup opinions for held portfolio positions.

    Returns (opinions_by_ticker, portfolio_briefing, gemini_applied_count, error_reason).
    """
    if not positions:
        return {}, "", 0, ""

    news_limit = int(cfg.get("ai_news_limit", 3))
    opinions: Dict[str, dict] = {}
    prompt_lines: List[str] = []

    for idx, pos in enumerate(positions, start=1):
        ticker = str(pos.get("ticker", "")).strip().upper().replace("/", "-")
        if not ticker:
            continue
        snap = price_map.get(ticker)
        status, close, pnl_pct = _evaluate_holding_status(pos, snap)
        headlines = fetch_recent_news_list(ticker, limit=news_limit) if fetch_news else []
        opinions[ticker] = _quant_portfolio_item(pos, status, close, pnl_pct, headlines)

        ema_info = ""
        if snap:
            ema_info = (
                f" | EMA10={snap.get('ema10')} EMA20={snap.get('ema20')} EMA50={snap.get('ema50')}"
            )
        news_info = f" | 뉴스: {' / '.join(h[:65] for h in headlines[:3])}" if headlines else ""
        prompt_lines.append(
            f"{idx}. [{pos.get('market', 'US')}] {ticker} ({pos.get('name', '')}) | "
            f"상태={status} | 평단={pos.get('avgPrice')} | 현재가={close} | 수익률={pnl_pct:+.1f}% | "
            f"1차손절={pos.get('stop1')} | 2차손절={pos.get('stop2')} | 2R목표={pos.get('target2r')}"
            f"{ema_info}{news_info}"
        )

    if not opinions:
        return {}, "", 0, ""

    alert_cnt = sum(
        1 for op in opinions.values() if op["action"] in ("손절주의", "리스크점검")
    )
    target_cnt = sum(1 for op in opinions.values() if op["action"] == "부분익절")
    briefing = (
        f"[{QUANT_ENGINE_LABEL}] 보유 {len(opinions)}종목 일일 점검 완료 — "
        f"손절·추세 경계 {alert_cnt}건, 목표가 도달 {target_cnt}건."
    )
    if not use_gemini:
        return opinions, briefing, 0, ""

    prompt = (
        "당신은 추세추종 포트폴리오 리스크 매니저입니다.\n"
        f"현재 시장 국면: 미국(SPY)={reg.get('US', 'CAUTION')}, 한국(KOSPI)={reg.get('KR', 'CAUTION')}\n"
        f"아래는 현재 실제 보유 중인 {len(prompt_lines)}종목의 손익 및 손절/목표 기준선 현황입니다:\n\n"
        + "\n".join(prompt_lines)
        + "\n\n작성 원칙:\n"
        "1) 각 종목의 action은 반드시 '보유유지', '부분익절', '손절주의', '리스크점검', '관망' 중 하나를 선택하세요.\n"
        "2) summary에는 평단·손절선·목표가 대비 구체적인 대응 전략을 1~2문장으로 작성하세요.\n"
        "3) catalyst에는 최신 뉴스 촉매나 추세 강점을, risk에는 하방 경계 요인을 간결히 작성하세요.\n"
        "4) portfolio_briefing에는 보유 포트폴리오 전체 리스크 관리 요약(2~3문장)을 작성하세요."
    )

    parsed, _used_model, err_reason = _call_gemini_json(prompt, _PORTFOLIO_SCHEMA, cfg)
    if parsed is None:
        return opinions, briefing, 0, err_reason

    gem_briefing = str(parsed.get("portfolio_briefing", "")).strip()
    if gem_briefing:
        briefing = gem_briefing

    applied = 0
    for it in parsed.get("items", []) if isinstance(parsed.get("items"), list) else []:
        if not isinstance(it, dict):
            continue
        key = str(it.get("ticker", "")).strip().upper().replace("/", "-")
        if key not in opinions:
            continue
        action = str(it.get("action", "")).strip() or opinions[key]["action"]
        grade = str(it.get("grade", "")).strip() or opinions[key]["grade"]
        summary = str(it.get("summary", "")).strip() or opinions[key]["summary"]
        catalyst = str(it.get("catalyst", "")).strip() or opinions[key]["catalyst"]
        risk = str(it.get("risk", "")).strip() or opinions[key]["risk"]
        opinions[key] = {
            **opinions[key],
            "action": action,
            "grade": grade,
            "summary": summary,
            "catalyst": catalyst,
            "risk": risk,
            "opinion": f"[{action}] {summary}",
            "ai_source": "gemini",
        }
        applied += 1

    return opinions, briefing, applied, "" if applied > 0 else "Gemini 포트폴리오 응답 매칭 0건"
