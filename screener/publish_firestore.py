"""CLI entrypoint: run RichSheet v2 multi-market screener and publish to Firestore (or JSON)."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import time
from typing import Any, Dict, List

from .ai_opinion import (
    generate_ai_opinions,
    generate_breakout_ai_opinions,
    generate_portfolio_ai_opinions,
    select_quant_top3_picks,
)
from .config import DEFAULT_CONFIG
from .engine import run_screen, select_top_buckets, serialize_chart
from .market_data import resolve_scan_date
from .universe import build_universe


def _init_firestore_db():
    import firebase_admin
    from firebase_admin import credentials, firestore

    if not firebase_admin._apps:
        sa_json = os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
        if sa_json:
            cred = credentials.Certificate(json.loads(sa_json))
            firebase_admin.initialize_app(cred)
        else:
            firebase_admin.initialize_app()
    return firestore.client()


def _fetch_portfolio_positions(enabled: bool) -> List[dict]:
    """Read held positions from user_portfolios/*/positions/* for price/chart sync and AI checkup."""
    if not enabled:
        return []
    has_creds = bool(
        os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
        or os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    )
    if not has_creds:
        return []
    try:
        db = _init_firestore_db()
        positions: List[dict] = []
        seen: set[str] = set()
        for user_doc in db.collection("user_portfolios").list_documents():
            for pos_snap in user_doc.collection("positions").stream():
                data = pos_snap.to_dict() or {}
                raw_t = str(data.get("ticker", "")).strip().upper().replace("/", "-")
                if not raw_t or raw_t in seen:
                    continue
                seen.add(raw_t)
                positions.append(
                    {
                        "ticker": raw_t,
                        "name": str(data.get("name", raw_t)).strip(),
                        "market": str(data.get("market", "US")).strip().upper(),
                        "avgPrice": float(data.get("avgPrice") or 0.0),
                        "quantity": float(data.get("quantity") or 0.0),
                        "buyDate": str(data.get("buyDate", "")).strip(),
                        "signal": str(data.get("signal", "WATCH")).strip(),
                        "stop1": float(data.get("stop1") or 0.0),
                        "stop2": float(data.get("stop2") or 0.0),
                        "target2r": float(data.get("target2r") or 0.0),
                        "memo": str(data.get("memo", "")).strip(),
                    }
                )
        return positions
    except Exception as exc:
        print(f"[WARN] Could not pre-load portfolio positions from Firestore: {exc}")
        return []


def _build_payload(
    cfg: dict,
    fetch_news: bool = True,
    sync_portfolio: bool = True,
    use_gemini: bool = True,
) -> tuple[Dict[str, Any], Dict[str, list]]:
    t0 = time.time()
    us_u, kr_u = build_universe()
    universe_set = set(us_u) | set(kr_u)
    held_positions = _fetch_portfolio_positions(enabled=sync_portfolio)
    custom_tickers = [p["ticker"] for p in held_positions if p["ticker"] not in universe_set]
    print(
        f"[INFO] Universe: US {len(us_u)} + KR {len(kr_u)} = {len(us_u) + len(kr_u)}"
        + (f" (+ {len(custom_tickers)} custom portfolio tickers)" if custom_tickers else "")
    )

    screen_df, aligned_df, early_df, price_map, reg, fx, fx_ok, ohlcv_cache, failed_all = run_screen(
        us_u, kr_u, cfg, extra_tickers=custom_tickers
    )
    aligned_n = int(cfg.get("aligned_top_n", 30))
    early_n = int(cfg.get("early_top_n", 25))

    top20_df, top50_df = select_top_buckets(screen_df, cfg)
    aligned_top_df = aligned_df.head(aligned_n).copy() if len(aligned_df) else aligned_df.copy()
    early_top_df = early_df.head(early_n).copy() if len(early_df) else early_df.copy()

    sg_series = top20_df["sector_group"] if (len(top20_df) and "sector_group" in top20_df.columns) else []
    selection_stats = {
        "top20Tech": int(sum(1 for sg in sg_series if sg == "TECH_SEMI")),
        "top20Growth": int(sum(1 for sg in sg_series if sg == "GROWTH")),
        "top20Core": int(sum(1 for sg in sg_series if sg == "CORE")),
    }

    top20_ai, ai_source, ai_briefing, ai_fallback_reason = generate_ai_opinions(
        top20_df, reg, cfg, fetch_news=fetch_news, use_gemini=use_gemini
    )
    aligned_ai, aligned_ai_cnt, _ = generate_breakout_ai_opinions(
        aligned_top_df, "ALIGNED", reg, cfg, fetch_news=fetch_news, use_gemini=use_gemini
    )
    early_ai, early_ai_cnt, _ = generate_breakout_ai_opinions(
        early_top_df, "EARLY", reg, cfg, fetch_news=fetch_news, use_gemini=use_gemini
    )
    portfolio_opinions, portfolio_briefing, portfolio_ai_cnt, _ = generate_portfolio_ai_opinions(
        held_positions, price_map, reg, cfg, fetch_news=fetch_news, use_gemini=use_gemini
    )

    top20_gemini_cnt = (
        int((top20_ai["ai_source"] == "gemini").sum())
        if len(top20_ai) and "ai_source" in top20_ai.columns
        else 0
    )
    ai_top3 = (
        list(top20_ai.attrs.get("ai_top3") or select_quant_top3_picks(top20_ai, limit=3))
        if len(top20_ai)
        else []
    )

    if len(top50_df) and len(top20_ai):
        ai_rows = top20_ai.set_index("ticker").to_dict(orient="index")
        top50_df["ai_grade"] = top50_df["ticker"].map(lambda t: ai_rows.get(t, {}).get("ai_grade", "-"))
        top50_df["ai_opinion"] = top50_df["ticker"].map(
            lambda t: ai_rows.get(t, {}).get("ai_opinion", "50선 후보 (추세 관찰)")
        )
        top50_df["ai_score"] = top50_df["ticker"].map(lambda t: int(ai_rows.get(t, {}).get("ai_score", 0)))
        top50_df["news_headline"] = top50_df["ticker"].map(
            lambda t: ai_rows.get(t, {}).get("news_headline", "")
        )
        top50_df["ai_summary"] = top50_df["ticker"].map(lambda t: ai_rows.get(t, {}).get("ai_summary", ""))
        top50_df["ai_catalyst"] = top50_df["ticker"].map(lambda t: ai_rows.get(t, {}).get("ai_catalyst", ""))
        top50_df["ai_risk"] = top50_df["ticker"].map(lambda t: ai_rows.get(t, {}).get("ai_risk", ""))
        top50_df["ai_source"] = top50_df["ticker"].map(lambda t: ai_rows.get(t, {}).get("ai_source", "none"))
        top50_df["news_headlines"] = top50_df["ticker"].map(
            lambda t: list(ai_rows.get(t, {}).get("news_headlines", []))
        )
        if "company_desc" in top50_df.columns:
            top50_df["company_desc"] = [
                ai_rows.get(r["ticker"], {}).get("company_desc") or r.get("company_desc", "")
                for _, r in top50_df.iterrows()
            ]

    def _to_records(df) -> list[dict]:
        if df is None or len(df) == 0:
            return []
        recs = df.to_dict(orient="records")
        for idx, rec in enumerate(recs, start=1):
            rec["rank"] = idx
        return recs

    kst = dt.timezone(dt.timedelta(hours=9))
    now_kst = dt.datetime.now(kst)
    # Anchor scanDate to the latest session actually covered by the fetched data, so a
    # delayed cron run cannot push the date forward (see resolve_scan_date).
    scan_date = resolve_scan_date(ohlcv_cache, now_kst)
    elapsed = round(time.time() - t0, 1)

    fac = {m: cfg["regime_factor"][r] for m, r in reg.items()}
    run_doc: Dict[str, Any] = {
        "scanDate": scan_date,
        "generatedAt": now_kst.isoformat(),
        "usRegime": reg["US"],
        "krRegime": reg["KR"],
        "usFactor": fac["US"],
        "krFactor": fac["KR"],
        "usdkrw": round(float(fx), 2),
        "fxOk": bool(fx_ok),
        "universeCount": len(us_u) + len(kr_u),
        "usCount": len(us_u),
        "krCount": len(kr_u),
        "passedCount": int(len(screen_df)),
        "alignedCount": int(len(aligned_df)),
        "earlyCount": int(len(early_df)),
        "failedCount": int(len(failed_all)),
        "elapsedSec": elapsed,
        "algoVersion": "v2.2-tech-momentum",
        "selectionStats": selection_stats,
        "aiSource": ai_source,
        "aiBriefing": ai_briefing,
        "aiTop3": ai_top3,
        "aiFallbackReason": ai_fallback_reason,
        "aiCoverage": {
            "top20": top20_gemini_cnt,
            "aligned": aligned_ai_cnt,
            "early": early_ai_cnt,
            "portfolio": portfolio_ai_cnt,
        },
        "portfolioBriefing": portfolio_briefing,
        "portfolioOpinions": portfolio_opinions,
        "defaults": {
            "totalEquityKrw": cfg["total_equity_krw"],
            "riskPct": cfg["risk_pct"],
            "maxPosPct": cfg["max_pos_pct"],
        },
        "top20": _to_records(top20_ai),
        "top50": _to_records(top50_df),
        "alignedBreakouts": _to_records(aligned_ai),
        "earlyBreakouts": _to_records(early_ai),
        "priceMap": price_map,
    }

    bars = int(cfg.get("chart_bars", 260))
    chart_tickers: List[str] = []
    for rec in run_doc["top50"]:
        chart_tickers.append(rec["ticker"])
    for rec in run_doc["alignedBreakouts"]:
        chart_tickers.append(rec["ticker"])
    for rec in run_doc["earlyBreakouts"]:
        chart_tickers.append(rec["ticker"])
    chart_tickers.extend(custom_tickers)

    charts: Dict[str, list] = {}
    for t in dict.fromkeys(chart_tickers):
        if t in ohlcv_cache:
            charts[t] = serialize_chart(ohlcv_cache[t], bars=bars)

    print(
        f"[AI] Source={ai_source} | Gemini applied: TOP20={top20_gemini_cnt}, "
        f"ALIGNED={aligned_ai_cnt}, EARLY={early_ai_cnt}, PORTFOLIO={portfolio_ai_cnt}"
        + (f" | Fallback={ai_fallback_reason}" if ai_fallback_reason else "")
    )
    print(
        f"[DONE] Scan {scan_date} in {elapsed}s | Passed {len(screen_df)} | Aligned {len(aligned_df)} | Early {len(early_df)} | "
        f"TOP20={len(run_doc['top20'])} | TOP50={len(run_doc['top50'])} | "
        f"ALIGNED={len(run_doc['alignedBreakouts'])} | EARLY={len(run_doc['earlyBreakouts'])} | Charts={len(charts)}"
    )
    return run_doc, charts


def _delete_refs_in_batches(db, doc_refs: list) -> int:
    """Delete Firestore DocumentReferences in chunks under the 500-op batch limit."""
    deleted = 0
    for i in range(0, len(doc_refs), 400):
        chunk = doc_refs[i : i + 400]
        batch = db.batch()
        for ref in chunk:
            batch.delete(ref)
        batch.commit()
        deleted += len(chunk)
    return deleted


def cleanup_old_runs(db, retain_charts: int = 30, retain_runs: int = 180) -> Dict[str, int]:
    """Dual-tier Firestore retention policy:
    - Latest `retain_charts` trading runs: keep run doc + all chart/deep_report subcollection docs.
    - `retain_charts + 1` .. `retain_runs`: keep run doc, delete chart/deep_report subcollection docs.
    - Older than `retain_runs`: delete subcollection docs and the run doc.
    """
    keep_charts = max(1, int(retain_charts))
    keep_runs = max(keep_charts, int(retain_runs))

    run_refs = sorted(
        list(db.collection("screener_runs").list_documents()),
        key=lambda ref: str(ref.id),
        reverse=True,
    )

    chart_refs_to_delete = []
    deep_refs_to_delete = []
    run_refs_to_delete = []

    for idx, run_ref in enumerate(run_refs):
        if idx < keep_charts:
            continue
        chart_refs_to_delete.extend(list(run_ref.collection("charts").list_documents()))
        deep_refs_to_delete.extend(list(run_ref.collection("deep_reports").list_documents()))
        if idx >= keep_runs:
            run_refs_to_delete.append(run_ref)

    deleted_charts = _delete_refs_in_batches(db, chart_refs_to_delete)
    deleted_deep_reports = _delete_refs_in_batches(db, deep_refs_to_delete)
    deleted_runs = _delete_refs_in_batches(db, run_refs_to_delete)

    print(
        f"[CLEANUP] Retention: {keep_charts} chart runs / {keep_runs} run docs | "
        f"Total runs={len(run_refs)} | Deleted {deleted_charts} chart docs, "
        f"{deleted_deep_reports} deep report docs, {deleted_runs} run docs."
    )
    return {
        "deleted_charts": deleted_charts,
        "deleted_deep_reports": deleted_deep_reports,
        "deleted_runs": deleted_runs,
    }


_PRESERVED_AI_KEYS = (
    "ai_grade",
    "ai_opinion",
    "ai_summary",
    "ai_catalyst",
    "ai_risk",
    "ai_source",
    "ai_score",
    "news_headline",
    "news_headlines",
)


def preserve_existing_ai_fields(run_doc: Dict[str, Any], existing_doc: Dict[str, Any]) -> Dict[str, Any]:
    """Preserve prior AI opinions/briefings/top3 when re-running screen-only (--skip-ai)."""
    if not isinstance(existing_doc, dict) or not existing_doc:
        return run_doc

    out = dict(run_doc)
    for key in (
        "aiSource",
        "aiBriefing",
        "aiTop3",
        "aiFallbackReason",
        "aiCoverage",
        "portfolioBriefing",
        "portfolioOpinions",
        "deepReportTickers",
    ):
        if key in existing_doc and existing_doc[key] is not None:
            out[key] = existing_doc[key]

    for bucket in ("top20", "top50", "alignedBreakouts", "earlyBreakouts"):
        prev_rows = existing_doc.get(bucket)
        cur_rows = out.get(bucket)
        if not isinstance(prev_rows, list) or not isinstance(cur_rows, list):
            continue
        prev_map = {
            str(r.get("ticker", "")).strip().upper(): r
            for r in prev_rows
            if isinstance(r, dict) and r.get("ticker")
        }
        merged_rows: list[dict] = []
        for row in cur_rows:
            if not isinstance(row, dict):
                merged_rows.append(row)
                continue
            prev = prev_map.get(str(row.get("ticker", "")).strip().upper())
            if prev and (prev.get("ai_source") == "gemini" or prev.get("ai_summary")):
                updated = dict(row)
                for ak in _PRESERVED_AI_KEYS:
                    if ak in prev and prev[ak] is not None:
                        updated[ak] = prev[ak]
                merged_rows.append(updated)
            else:
                merged_rows.append(row)
        out[bucket] = merged_rows

    return out


def publish_to_firestore(
    run_doc: Dict[str, Any],
    charts: Dict[str, list],
    cfg: dict | None = None,
    preserve_ai: bool = False,
) -> None:
    db = _init_firestore_db()
    scan_date = run_doc["scanDate"]
    run_ref = db.collection("screener_runs").document(scan_date)
    if preserve_ai:
        existing_snap = run_ref.get()
        if existing_snap.exists:
            run_doc = preserve_existing_ai_fields(run_doc, existing_snap.to_dict() or {})
            print(f"[AI] Preserved existing AI opinions on screener_runs/{scan_date} (--skip-ai).")
    run_ref.set(run_doc)

    # Chunked batch-write of chart documents (safe under Firestore 500-op batch limit)
    items = list(charts.items())
    for i in range(0, len(items), 400):
        batch = db.batch()
        for ticker, bars in items[i : i + 400]:
            safe_id = str(ticker).replace("/", "-")
            chart_ref = run_ref.collection("charts").document(safe_id)
            batch.set(chart_ref, {"ticker": ticker, "scanDate": scan_date, "bars": bars})
        batch.commit()
    print(f"[FIREBASE] Published screener_runs/{scan_date} (+ {len(charts)} charts) to Firestore.")

    active_cfg = cfg if cfg is not None else DEFAULT_CONFIG
    cleanup_old_runs(
        db,
        retain_charts=int(active_cfg.get("retain_chart_runs", 30)),
        retain_runs=int(active_cfg.get("retain_run_docs", 180)),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run RichSheet v2 Screener and publish to Firestore.")
    parser.add_argument("--dry-run", action="store_true", help="Skip Firestore publish")
    parser.add_argument("--output-json", type=str, default="", help="Optional path to write full JSON snapshot")
    parser.add_argument("--no-news", action="store_true", help="Skip Yahoo Finance news lookup")
    parser.add_argument(
        "--skip-ai",
        action="store_true",
        help="Skip Gemini API calls and preserve existing AI fields on same-day re-scan",
    )
    args = parser.parse_args()

    cfg = dict(DEFAULT_CONFIG)
    run_doc, charts = _build_payload(
        cfg,
        fetch_news=not args.no_news,
        sync_portfolio=not args.dry_run,
        use_gemini=not args.skip_ai,
    )

    if args.output_json:
        out_dir = os.path.dirname(os.path.abspath(args.output_json))
        os.makedirs(out_dir, exist_ok=True)
        with open(args.output_json, "w", encoding="utf-8") as f:
            json.dump({"run": run_doc, "charts": charts}, f, ensure_ascii=False, indent=2)
        print(f"[JSON] Wrote snapshot to {args.output_json}")

    if not args.dry_run:
        publish_to_firestore(run_doc, charts, cfg=cfg, preserve_ai=args.skip_ai)


if __name__ == "__main__":
    main()
