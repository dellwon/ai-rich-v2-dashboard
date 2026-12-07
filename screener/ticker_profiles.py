"""Permanent ticker profile cache (sector & one-line Korean description)."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from typing import Any, Dict, List, Tuple

from .ai_opinion import _call_gemini_json
from .config import DEFAULT_CONFIG
from .deep_analysis import _fetch_watchlist_items, _load_target_run_doc, normalize_ticker
from .publish_firestore import _fetch_portfolio_positions, _init_firestore_db
from .universe import DESC_MAP, NAME_MAP, SECTOR_MAP, get_ticker_desc, get_ticker_name, get_ticker_sector

_PROFILE_SCHEMA: dict = {
    "type": "OBJECT",
    "properties": {
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "ticker": {"type": "STRING"},
                    "sector": {"type": "STRING"},
                    "desc": {"type": "STRING"},
                },
                "required": ["ticker", "sector", "desc"],
            },
        }
    },
    "required": ["items"],
}


def seed_static_profiles() -> Dict[str, Dict[str, str]]:
    """Build curated static profiles from universe.py maps (0 AI calls)."""
    profiles: Dict[str, Dict[str, str]] = {}
    for ticker, desc in DESC_MAP.items():
        norm_t = normalize_ticker(ticker)
        profiles[norm_t] = {
            "name": NAME_MAP.get(ticker, get_ticker_name(norm_t)),
            "sector": SECTOR_MAP.get(ticker, get_ticker_sector(norm_t)),
            "desc": desc,
            "source": "static",
        }
    return profiles


def collect_target_tickers(
    run_doc: Dict[str, Any],
    positions: List[dict],
    watchlist: List[dict],
) -> List[Dict[str, str]]:
    """Collect deduplicated tickers + name/market hints from screener run, portfolio, and watchlist."""
    targets: List[Dict[str, str]] = []
    seen: set[str] = set()

    def _add(raw_t: str, name: str = "", market: str = "", sector_hint: str = "") -> None:
        norm_t = normalize_ticker(raw_t)
        if not norm_t or norm_t in seen:
            return
        seen.add(norm_t)
        inferred_mkt = market or ("KR" if norm_t.endswith((".KS", ".KQ")) else "US")
        targets.append(
            {
                "ticker": norm_t,
                "name": name or get_ticker_name(norm_t),
                "market": inferred_mkt,
                "sectorHint": sector_hint or get_ticker_sector(norm_t),
            }
        )

    for bucket in ("top20", "top50", "alignedBreakouts", "earlyBreakouts"):
        for row in run_doc.get(bucket, []) or []:
            if isinstance(row, dict) and row.get("ticker"):
                _add(
                    str(row["ticker"]),
                    name=str(row.get("name") or ""),
                    market=str(row.get("market") or ""),
                    sector_hint=str(row.get("sector") or ""),
                )

    for pos in positions or []:
        if isinstance(pos, dict) and pos.get("ticker"):
            _add(
                str(pos["ticker"]),
                name=str(pos.get("name") or ""),
                market=str(pos.get("market") or ""),
            )

    for w in watchlist or []:
        if isinstance(w, dict) and w.get("ticker"):
            _add(
                str(w["ticker"]),
                name=str(w.get("name") or ""),
                market=str(w.get("market") or ""),
            )

    port_ops = run_doc.get("portfolioOpinions") or {}
    if isinstance(port_ops, dict):
        for tk in port_ops.keys():
            _add(str(tk))

    return targets


def _has_curated_profile(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    return entry.get("source") in {"static", "gemini"} and bool(str(entry.get("desc") or "").strip())


def enrich_missing_profiles(
    existing_profiles: Dict[str, Dict[str, str]],
    target_tickers: List[Dict[str, str]],
    cfg: dict,
    use_gemini: bool = True,
) -> Tuple[Dict[str, Dict[str, str]], int, str]:
    """Fill missing ticker profiles using static map first, then Gemini batch only for unknowns.

    Returns (merged_profiles, newly_gemini_enriched_count, error_reason).
    """
    merged: Dict[str, Dict[str, str]] = {}
    for k, v in (existing_profiles or {}).items():
        if isinstance(v, dict):
            merged[normalize_ticker(k)] = {
                "name": str(v.get("name") or ""),
                "sector": str(v.get("sector") or ""),
                "desc": str(v.get("desc") or ""),
                "source": str(v.get("source") or ""),
            }

    for k, static_entry in seed_static_profiles().items():
        if not _has_curated_profile(merged.get(k)) or merged[k].get("source") == "static":
            merged[k] = static_entry

    need_ai: List[Dict[str, str]] = []
    for item in target_tickers:
        t = normalize_ticker(item["ticker"])
        if _has_curated_profile(merged.get(t)):
            continue
        static_desc = get_ticker_desc(t)
        static_sec = get_ticker_sector(t) or item.get("sectorHint", "")
        if t in DESC_MAP or t.replace(".KQ", ".KS") in DESC_MAP:
            merged[t] = {
                "name": item.get("name") or get_ticker_name(t),
                "sector": static_sec,
                "desc": static_desc,
                "source": "static",
            }
        else:
            need_ai.append({**item, "ticker": t, "sectorHint": static_sec})

    if not need_ai:
        return merged, 0, ""

    if not use_gemini:
        for item in need_ai:
            t = item["ticker"]
            merged[t] = {
                "name": item.get("name") or get_ticker_name(t),
                "sector": item.get("sectorHint") or get_ticker_sector(t),
                "desc": get_ticker_desc(t),
                "source": "wiki",
            }
        return merged, 0, ""

    gemini_count = 0
    last_err = ""
    chunk_size = 40
    for i in range(0, len(need_ai), chunk_size):
        chunk = need_ai[i : i + chunk_size]
        lines = [
            f"{idx+1}. [{c['market']}] {c['ticker']} ({c['name']})"
            + (f" | 섹터힌트={c['sectorHint']}" if c.get("sectorHint") else "")
            for idx, c in enumerate(chunk)
        ]
        prompt = (
            "당신은 글로벌 주식 리서치 어시스턴트입니다.\n"
            "아래 상장 기업/ETF 각각에 대해 한국어 업종명(sector, 4~10자)과 "
            "핵심 사업이 한눈에 파악되는 한국어 한 줄 기업 소개(desc, 20~35자)를 작성하세요.\n\n"
            + "\n".join(lines)
        )
        parsed, _used_model, err = _call_gemini_json(prompt, _PROFILE_SCHEMA, cfg)
        if parsed is None:
            last_err = err
            continue

        by_ticker = {
            normalize_ticker(str(it.get("ticker", ""))): it
            for it in (parsed.get("items") or [])
            if isinstance(it, dict) and it.get("ticker")
        }
        for c in chunk:
            t = c["ticker"]
            it = by_ticker.get(t)
            if it and str(it.get("desc", "")).strip():
                merged[t] = {
                    "name": c.get("name") or get_ticker_name(t),
                    "sector": str(it.get("sector") or c.get("sectorHint") or "").strip(),
                    "desc": str(it.get("desc") or "").strip(),
                    "source": "gemini",
                }
                gemini_count += 1

    # Fallback for any remaining un-enriched tickers so UI always has baseline info
    for item in need_ai:
        t = item["ticker"]
        if not _has_curated_profile(merged.get(t)) and t not in merged:
            merged[t] = {
                "name": item.get("name") or get_ticker_name(t),
                "sector": item.get("sectorHint") or get_ticker_sector(t),
                "desc": get_ticker_desc(t),
                "source": "wiki",
            }

    return merged, gemini_count, last_err


def main() -> None:
    parser = argparse.ArgumentParser(description="Enrich and cache permanent ticker profiles in Firestore.")
    parser.add_argument("--scan-date", type=str, default="", help="Target screener_runs date (YYYY-MM-DD)")
    parser.add_argument("--dry-run", action="store_true", help="Skip Firestore writes")
    parser.add_argument("--output-json", type=str, default="", help="Optional path to write profiles JSON")
    args = parser.parse_args()

    cfg = dict(DEFAULT_CONFIG)
    db = _init_firestore_db()
    run_doc = _load_target_run_doc(db, args.scan_date.strip())
    positions = _fetch_portfolio_positions(enabled=True)
    watchlist = _fetch_watchlist_items(db)

    prof_ref = db.collection("metadata").document("ticker_profiles")
    prof_snap = prof_ref.get()
    existing = (prof_snap.to_dict() or {}).get("profiles", {}) if prof_snap.exists else {}

    targets = collect_target_tickers(run_doc, positions, watchlist)
    merged, gemini_added, err = enrich_missing_profiles(existing, targets, cfg, use_gemini=True)

    kst = dt.timezone(dt.timedelta(hours=9))
    payload = {
        "updatedAt": dt.datetime.now(kst).isoformat(),
        "count": len(merged),
        "profiles": merged,
    }

    if args.output_json:
        out_dir = os.path.dirname(os.path.abspath(args.output_json))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(args.output_json, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

    print(
        f"[PROFILES] Targets={len(targets)} | Total cached={len(merged)} | "
        f"Newly enriched via Gemini={gemini_added}"
        + (f" | Warn={err}" if err else "")
    )
    if not args.dry_run:
        prof_ref.set(payload)
        print("[FIREBASE] Saved metadata/ticker_profiles to Firestore.")


if __name__ == "__main__":
    main()
