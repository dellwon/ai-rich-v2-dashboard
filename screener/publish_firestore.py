"""CLI entrypoint: run RichSheet v2 multi-market screener and publish to Firestore (or JSON)."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import time
from typing import Any, Dict, List

from .ai_opinion import annotate_quant_opinions, generate_ai_opinions
from .config import DEFAULT_CONFIG
from .engine import run_screen, serialize_chart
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


def _fetch_custom_portfolio_tickers(universe_set: set[str], enabled: bool) -> List[str]:
    """Read custom held tickers from user_portfolios/*/positions/* so daily scans sync their prices & charts."""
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
        custom: List[str] = []
        for user_doc in db.collection("user_portfolios").list_documents():
            for pos_snap in user_doc.collection("positions").stream():
                data = pos_snap.to_dict() or {}
                raw_t = str(data.get("ticker", "")).strip().upper().replace("/", "-")
                if raw_t and raw_t not in universe_set:
                    custom.append(raw_t)
        return list(dict.fromkeys(custom))
    except Exception as exc:
        print(f"[WARN] Could not pre-load custom portfolio tickers from Firestore: {exc}")
        return []


def _build_payload(
    cfg: dict,
    fetch_news: bool = True,
    sync_portfolio: bool = True,
) -> tuple[Dict[str, Any], Dict[str, list]]:
    t0 = time.time()
    us_u, kr_u = build_universe()
    universe_set = set(us_u) | set(kr_u)
    custom_tickers = _fetch_custom_portfolio_tickers(universe_set, enabled=sync_portfolio)
    print(
        f"[INFO] Universe: US {len(us_u)} + KR {len(kr_u)} = {len(us_u) + len(kr_u)}"
        + (f" (+ {len(custom_tickers)} custom portfolio tickers)" if custom_tickers else "")
    )

    screen_df, aligned_df, early_df, price_map, reg, fx, fx_ok, ohlcv_cache, failed_all = run_screen(
        us_u, kr_u, cfg, extra_tickers=custom_tickers
    )
    sheet_n = int(cfg.get("sheet_top_n", 50))
    top_n = int(cfg.get("top_n", 20))
    aligned_n = int(cfg.get("aligned_top_n", 30))
    early_n = int(cfg.get("early_top_n", 25))

    top50_df = screen_df.head(sheet_n).copy() if len(screen_df) else screen_df.copy()
    top20_df = screen_df.head(top_n).copy() if len(screen_df) else screen_df.copy()
    aligned_top_df = aligned_df.head(aligned_n).copy() if len(aligned_df) else aligned_df.copy()
    early_top_df = early_df.head(early_n).copy() if len(early_df) else early_df.copy()

    top20_ai, ai_source, ai_briefing = generate_ai_opinions(top20_df, reg, cfg, fetch_news=fetch_news)
    aligned_ai = annotate_quant_opinions(aligned_top_df, fetch_news=fetch_news)
    early_ai = annotate_quant_opinions(early_top_df, fetch_news=fetch_news)

    if len(top50_df) and len(top20_ai):
        g_map = dict(zip(top20_ai["ticker"], top20_ai["ai_grade"]))
        o_map = dict(zip(top20_ai["ticker"], top20_ai["ai_opinion"]))
        s_map = dict(zip(top20_ai["ticker"], top20_ai["ai_score"]))
        n_map = dict(zip(top20_ai["ticker"], top20_ai["news_headline"]))
        top50_df["ai_grade"] = top50_df["ticker"].map(lambda t: g_map.get(t, "-"))
        top50_df["ai_opinion"] = top50_df["ticker"].map(lambda t: o_map.get(t, "50선 후보 (추세 관찰)"))
        top50_df["ai_score"] = top50_df["ticker"].map(lambda t: int(s_map.get(t, 0)))
        top50_df["news_headline"] = top50_df["ticker"].map(lambda t: n_map.get(t, ""))

    def _to_records(df) -> list[dict]:
        if df is None or len(df) == 0:
            return []
        recs = df.to_dict(orient="records")
        for idx, rec in enumerate(recs, start=1):
            rec["rank"] = idx
        return recs

    kst = dt.timezone(dt.timedelta(hours=9))
    now_kst = dt.datetime.now(kst)
    scan_date = now_kst.strftime("%Y-%m-%d")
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
        "aiSource": ai_source,
        "aiBriefing": ai_briefing,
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
    - Latest `retain_charts` trading runs: keep run doc + all chart subcollection docs.
    - `retain_charts + 1` .. `retain_runs`: keep run doc, delete chart subcollection docs.
    - Older than `retain_runs`: delete both chart subcollection docs and the run doc.
    """
    keep_charts = max(1, int(retain_charts))
    keep_runs = max(keep_charts, int(retain_runs))

    run_refs = sorted(
        list(db.collection("screener_runs").list_documents()),
        key=lambda ref: str(ref.id),
        reverse=True,
    )

    chart_refs_to_delete = []
    run_refs_to_delete = []

    for idx, run_ref in enumerate(run_refs):
        if idx < keep_charts:
            continue
        chart_refs_to_delete.extend(list(run_ref.collection("charts").list_documents()))
        if idx >= keep_runs:
            run_refs_to_delete.append(run_ref)

    deleted_charts = _delete_refs_in_batches(db, chart_refs_to_delete)
    deleted_runs = _delete_refs_in_batches(db, run_refs_to_delete)

    print(
        f"[CLEANUP] Retention: {keep_charts} chart runs / {keep_runs} run docs | "
        f"Total runs={len(run_refs)} | Deleted {deleted_charts} chart docs, {deleted_runs} run docs."
    )
    return {"deleted_charts": deleted_charts, "deleted_runs": deleted_runs}


def publish_to_firestore(
    run_doc: Dict[str, Any],
    charts: Dict[str, list],
    cfg: dict | None = None,
) -> None:
    db = _init_firestore_db()
    scan_date = run_doc["scanDate"]
    run_ref = db.collection("screener_runs").document(scan_date)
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
    args = parser.parse_args()

    cfg = dict(DEFAULT_CONFIG)
    run_doc, charts = _build_payload(
        cfg,
        fetch_news=not args.no_news,
        sync_portfolio=not args.dry_run,
    )

    if args.output_json:
        out_dir = os.path.dirname(os.path.abspath(args.output_json))
        os.makedirs(out_dir, exist_ok=True)
        with open(args.output_json, "w", encoding="utf-8") as f:
            json.dump({"run": run_doc, "charts": charts}, f, ensure_ascii=False, indent=2)
        print(f"[JSON] Wrote snapshot to {args.output_json}")

    if not args.dry_run:
        publish_to_firestore(run_doc, charts, cfg=cfg)


if __name__ == "__main__":
    main()
