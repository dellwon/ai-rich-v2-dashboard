"""CLI entrypoint: run RichSheet v2 multi-market screener and publish to Firestore (or JSON)."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import time
from typing import Any, Dict

from .ai_opinion import generate_ai_opinions
from .config import DEFAULT_CONFIG
from .engine import run_screen, serialize_chart
from .universe import build_universe


def _build_payload(cfg: dict, fetch_news: bool = True) -> tuple[Dict[str, Any], Dict[str, list]]:
    t0 = time.time()
    us_u, kr_u = build_universe()
    print(f"[INFO] Universe: US {len(us_u)} + KR {len(kr_u)} = {len(us_u) + len(kr_u)}")

    screen_df, reg, fx, fx_ok, ohlcv_cache, failed_all = run_screen(us_u, kr_u, cfg)
    sheet_n = int(cfg.get("sheet_top_n", 50))
    top_n = int(cfg.get("top_n", 20))

    top50_df = screen_df.head(sheet_n).copy() if len(screen_df) else screen_df.copy()
    top20_df = screen_df.head(top_n).copy() if len(screen_df) else screen_df.copy()

    top20_ai, ai_source, ai_briefing = generate_ai_opinions(top20_df, reg, cfg, fetch_news=fetch_news)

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
    }

    bars = int(cfg.get("chart_bars", 140))
    charts: Dict[str, list] = {}
    for rec in run_doc["top50"]:
        t = rec["ticker"]
        if t in ohlcv_cache:
            charts[t] = serialize_chart(ohlcv_cache[t], bars=bars)

    print(
        f"[DONE] Scan {scan_date} in {elapsed}s | Passed {len(screen_df)} | "
        f"TOP20={len(run_doc['top20'])} | TOP50={len(run_doc['top50'])} | Charts={len(charts)}"
    )
    return run_doc, charts


def publish_to_firestore(run_doc: Dict[str, Any], charts: Dict[str, list]) -> None:
    import firebase_admin
    from firebase_admin import credentials, firestore

    if not firebase_admin._apps:
        sa_json = os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
        if sa_json:
            cred = credentials.Certificate(json.loads(sa_json))
            firebase_admin.initialize_app(cred)
        else:
            firebase_admin.initialize_app()

    db = firestore.client()
    scan_date = run_doc["scanDate"]
    run_ref = db.collection("screener_runs").document(scan_date)
    run_ref.set(run_doc)

    # Batch-write up to 50 chart documents
    batch = db.batch()
    for ticker, bars in charts.items():
        chart_ref = run_ref.collection("charts").document(ticker)
        batch.set(chart_ref, {"ticker": ticker, "scanDate": scan_date, "bars": bars})
    batch.commit()
    print(f"[FIREBASE] Published screener_runs/{scan_date} (+ {len(charts)} charts) to Firestore.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run RichSheet v2 Screener and publish to Firestore.")
    parser.add_argument("--dry-run", action="store_true", help="Skip Firestore publish")
    parser.add_argument("--output-json", type=str, default="", help="Optional path to write full JSON snapshot")
    parser.add_argument("--no-news", action="store_true", help="Skip Yahoo Finance news lookup")
    args = parser.parse_args()

    run_doc, charts = _build_payload(dict(DEFAULT_CONFIG), fetch_news=not args.no_news)

    if args.output_json:
        out_dir = os.path.dirname(os.path.abspath(args.output_json))
        os.makedirs(out_dir, exist_ok=True)
        with open(args.output_json, "w", encoding="utf-8") as f:
            json.dump({"run": run_doc, "charts": charts}, f, ensure_ascii=False, indent=2)
        print(f"[JSON] Wrote snapshot to {args.output_json}")

    if not args.dry_run:
        publish_to_firestore(run_doc, charts)


if __name__ == "__main__":
    main()
