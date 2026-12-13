"""A6c.58 — read-only investigation of AIRI's 2026-11-19 missing Yahoo bar.

This creates a local, immutable *diagnostic receipt only* after explicit
network opt-in. It never synthesizes OHLCV, changes the frozen research DB,
silently accepts stock-split events, or enables ranking/production.

External evidence for *investigation*, NOT automatic bar repair:
- 2026-11-19 traded OHLCV reported by independent histories (e.g. FT,
  ChartExchange); historical quotes disagree across split-adjusted sources.
- AIRI issuer 2026-11-19 announcement says its planned Nov 20 one-for-five
  reverse split would not be effected. Independently verify any provider
  corporate-action record before recalculating historical prices.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from typing import Callable

import exchange_calendars as xcals

from src.data.providers.request_pacer import RequestPacer
from src.research.us_full_universe_batches import (
    PROJECT_ROOT,
    _json_file,
    _preflight,
    _workspace_record,
    validate_frozen_plan,
)

AS_OF = date(2026, 12, 11)
GAP_DATE = date(2026, 11, 19)
TICKER = "AIRI"
BATCH_ID = 6
WINDOW_START = date(2026, 11, 16)
WINDOW_END_EXCLUSIVE = date(2026, 11, 25)
FULL_START = date(2025, 1, 1)
FULL_END_EXCLUSIVE = date(2026, 12, 12)

MARKET_EVIDENCE = {
    "independent_history": "https://chartexchange.com/symbol/nyseamerican-airi/historical/",
    "issuer_cancelled_split": (
        "https://www.sec.gov/Archives/edgar/data/1009891/"
        "000121390026122096/ea031282901ex99-1.htm"
    ),
    "issuer_previous_plan": (
        "https://investors.airindustriesgroup.com/"
        "news-releases/news-release-details/"
        "air-industries-group-announces-1-5-reverse-stock-split"
    ),
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _number(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def summarize_frame(frame, *, keepna: bool, scope: str) -> dict:
    """JSON-safe source observation; never fix/replace NaN or missing bars."""
    if frame is None or not hasattr(frame, "iterrows"):
        raise ValueError("Provider returned invalid diagnostic frame")
    columns = (
        "Open", "High", "Low", "Close", "Adj Close", "Volume",
        "Stock Splits", "Dividends",
    )
    values = []
    observed = set()
    for stamp, row in frame.iterrows():
        day = stamp.date()
        if day.isoformat() in observed:
            raise ValueError("Duplicated date returned by provider")
        observed.add(day.isoformat())
        if WINDOW_START <= day < WINDOW_END_EXCLUSIVE:
            values.append({
                "date": day.isoformat(),
                **{name: _number(row[name]) if name in frame.columns else None
                   for name in columns},
            })
    values.sort(key=lambda item: item["date"])
    focused = next(
        (item for item in values if item["date"] == GAP_DATE.isoformat()),
        None,
    )
    return {
        "scope": scope,
        "keepna": keepna,
        "row_count": len(frame),
        "gap_day_present": GAP_DATE.isoformat() in observed,
        "gap_day_valid_ohlcv": (
            focused is not None
            and all(
                focused[column] is not None and focused[column] > 0
                for column in ("Open", "High", "Low", "Close")
            )
            and focused["Volume"] is not None
            and focused["Volume"] >= 0
            and focused["High"] >= max(focused["Open"], focused["Close"])
            and focused["Low"] <= min(focused["Open"], focused["Close"])
            and focused["High"] >= focused["Low"]
        ),
        "first_day": min(observed) if observed else None,
        "last_day": max(observed) if observed else None,
        "columns": list(map(str, frame.columns)),
        "window": values,
    }


def preflight(
    *,
    workspace: Path,
    plan_path: Path,
    review_path: Path,
    expected_plan_sha256: str,
    output_dir: Path,
    config_path: Path = PROJECT_ROOT / "config/us.json",
    operations_path: Path = PROJECT_ROOT / "config/us_daily_operations.json",
) -> dict:
    plan = validate_frozen_plan(
        plan_path=plan_path,
        review_path=review_path,
        expected_plan_sha256=expected_plan_sha256,
    )
    _preflight(
        as_of=AS_OF,
        at=None,
        config_path=config_path,
        operations_path=operations_path,
    )
    if plan.batches[BATCH_ID - 1].count(TICKER) != 1:
        raise ValueError("AIRI is not uniquely present in official Batch 6")
    if any(path.is_symlink() for path in (workspace, *workspace.parents)):
        raise ValueError("Research workspace path includes a symlink")
    if any(path.is_symlink() for path in (output_dir, *output_dir.parents)):
        raise ValueError("Diagnostic output path includes a symlink")
    if output_dir.exists():
        raise FileExistsError(output_dir)
    if output_dir.is_relative_to(workspace):
        raise ValueError("Diagnostic must not be written inside source workspace")
    if any(path.is_relative_to(output_dir) for path in (workspace, plan_path, review_path)):
        raise ValueError("Diagnostic output cannot contain the existing inputs")

    if _json_file(workspace / "workspace.json") != _workspace_record(plan, AS_OF):
        raise ValueError("Frozen research workspace provenance mismatch")
    db_path = workspace / "research_market_data.db"
    if db_path.is_symlink() or not db_path.is_file():
        raise ValueError("Missing/unsafe frozen research database")
    if any(Path(str(db_path) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("SQLite sidecars present; do not audit an active writer")
    attempt = _json_file(
        workspace / "attempts" / "batch_006_attempt_001.json"
    )
    if (
        attempt.get("as_of") != AS_OF.isoformat()
        or attempt.get("batch_id") != BATCH_ID
        or attempt.get("plan_sha256") != plan.plan_sha256
        or attempt.get("production_approved") is not False
        or attempt.get("publication_enabled") is not False
    ):
        raise ValueError("Original Batch 6 attempt is not pinned")
    matching = [
        item for item in attempt.get("results", ())
        if item.get("symbol") == TICKER
    ]
    if (
        len(matching) != 1
        or matching[0].get("status") != "FAILED"
        or matching[0].get("error_category") != "DATA_QUALITY_ERROR"
        or GAP_DATE.isoformat() not in matching[0].get("reason", "")
    ):
        raise ValueError("Expected AIRI 2026-11-19 data-quality gap not found")
    uri = db_path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.execute("PRAGMA query_only=ON")
        if conn.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("Research SQLite failed integrity check")
        status = conn.execute(
            "SELECT status,error_category FROM download_status WHERE symbol=?",
            (TICKER,),
        ).fetchone()
        rows = conn.execute(
            "SELECT COUNT(*) FROM daily_bars WHERE symbol=?",
            (TICKER,),
        ).fetchone()[0]
        if status != ("FAILED", "DATA_QUALITY_ERROR") or rows != 0:
            raise ValueError("AIRI is no longer an unresolved data-quality gap")

    return {
        "mode": "OFFLINE_RESEARCH_DIAGNOSTIC",
        "market": "US",
        "symbol": TICKER,
        "official_batch_id": BATCH_ID,
        "as_of": AS_OF.isoformat(),
        "missing_session": GAP_DATE.isoformat(),
        "plan_sha256": plan.plan_sha256,
        "review_sha256": plan.review_sha256,
        "research_db_sha256": _sha256(db_path),
        "original_error": matching[0]["reason"],
        "source_workspace": str(workspace),
        "source_db": str(db_path),
        "publication_enabled": False,
        "production_approved": False,
        "raw_data_persistence_enabled": False,
        "automatic_bar_repair": False,
    }


def diagnose(
    *,
    workspace: Path,
    plan_path: Path,
    review_path: Path,
    expected_plan_sha256: str,
    output_dir: Path,
    confirm_research_network: bool = False,
    history: Callable[..., object] | None = None,
    pacer: RequestPacer | None = None,
    config_path: Path = PROJECT_ROOT / "config/us.json",
    operations_path: Path = PROJECT_ROOT / "config/us_daily_operations.json",
) -> dict:
    """Read-only preflight by default; 3 bounded history queries if opted in."""
    state = preflight(
        workspace=workspace,
        plan_path=plan_path,
        review_path=review_path,
        expected_plan_sha256=expected_plan_sha256,
        output_dir=output_dir,
        config_path=config_path,
        operations_path=operations_path,
    )
    if not confirm_research_network:
        return {
            **state,
            "result": "PREFLIGHT_ONLY_NO_NETWORK_NO_WRITES",
            "planned_queries": 3,
            "output_dir": str(output_dir),
        }
    if history is None or not callable(history):
        raise ValueError("Explicit diagnostic history provider required")

    if pacer is None:
        pacer = RequestPacer()
    observations = []
    for scope, start, end, keepna in (
        ("FULL_ORIGINAL_SEMANTICS", FULL_START, FULL_END_EXCLUSIVE, False),
        ("FOCUSED_ORIGINAL_SEMANTICS", WINDOW_START, WINDOW_END_EXCLUSIVE, False),
        ("FOCUSED_KEEP_NAN", WINDOW_START, WINDOW_END_EXCLUSIVE, True),
    ):
        pacer.wait_for_slot()
        frame = history(
            TICKER, start=start, end=end, keepna=keepna,
        )
        observations.append(
            summarize_frame(frame, keepna=keepna, scope=scope)
        )

    # A data provider cannot make an already-frozen SQLite DB authoritative.
    current_db_sha = _sha256(workspace / "research_market_data.db")
    if current_db_sha != state["research_db_sha256"]:
        raise ValueError("Research DB changed during read-only diagnostic")
    if _sha256(plan_path) != state["plan_sha256"]:
        raise ValueError("Frozen plan changed during diagnostic")
    if _sha256(review_path) != state["review_sha256"]:
        raise ValueError("Frozen review changed during diagnostic")

    verdict = (
        "YAHOO_GAP_RECOVERED_REQUIRES_INDEPENDENT_ACTION_RECONCILIATION"
        if any(item["gap_day_valid_ohlcv"] for item in observations)
        else "YAHOO_GAP_PERSISTS_OR_UNUSABLE"
    )
    result = {
        **state,
        "result": "DIAGNOSTIC_RECORDED_NO_MARKET_DB_WRITES",
        "observation": verdict,
        "observations": observations,
        "independent_source_leads": MARKET_EVIDENCE,
        "corporate_action_status": "UNVERIFIED_PROVIDER_ADJUSTMENTS",
        "recommendation": (
            "Do NOT insert/fill a gap or rerun Batch 6 as SUCCESS. "
            "Verify issuer split cancellation and compare independent "
            "adjustment factors and OHLCV across 2026-11-19."
        ),
        "source_db_sha256_after": current_db_sha,
    }
    if output_dir.exists() or output_dir.is_symlink():
        raise FileExistsError(output_dir)
    output_dir.mkdir(parents=True, exist_ok=False)
    with (output_dir / "airi_gap_audit.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write("\n")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--review", required=True, type=Path)
    parser.add_argument("--expect-plan-sha256", required=True)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--confirm-research-network", action="store_true")
    args = parser.parse_args()

    ticker = None
    if args.confirm_research_network:
        import yfinance as yf
        ticker = yf.Ticker(TICKER)

    def read_history(symbol: str, *, start: date, end: date, keepna: bool):
        if symbol != TICKER or ticker is None:
            raise ValueError("Unexpected diagnostic ticker")
        return ticker.history(
            start=start.isoformat(),
            end=end.isoformat(),
            interval="1d",
            auto_adjust=False,
            actions=True,
            repair=False,
            keepna=keepna,
            raise_errors=True,
        )

    report = diagnose(
        workspace=args.workspace,
        plan_path=args.plan,
        review_path=args.review,
        expected_plan_sha256=args.expect_plan_sha256,
        output_dir=args.output_dir,
        confirm_research_network=args.confirm_research_network,
        history=read_history if args.confirm_research_network else None,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
