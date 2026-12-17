"""On-demand & daily-batch deep stock analysis engine using Gemini 4 Hydrogen."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import time
from typing import Any, Dict, List, Optional

import yfinance as yf

from .ai_opinion import QUANT_ENGINE_LABEL, _call_gemini_json, fetch_recent_news_list
from .config import DEFAULT_CONFIG
from .market_data import _extract, add_indicators
from .publish_firestore import _fetch_portfolio_positions, _init_firestore_db

_ALERT_HOLDING_ACTIONS = {"손절주의", "리스크점검", "부분익절"}


def normalize_ticker(raw: str) -> str:
    return str(raw or "").strip().upper().replace("/", "-")


def _safe_num(val: Any, digits: int = 2) -> Optional[float]:
    try:
        num = float(val)
        if math.isnan(num) or math.isinf(num):
            return None
        return round(num, digits)
    except Exception:
        return None


def _extract_next_earnings_date(cal: Any) -> tuple[Optional[str], Optional[int]]:
    """Extract next earnings date (YYYY-MM-DD) and days remaining from yfinance calendar."""
    if cal is None:
        return None, None
    raw_candidates: list[Any] = []
    try:
        if isinstance(cal, dict):
            val = cal.get("Earnings Date")
            if isinstance(val, (list, tuple)):
                raw_candidates.extend(val)
            elif val is not None:
                raw_candidates.append(val)
        elif hasattr(cal, "loc") and "Earnings Date" in getattr(cal, "index", []):
            row = cal.loc["Earnings Date"]
            raw_candidates.extend(list(row.values) if hasattr(row, "values") else [row])
    except Exception:
        return None, None

    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()
    parsed_dates: list[dt.date] = []
    for item in raw_candidates:
        try:
            if hasattr(item, "date"):
                d = item.date()
            else:
                d = dt.date.fromisoformat(str(item)[:10])
            parsed_dates.append(d)
        except Exception:
            continue

    if not parsed_dates:
        return None, None
    future_or_today = [d for d in parsed_dates if d >= today]
    chosen = min(future_or_today) if future_or_today else max(parsed_dates)
    return chosen.isoformat(), (chosen - today).days


def fetch_ticker_fundamentals(ticker: str) -> Dict[str, Any]:
    """Fetch key valuation, growth, and next earnings date safely from yfinance."""
    out: Dict[str, Any] = {
        "sector": None,
        "industry": None,
        "marketCap": None,
        "trailingPE": None,
        "forwardPE": None,
        "priceToBook": None,
        "revenueGrowthPct": None,
        "earningsGrowthPct": None,
        "profitMarginPct": None,
        "fiftyTwoWeekHigh": None,
        "fiftyTwoWeekLow": None,
        "targetMeanPrice": None,
        "recommendationKey": None,
        "nextEarningsDate": None,
        "daysToEarnings": None,
        "shortName": None,
    }
    try:
        tk = yf.Ticker(ticker)
        info = getattr(tk, "info", None) or {}
        if isinstance(info, dict):
            out["sector"] = info.get("sector") or None
            out["industry"] = info.get("industry") or None
            out["marketCap"] = _safe_num(info.get("marketCap"), 0)
            out["trailingPE"] = _safe_num(info.get("trailingPE"), 2)
            out["forwardPE"] = _safe_num(info.get("forwardPE"), 2)
            out["priceToBook"] = _safe_num(info.get("priceToBook"), 2)
            rg = _safe_num(info.get("revenueGrowth"), 4)
            eg = _safe_num(info.get("earningsGrowth"), 4)
            pm = _safe_num(info.get("profitMargins"), 4)
            out["revenueGrowthPct"] = round(rg * 100.0, 1) if rg is not None else None
            out["earningsGrowthPct"] = round(eg * 100.0, 1) if eg is not None else None
            out["profitMarginPct"] = round(pm * 100.0, 1) if pm is not None else None
            out["fiftyTwoWeekHigh"] = _safe_num(info.get("fiftyTwoWeekHigh"), 2)
            out["fiftyTwoWeekLow"] = _safe_num(info.get("fiftyTwoWeekLow"), 2)
            out["targetMeanPrice"] = _safe_num(info.get("targetMeanPrice"), 2)
            rec_key = info.get("recommendationKey")
            out["recommendationKey"] = str(rec_key) if rec_key else None
            out["shortName"] = info.get("shortName") or info.get("longName") or None
        cal = getattr(tk, "calendar", None)
        ed_str, days_left = _extract_next_earnings_date(cal)
        out["nextEarningsDate"] = ed_str
        out["daysToEarnings"] = days_left
    except Exception:
        pass
    return out


def select_deep_analysis_targets(
    run_doc: Dict[str, Any],
    watchlist_items: List[dict],
    max_daily: int = 10,
    top_n: int = 3,
) -> List[Dict[str, Any]]:
    """Select deduplicated deep-analysis targets in priority order:
    1) Alert/target-hit held portfolio positions
    2) User watchlist items
    3) Top N daily screener recommendations
    """
    cap = max(1, int(max_daily))
    top_limit = max(0, int(top_n))

    cand_by_ticker: Dict[str, dict] = {}
    for bucket in ("top20", "top50", "alignedBreakouts", "earlyBreakouts"):
        for c in run_doc.get(bucket, []) or []:
            if isinstance(c, dict) and c.get("ticker"):
                t = normalize_ticker(c["ticker"])
                cand_by_ticker.setdefault(t, c)

    targets: List[Dict[str, Any]] = []
    seen: set[str] = set()

    def _add(raw_ticker: str, source: str, candidate_hint: Optional[dict] = None) -> bool:
        if len(targets) >= cap:
            return False
        t = normalize_ticker(raw_ticker)
        if not t or t in seen:
            return False
        seen.add(t)
        targets.append(
            {
                "ticker": t,
                "triggerSource": source,
                "candidate": candidate_hint or cand_by_ticker.get(t),
            }
        )
        return True

    port_ops = run_doc.get("portfolioOpinions") or {}
    if isinstance(port_ops, dict):
        for ticker_key, op in port_ops.items():
            if isinstance(op, dict) and op.get("action") in _ALERT_HOLDING_ACTIONS:
                _add(ticker_key, "alert_holding")

    for w in watchlist_items or []:
        if isinstance(w, dict) and w.get("ticker"):
            _add(str(w["ticker"]), "watchlist")

    top_added = 0
    for p in run_doc.get("aiTop3") or []:
        if top_added >= top_limit:
            break
        if isinstance(p, dict) and p.get("ticker"):
            if _add(str(p["ticker"]), "top_pick"):
                top_added += 1

    for c in run_doc.get("top20") or []:
        if top_added >= top_limit:
            break
        if isinstance(c, dict) and c.get("ticker"):
            if _add(str(c["ticker"]), "top_pick", candidate_hint=c):
                top_added += 1

    return targets


def build_quant_deep_report(context: Dict[str, Any]) -> Dict[str, Any]:
    """Build deterministic 6-section fallback deep report matching the standard schema."""
    ticker = str(context.get("ticker", ""))
    market = str(context.get("market", "US"))
    cand = context.get("candidate") or {}
    snap = context.get("priceSnap") or {}
    holding = context.get("holding") or {}
    fund = context.get("fundamentals") or {}
    headlines = [str(h) for h in (context.get("headlines") or []) if str(h).strip()]
    regime = str(context.get("usRegime" if market == "US" else "krRegime") or "CAUTION")

    sig = str(cand.get("signal") or holding.get("signal") or "WATCH")
    close = _safe_num(cand.get("close") or snap.get("close") or holding.get("avgPrice") or 0.0) or 0.0
    entry = _safe_num(cand.get("entry") or holding.get("avgPrice") or close) or close
    stop1 = _safe_num(cand.get("stop_1") or holding.get("stop1") or 0.0) or 0.0
    stop2 = _safe_num(cand.get("stop_2") or holding.get("stop2") or 0.0) or 0.0
    target2r = _safe_num(cand.get("target_2r") or holding.get("target2r") or 0.0) or 0.0
    vr = float(cand.get("vol_ratio") or 1.0)
    ret60 = float(cand.get("ret60_pct") or 0.0)
    bx = float(cand.get("box_range_pct") or 0.0)

    ema10 = _safe_num(snap.get("ema10"))
    ema20 = _safe_num(snap.get("ema20"))
    ema50 = _safe_num(snap.get("ema50"))
    aligned = bool(ema10 and ema20 and ema50 and ema10 > ema20 > ema50)

    if regime == "RISK_OFF" or (stop1 > 0 and close > 0 and close <= stop1):
        verdict = "SKIP" if regime == "RISK_OFF" and not holding else "WAIT"
        confidence = 48
    elif sig in ("BREAKOUT", "ALIGNED_10D") and regime == "RISK_ON":
        verdict = "GO"
        confidence = 78
    elif sig in ("EARLY_1W", "EARLY_1M"):
        verdict = "WAIT" if regime != "RISK_ON" else "GO"
        confidence = 65
    else:
        verdict = "WAIT"
        confidence = 62

    fakeout_risk = "HIGH" if sig in ("EARLY_1W", "EARLY_1M") or vr < 1.1 else ("LOW" if aligned and vr >= 1.4 else "MEDIUM")
    days_to_earn = fund.get("daysToEarnings")
    earn_date = fund.get("nextEarningsDate")
    if earn_date and isinstance(days_to_earn, int) and 0 <= days_to_earn <= 7:
        earnings_risk = f"다음 실적 발표일({earn_date}, D-{days_to_earn}) 임박 — 발표 전 갭 변동성 경계 필요."
        earn_status = "WARN"
    elif earn_date:
        earnings_risk = f"다음 실적 발표 예정일: {earn_date} (D-{days_to_earn}). 단기 실적 이벤트 압박은 제한적."
        earn_status = "PASS"
    else:
        earnings_risk = "실적 발표일 미확인 — 진입 전 거래소/공시 캘린더 수동 확인 권장."
        earn_status = "WARN"

    ema20_ext_pct = ((close - ema20) / ema20 * 100.0) if (ema20 and ema20 > 0 and close > 0) else 0.0
    ext_status = "FAIL" if ema20_ext_pct > 12.0 else ("WARN" if ema20_ext_pct > 8.0 else "PASS")

    kst = dt.timezone(dt.timedelta(hours=9))
    now_iso = dt.datetime.now(kst).isoformat()

    return {
        "ticker": ticker,
        "name": str(context.get("name") or cand.get("name") or fund.get("shortName") or ticker),
        "market": market,
        "scanDate": str(context.get("scanDate") or ""),
        "generatedAt": now_iso,
        "triggerSource": str(context.get("triggerSource") or "manual"),
        "aiSource": QUANT_ENGINE_LABEL,
        "fallbackReason": str(context.get("fallbackReason") or ""),
        "verdict": verdict,
        "confidence": confidence,
        "thesis": (
            f"{ticker}({sig})는 현재 시장 국면 {regime}에서 60일 수익률 {ret60:+.1f}%, 거래량비 {vr:.2f}x를 기록 중입니다. "
            f"1차 손절({stop1}) 대비 2R 목표({target2r}) 손익비 기준으로 분할 대응이 유효합니다."
        ),
        "technicalDiagnosis": {
            "trendStructure": (
                f"EMA10({ema10}) > EMA20({ema20}) > EMA50({ema50}) 정배열 {'유지' if aligned else '전환/점검 구간'} "
                f"(EMA20 대비 이격 {ema20_ext_pct:+.1f}%, 박스폭 {bx:.1f}%)."
            ),
            "volumeProfile": f"최근 거래량비 {vr:.2f}x로 돌파/지지 신뢰도 {'양호' if vr >= 1.2 else '보통(추가 유입 확인 필요)'}.",
            "fakeoutRisk": fakeout_risk,
        },
        "fundamentalAndCatalyst": {
            "catalysts": headlines[:3] if headlines else ["최근 기술적 추세 모멘텀 외 특이 뉴스 헤드라인 없음"],
            "earningsRisk": earnings_risk,
            "macroAlignment": f"해당 시장({market}) 국면은 {regime} 상태입니다.",
        },
        "bearCase": [
            f"거래량이 평균 이상으로 유지되지 못할 경우 박스 상단({entry}) 돌파 후 되돌림(Fakeout) 가능성.",
            f"1차 손절선({stop1}) 이탈 시 단기 추세 훼손 및 EMA50 하향 테스트 압력 확대.",
            f"시장 국면({regime}) 악화 시 업종 전반 동반 매물 출회 리스크.",
        ],
        "executionPlan": {
            "entryStrategy": f"진입 기준가 {entry} 부근에서 거래량 동반 확인 후 계획 수량 내 분할 진입"
            + (" (선제돌파 0.5x 리스크 축소 준수)." if sig in ("EARLY_1W", "EARLY_1M") else "."),
            "stopProtocol": f"1차 손절선({stop1}) 종가 이탈 시 50% 비중 축소, 2차 손절선({stop2}) 이탈 시 전량 청산.",
            "trailingPlan": f"2R 목표가({target2r}) 도달 시 30~50% 부분 익절 후 잔여 물량은 EMA20 종가 이탈 기준으로 트레일링.",
        },
        "checklist": [
            {
                "item": "시장 국면 허용도",
                "status": "PASS" if regime == "RISK_ON" else ("WARN" if regime == "CAUTION" else "FAIL"),
                "note": regime,
            },
            {
                "item": "EMA20 대비 단기 과열(<12%)",
                "status": ext_status,
                "note": f"{ema20_ext_pct:+.1f}%",
            },
            {
                "item": "거래량 동반 여부(>=1.2x)",
                "status": "PASS" if vr >= 1.2 else "WARN",
                "note": f"{vr:.2f}x",
            },
            {
                "item": "실적 발표 임박(7일 이내) 점검",
                "status": earn_status,
                "note": earn_date or "미확인",
            },
            {
                "item": "손절선/2R 손익비 설정 완료",
                "status": "PASS" if stop1 > 0 and target2r > entry else "WARN",
                "note": f"S1={stop1} / 2R={target2r}",
            },
        ],
        "fundamentalsSnapshot": fund,
        "newsHeadlines": headlines,
    }


_DEEP_REPORT_SCHEMA: dict = {
    "type": "OBJECT",
    "properties": {
        "verdict": {"type": "STRING"},
        "confidence": {"type": "INTEGER"},
        "thesis": {"type": "STRING"},
        "technicalDiagnosis": {
            "type": "OBJECT",
            "properties": {
                "trendStructure": {"type": "STRING"},
                "volumeProfile": {"type": "STRING"},
                "fakeoutRisk": {"type": "STRING"},
            },
            "required": ["trendStructure", "volumeProfile", "fakeoutRisk"],
        },
        "fundamentalAndCatalyst": {
            "type": "OBJECT",
            "properties": {
                "catalysts": {"type": "ARRAY", "items": {"type": "STRING"}},
                "earningsRisk": {"type": "STRING"},
                "macroAlignment": {"type": "STRING"},
            },
            "required": ["catalysts", "earningsRisk", "macroAlignment"],
        },
        "bearCase": {"type": "ARRAY", "items": {"type": "STRING"}},
        "executionPlan": {
            "type": "OBJECT",
            "properties": {
                "entryStrategy": {"type": "STRING"},
                "stopProtocol": {"type": "STRING"},
                "trailingPlan": {"type": "STRING"},
            },
            "required": ["entryStrategy", "stopProtocol", "trailingPlan"],
        },
        "checklist": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "item": {"type": "STRING"},
                    "status": {"type": "STRING"},
                    "note": {"type": "STRING"},
                },
                "required": ["item", "status", "note"],
            },
        },
    },
    "required": [
        "verdict",
        "confidence",
        "thesis",
        "technicalDiagnosis",
        "fundamentalAndCatalyst",
        "bearCase",
        "executionPlan",
        "checklist",
    ],
}


def generate_deep_report(context: Dict[str, Any], cfg: dict) -> Dict[str, Any]:
    """Generate 6-part deep analysis report via Gemini 4 Hydrogen with Quant fallback."""
    base = build_quant_deep_report(context)

    ticker = base["ticker"]
    market = base["market"]
    cand = context.get("candidate") or {}
    snap = context.get("priceSnap") or {}
    holding = context.get("holding")
    fund = context.get("fundamentals") or {}
    headlines = context.get("headlines") or []

    holding_block = "미보유 (신규 진입 검토)"
    if isinstance(holding, dict) and holding:
        holding_block = (
            f"보유 중 | 평단가={holding.get('avgPrice')} | 수량={holding.get('quantity')} | "
            f"매수일={holding.get('buyDate')} | 메모={holding.get('memo') or '없음'}"
        )

    news_block = "\n".join(f"- {h}" for h in headlines[:5]) if headlines else "- 수집된 최신 뉴스 없음"
    prompt = (
        "당신은 헤지펀드 수석 퀀트·펀더멘털 통합 리서치 애널리스트입니다.\n"
        f"종목 [{market}] {ticker} ({base['name']})에 대한 매수/보유 전 2차 심층 검증 리포트를 작성하세요.\n\n"
        f"[시장 국면] 미국(SPY)={context.get('usRegime', 'CAUTION')}, 한국(KOSPI)={context.get('krRegime', 'CAUTION')}\n"
        f"[기술 지표] 신호={cand.get('signal', 'MANUAL')} | 현재가={cand.get('close', snap.get('close'))} | "
        f"진입가={cand.get('entry', '-')} | 1차손절={cand.get('stop_1', '-')} | 2차손절={cand.get('stop_2', '-')} | "
        f"2R목표={cand.get('target_2r', '-')} | 거래량비={cand.get('vol_ratio', '-')}x | "
        f"60일수익률={cand.get('ret60_pct', '-')}% | 박스폭={cand.get('box_range_pct', '-')}% | "
        f"EMA10={snap.get('ema10')} EMA20={snap.get('ema20')} EMA50={snap.get('ema50')}\n"
        f"[보유 현황] {holding_block}\n"
        f"[펀더멘털 & 실적] {json.dumps(fund, ensure_ascii=False)}\n"
        f"[최신 뉴스]\n{news_block}\n\n"
        "작성 규칙:\n"
        "1) verdict는 반드시 'GO', 'WAIT', 'SKIP' 중 하나를 선택하고 confidence는 1~100 정수로 제시하세요.\n"
        "2) technicalDiagnosis.fakeoutRisk는 'LOW', 'MEDIUM', 'HIGH' 중 하나를 선택하세요.\n"
        "3) bearCase는 확증 편향을 막기 위해 이 트레이드가 실패할 현실적 시나리오 정확히 3가지를 작성하세요.\n"
        "4) checklist는 5개 항목을 작성하며 status는 반드시 'PASS', 'WARN', 'FAIL' 중 하나여야 합니다.\n"
        "5) 모든 서술은 한국어로 구체적이고 실행 가능하게 작성하세요."
    )

    deep_cfg = {
        **cfg,
        "gemini_model": cfg.get("deep_gemini_model", "gemini-4-hydrogen"),
        "gemini_fallback_models": cfg.get(
            "deep_gemini_fallback_models", ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
        ),
        "gemini_timeout_sec": int(cfg.get("deep_timeout_sec", 90)),
        "gemini_max_retries": max(0, int(cfg.get("deep_max_retries", 1))),
    }
    thinking_level = str(cfg.get("deep_thinking_level", "medium"))

    parsed, used_model, err_reason = _call_gemini_json(
        prompt, _DEEP_REPORT_SCHEMA, deep_cfg, thinking_level=thinking_level
    )
    if parsed is None:
        base["fallbackReason"] = err_reason
        return base

    verdict = str(parsed.get("verdict", base["verdict"])).strip().upper()
    if verdict not in {"GO", "WAIT", "SKIP"}:
        verdict = base["verdict"]

    try:
        conf = max(1, min(100, int(parsed.get("confidence", base["confidence"]))))
    except Exception:
        conf = base["confidence"]

    tech = parsed.get("technicalDiagnosis") if isinstance(parsed.get("technicalDiagnosis"), dict) else {}
    fakeout = str(tech.get("fakeoutRisk", base["technicalDiagnosis"]["fakeoutRisk"])).strip().upper()
    if fakeout not in {"LOW", "MEDIUM", "HIGH"}:
        fakeout = base["technicalDiagnosis"]["fakeoutRisk"]

    fund_cat = (
        parsed.get("fundamentalAndCatalyst")
        if isinstance(parsed.get("fundamentalAndCatalyst"), dict)
        else {}
    )
    bear = parsed.get("bearCase") if isinstance(parsed.get("bearCase"), list) else []
    exec_plan = parsed.get("executionPlan") if isinstance(parsed.get("executionPlan"), dict) else {}
    raw_chk = parsed.get("checklist") if isinstance(parsed.get("checklist"), list) else []

    cleaned_chk = []
    for item in raw_chk:
        if not isinstance(item, dict):
            continue
        st = str(item.get("status", "WARN")).strip().upper()
        if st not in {"PASS", "WARN", "FAIL"}:
            st = "WARN"
        cleaned_chk.append(
            {
                "item": str(item.get("item", "")).strip() or "점검 항목",
                "status": st,
                "note": str(item.get("note", "")).strip(),
            }
        )

    return {
        **base,
        "aiSource": f"Gemini API ({used_model})",
        "fallbackReason": "",
        "verdict": verdict,
        "confidence": conf,
        "thesis": str(parsed.get("thesis", "")).strip() or base["thesis"],
        "technicalDiagnosis": {
            "trendStructure": str(tech.get("trendStructure", "")).strip()
            or base["technicalDiagnosis"]["trendStructure"],
            "volumeProfile": str(tech.get("volumeProfile", "")).strip()
            or base["technicalDiagnosis"]["volumeProfile"],
            "fakeoutRisk": fakeout,
        },
        "fundamentalAndCatalyst": {
            "catalysts": [str(c).strip() for c in (fund_cat.get("catalysts") or []) if str(c).strip()]
            or base["fundamentalAndCatalyst"]["catalysts"],
            "earningsRisk": str(fund_cat.get("earningsRisk", "")).strip()
            or base["fundamentalAndCatalyst"]["earningsRisk"],
            "macroAlignment": str(fund_cat.get("macroAlignment", "")).strip()
            or base["fundamentalAndCatalyst"]["macroAlignment"],
        },
        "bearCase": [str(b).strip() for b in bear if str(b).strip()][:3] or base["bearCase"],
        "executionPlan": {
            "entryStrategy": str(exec_plan.get("entryStrategy", "")).strip()
            or base["executionPlan"]["entryStrategy"],
            "stopProtocol": str(exec_plan.get("stopProtocol", "")).strip()
            or base["executionPlan"]["stopProtocol"],
            "trailingPlan": str(exec_plan.get("trailingPlan", "")).strip()
            or base["executionPlan"]["trailingPlan"],
        },
        "checklist": cleaned_chk or base["checklist"],
    }


def _fetch_watchlist_items(db) -> List[dict]:
    items: List[dict] = []
    seen: set[str] = set()
    try:
        for user_doc in db.collection("user_watchlists").list_documents():
            for snap in user_doc.collection("items").stream():
                data = snap.to_dict() or {}
                t = normalize_ticker(data.get("ticker") or snap.id)
                if not t or t in seen:
                    continue
                seen.add(t)
                items.append({"ticker": t, **data})
    except Exception as exc:
        print(f"[WARN] Could not read user_watchlists: {exc}", flush=True)
    return items


def _fetch_adhoc_price_snapshot(ticker: str) -> tuple[dict, dict]:
    """Fetch 1y OHLCV for a ticker not present in run_doc priceMap."""
    market = "KR" if ticker.endswith((".KS", ".KQ")) else "US"
    try:
        raw = yf.download(ticker, period="1y", progress=False, auto_adjust=False)
        df = _extract(raw, ticker, single=True)
        if df is not None and len(df) >= 20:
            d = add_indicators(df)
            last = d.iloc[-1]
            close = float(last["Close"])
            vol_ratio = float(last["Volume"] / last["VolAvg20"]) if last["VolAvg20"] and last["VolAvg20"] > 0 else 1.0
            ret60 = float(close / d["Close"].iloc[-61] - 1) * 100.0 if len(d) > 61 else 0.0
            ema20 = _safe_num(last.get("EMA20"))
            ema50 = _safe_num(last.get("EMA50"))
            stop1 = round(ema20 or close * 0.95, 2)
            stop2 = round(ema50 or close * 0.90, 2)
            risk_ps = max(close * 0.02, close - (stop1 + stop2) / 2.0)
            snap = {
                "close": round(close, 2),
                "ema10": _safe_num(last.get("EMA10")),
                "ema20": ema20,
                "ema50": ema50,
            }
            cand = {
                "ticker": ticker,
                "market": market,
                "signal": "MANUAL",
                "close": round(close, 2),
                "entry": round(close, 2),
                "stop_1": stop1,
                "stop_2": stop2,
                "target_2r": round(close + 2.0 * risk_ps, 2),
                "vol_ratio": round(vol_ratio, 2),
                "ret60_pct": round(ret60, 1),
                "box_range_pct": 0.0,
            }
            return snap, cand
    except Exception as exc:
        print(f"[WARN] Ad-hoc OHLCV fetch failed for {ticker}: {exc}", flush=True)
    return {}, {"ticker": ticker, "market": market, "signal": "MANUAL"}


def _build_context_for_ticker(
    ticker: str,
    trigger_source: str,
    run_doc: Dict[str, Any],
    held_by_ticker: Dict[str, dict],
    cfg: dict,
    candidate_hint: Optional[dict] = None,
    fetch_news: bool = True,
) -> Dict[str, Any]:
    norm_t = normalize_ticker(ticker)
    cand = candidate_hint
    if cand is None:
        for bucket in ("top20", "top50", "alignedBreakouts", "earlyBreakouts"):
            for row in run_doc.get(bucket, []) or []:
                if isinstance(row, dict) and normalize_ticker(row.get("ticker", "")) == norm_t:
                    cand = row
                    break
            if cand is not None:
                break

    price_snap = (run_doc.get("priceMap") or {}).get(norm_t) or {}
    if not cand and not price_snap:
        adhoc_snap, adhoc_cand = _fetch_adhoc_price_snapshot(norm_t)
        price_snap = adhoc_snap
        cand = adhoc_cand

    holding = held_by_ticker.get(norm_t)
    market = str((cand or {}).get("market") or (holding or {}).get("market") or ("KR" if norm_t.endswith((".KS", ".KQ")) else "US"))
    name = str((cand or {}).get("name") or (holding or {}).get("name") or norm_t)
    fundamentals = fetch_ticker_fundamentals(norm_t) if fetch_news else {}
    if fundamentals.get("shortName") and name == norm_t:
        name = str(fundamentals["shortName"])

    news_limit = int(cfg.get("deep_news_limit", 5))
    headlines = fetch_recent_news_list(norm_t, limit=news_limit) if fetch_news else []

    return {
        "ticker": norm_t,
        "name": name,
        "market": market,
        "scanDate": run_doc.get("scanDate", ""),
        "triggerSource": trigger_source,
        "usRegime": run_doc.get("usRegime", "CAUTION"),
        "krRegime": run_doc.get("krRegime", "CAUTION"),
        "candidate": cand or {},
        "priceSnap": price_snap,
        "holding": holding,
        "fundamentals": fundamentals,
        "headlines": headlines,
    }


def _save_deep_report(run_ref, ticker: str, report: dict, saved_ids: set) -> bool:
    """Persist one deep report immediately so a later timeout never discards finished work."""
    try:
        run_ref.collection("deep_reports").document(ticker).set(report)
        run_ref.set({"deepReportTickers": sorted(set(saved_ids) | {ticker})}, merge=True)
        saved_ids.add(ticker)
        print(f"[FIREBASE] Saved deep_reports/{ticker} -> screener_runs/{run_ref.id}", flush=True)
        return True
    except Exception as exc:
        print(f"[WARN] Firestore save failed for {ticker}: {exc}", flush=True)
        return False


def _load_target_run_doc(db, scan_date: str = "") -> Dict[str, Any]:
    if scan_date:
        snap = db.collection("screener_runs").document(scan_date).get()
        if not snap.exists:
            raise RuntimeError(f"screener_runs/{scan_date} not found")
        return snap.to_dict() or {"scanDate": scan_date}

    run_refs = sorted(
        list(db.collection("screener_runs").list_documents()),
        key=lambda r: str(r.id),
        reverse=True,
    )
    if not run_refs:
        raise RuntimeError("No screener_runs documents found in Firestore")
    snap = run_refs[0].get()
    data = snap.to_dict() or {}
    data.setdefault("scanDate", str(run_refs[0].id))
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description="Run RichSheet v2 Deep Stock Analysis.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch", action="store_true", help="Analyze Top 3 + Watchlist + alert holdings")
    group.add_argument("--ticker", type=str, help="Analyze a single ticker on demand")
    parser.add_argument("--scan-date", type=str, default="", help="Target screener_runs date (YYYY-MM-DD)")
    parser.add_argument("--force", action="store_true", help="Overwrite existing deep_reports for the date")
    parser.add_argument("--dry-run", action="store_true", help="Skip Firestore writes")
    parser.add_argument("--no-news", action="store_true", help="Skip yfinance fundamentals/news fetch")
    parser.add_argument("--output-json", type=str, default="", help="Optional JSON output path")
    args = parser.parse_args()

    cfg = dict(DEFAULT_CONFIG)
    db = None if (args.dry_run and args.ticker and not args.scan_date) else _init_firestore_db()

    if db is not None:
        run_doc = _load_target_run_doc(db, args.scan_date.strip())
        held_positions = _fetch_portfolio_positions(enabled=True)
        watchlist_items = _fetch_watchlist_items(db) if args.batch else []
    else:
        kst = dt.timezone(dt.timedelta(hours=9))
        run_doc = {"scanDate": dt.datetime.now(kst).strftime("%Y-%m-%d"), "usRegime": "CAUTION", "krRegime": "CAUTION"}
        held_positions = []
        watchlist_items = []

    scan_date = str(run_doc["scanDate"])
    held_by_ticker = {normalize_ticker(p["ticker"]): p for p in held_positions if p.get("ticker")}

    if args.ticker:
        norm_t = normalize_ticker(args.ticker)
        targets = [{"ticker": norm_t, "triggerSource": "manual", "candidate": None}]
    else:
        targets = select_deep_analysis_targets(
            run_doc,
            watchlist_items,
            max_daily=int(cfg.get("deep_max_daily", 10)),
            top_n=int(cfg.get("deep_top_n", 3)),
        )

    existing_ids: set[str] = set()
    if db is not None:
        existing_ids = {
            str(ref.id)
            for ref in db.collection("screener_runs").document(scan_date).collection("deep_reports").list_documents()
        }

    reports: Dict[str, dict] = {}
    run_ref = db.collection("screener_runs").document(scan_date) if db is not None else None
    saved_ids: set[str] = set(existing_ids)
    deadline_sec = int(cfg.get("deep_deadline_sec", 420))
    started_at = time.monotonic()
    for target in targets:
        t = target["ticker"]
        if not args.force and t in existing_ids:
            print(f"[SKIP] deep_reports/{t} already exists for {scan_date} (use --force to overwrite)", flush=True)
            continue
        elapsed = time.monotonic() - started_at
        if deadline_sec > 0 and elapsed >= deadline_sec:
            print(
                f"[DEADLINE] Batch budget {deadline_sec}s reached after {elapsed:.0f}s — "
                f"stopping with {len(reports)} report(s) saved for screener_runs/{scan_date}.",
                flush=True,
            )
            break
        ctx = _build_context_for_ticker(
            t,
            target["triggerSource"],
            run_doc,
            held_by_ticker,
            cfg,
            candidate_hint=target.get("candidate"),
            fetch_news=not args.no_news,
        )
        rep = generate_deep_report(ctx, cfg)
        reports[t] = rep
        print(
            f"[DEEP] {t} ({target['triggerSource']}) -> verdict={rep['verdict']} "
            f"conf={rep['confidence']} | {rep['aiSource']}",
            flush=True,
        )
        if not args.dry_run and run_ref is not None:
            _save_deep_report(run_ref, t, rep, saved_ids)

    if args.output_json:
        out_dir = os.path.dirname(os.path.abspath(args.output_json))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(args.output_json, "w", encoding="utf-8") as f:
            json.dump(reports, f, ensure_ascii=False, indent=2)
        print(f"[JSON] Wrote {len(reports)} deep reports to {args.output_json}", flush=True)

    if not args.dry_run and run_ref is not None:
        # Safety net: retry anything that failed the immediate per-ticker write.
        pending = {t: rep for t, rep in reports.items() if t not in saved_ids}
        if pending:
            batch = db.batch()
            for t, rep in pending.items():
                batch.set(run_ref.collection("deep_reports").document(t), rep)
            batch.set(run_ref, {"deepReportTickers": sorted(saved_ids | set(pending))}, merge=True)
            batch.commit()
            saved_ids |= set(pending)
        print(
            f"[FIREBASE] {len(saved_ids - existing_ids)} new deep_reports in screener_runs/{scan_date} "
            f"(total {len(saved_ids)}).",
            flush=True,
        )


if __name__ == "__main__":
    main()
