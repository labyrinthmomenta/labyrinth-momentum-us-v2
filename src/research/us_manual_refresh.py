"""A6c.50: explicit, isolated manual US research backfill.

This is NOT the protected daily runner or an authorization path for
production, scheduling, trusted-head changes, trading signals or publication.
The source snapshot is read-only; refreshed data belongs to a new sandbox DB.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from typing import Callable

from src.calculation.engine import DataQualityError, PriceBar
from src.data.daily_batch_orchestrator import run_daily_batches
from src.data.incremental_history_fetcher import make_incremental_history_fetcher
from src.data.providers.sessions import validate_recent_sessions
from src.data.providers.request_pacer import RequestPacer
from src.data.providers.yahoo_history import fetch_history_bars
from src.data.session_clock import resolve_ingestion_session
from src.data.storage.market_data import load_bars
from src.research.us_daily_ranking import (
    build_research_report,
    export_report,
    load_pinned_sources,
)


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "config/us.json"
DEFAULT_OPERATIONS = ROOT / "config/us_daily_operations.json"
DEFAULT_MANIFEST = ROOT / "config/us_pilot_manifest.json"
DEFAULT_AUDIT = ROOT / "docs/audits/universe-2026-10-14.json"
SHA_PATTERN = re.compile(r"[0-9a-f]{64}")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _safety_preflight(
    *,
    source_db: Path,
    expected_sha256: str,
    run_dir: Path,
    as_of: date,
    at: datetime | None,
    config_path: Path,
    operations_path: Path,
) -> None:
    """Reject unsafe inputs before creating directories or contacting providers."""
    if not isinstance(expected_sha256, str) or not SHA_PATTERN.fullmatch(expected_sha256):
        raise ValueError("Expected a lowercase SHA256 of the frozen source DB")
    for path in (source_db, config_path, operations_path):
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing or symlinked required file: {path}")
    if run_dir.exists() or run_dir.is_symlink():
        raise FileExistsError(f"Research run directory already exists: {run_dir}")
    if any(parent.is_symlink() for parent in run_dir.parents):
        raise ValueError("Symlinked run-directory parent is not allowed")
    if source_db.resolve() == run_dir.resolve():
        raise ValueError("Source database cannot be the output directory")
    if any(
        Path(str(source_db) + suffix).exists()
        for suffix in ("-wal", "-shm", "-journal")
    ):
        raise ValueError("Source SQLite has active sidecar files; freeze it first")
    if _sha256(source_db) != expected_sha256:
        raise ValueError("Source DB SHA256 mismatch")

    config = json.loads(config_path.read_text(encoding="utf-8"))
    operations = json.loads(operations_path.read_text(encoding="utf-8"))
    if (
        config.get("market") != "US"
        or config.get("status") != "BOOTSTRAP_ONLY"
        or config.get("publication_enabled") is not False
        or config.get("vcp_production_enabled") is not False
        or operations.get("market") != "US"
        or operations.get("mode") != "PILOT_ONLY"
        or operations.get("live_provider_enabled") is not False
        or operations.get("scheduled_execution_enabled") is not False
        or operations.get("publication_enabled") is not False
    ):
        raise ValueError("Research-only isolation policy rejected")

    if isinstance(as_of, datetime) or not isinstance(as_of, date):
        raise ValueError("as_of must be a completed session date")
    if at is not None and (at.tzinfo is None or at.utcoffset() is None):
        raise ValueError("at must be timezone aware")
    latest_eligible = resolve_ingestion_session(
        at=at, settlement_delay_minutes=120,
    )
    if as_of != latest_eligible:
        raise ValueError(
            f"Requested {as_of} is not the latest eligible session "
            f"{latest_eligible}; no stale or future research refresh"
        )


def _create_isolated_copy(source: Path, target: Path) -> None:
    """Use SQLite backup API to create a separate, writable research database."""
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    uri = source.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as original:
        original.execute("PRAGMA query_only=ON")
        if original.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise DataQualityError("Source SQLite integrity check failed")
        with closing(sqlite3.connect(target)) as copy:
            original.backup(copy)
            if copy.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise DataQualityError("Research copy integrity check failed")


def run_manual_research_refresh(
    *,
    source_db: Path,
    expected_sha256: str,
    run_dir: Path,
    as_of: date,
    review_path: Path,
    confirm_research_network: bool,
    provider: Callable[..., list[PriceBar]] | None = None,
    at: datetime | None = None,
    config_path: Path = DEFAULT_CONFIG,
    operations_path: Path = DEFAULT_OPERATIONS,
    manifest_path: Path = DEFAULT_MANIFEST,
    audit_path: Path = DEFAULT_AUDIT,
    overlap_sessions: int = 30,
    pacer: RequestPacer | None = None,
) -> dict:
    """Backfill an isolated research copy with an explicitly selected provider.

    Inject provider in offline tests. In the CLI, only an explicit acknowledgment
    selects Yahoo. No production run/authorization flags are modified.
    """
    if confirm_research_network is not True:
        raise ValueError("Explicit --confirm-research-network is required")
    if provider is None or not callable(provider):
        raise ValueError("An explicit research provider is required")
    if isinstance(overlap_sessions, bool) or not 1 <= overlap_sessions <= 90:
        raise ValueError("overlap_sessions must be 1..90")

    _safety_preflight(
        source_db=source_db,
        expected_sha256=expected_sha256,
        run_dir=run_dir,
        as_of=as_of,
        at=at,
        config_path=config_path,
        operations_path=operations_path,
    )
    symbols, official_rows, provenance = load_pinned_sources(
        manifest_path, review_path, audit_path,
    )
    if len(symbols) != 25:
        raise ValueError("Only the frozen 25-symbol pilot is permitted")

    run_dir.mkdir(parents=True, exist_ok=False)
    copy_db = run_dir / "research_market_data.db"
    _create_isolated_copy(source_db, copy_db)

    fetcher = make_incremental_history_fetcher(
        copy_db,
        as_of=as_of,
        full_start=date(2025, 7, 1),
        overlap_sessions=overlap_sessions,
        pacer=pacer,
        provider=provider,
    )
    outcome = run_daily_batches(
        copy_db, symbols,
        as_of=as_of,
        fetcher=fetcher,
        batch_size=25,
        force=False,
    )

    if _sha256(source_db) != expected_sha256:
        raise ValueError("Frozen source DB changed during research backfill")

    results = [
        {
            "symbol": item.symbol,
            "status": item.status,
            "eligibility": item.eligibility,
            "error_category": item.error_category,
            "reason": item.reason,
        }
        for item in outcome.results
    ]
    status = {
        "market": "US",
        "mode": "ISOLATED_MANUAL_RESEARCH_ONLY",
        "as_of": as_of.isoformat(),
        "source_db_sha256": expected_sha256,
        "sandbox_db_sha256": _sha256(copy_db),
        "symbols_requested": len(symbols),
        "symbols_completed": len(outcome.results),
        "stopped_early": outcome.stopped_early,
        "unprocessed_symbols": list(outcome.unprocessed_symbols),
        "counts": outcome.counts,
        "results": results,
        "production_approved": False,
        "publication_enabled": False,
        "authority_advanced": False,
        "official_directory_is_stale": True,
        "price_basis": "YAHOO_SPLIT_ADJUSTED_CLOSE_NOT_TOTAL_RETURN",
        "disclaimer": "Frozen October 2026 pilot, not a current approved US universe.",
    }
    (run_dir / "ingestion.json").write_text(
        json.dumps(status, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )

    # Partial updates may reside in the isolated DB for diagnostics,
    # but a seemingly current ranking is NEVER written on partial coverage.
    if (
        outcome.stopped_early
        or len(outcome.results) != len(symbols)
        or outcome.counts["FAILED"] > 0
        or outcome.counts["SUCCESS"] + outcome.counts["SKIPPED"] != len(symbols)
    ):
        status["result"] = "INCOMPLETE_NO_RANKING"
        return status

    for symbol in symbols:
        bars = load_bars(copy_db, symbol)
        validate_recent_sessions(
            bars, as_of=as_of, required_sessions=253,
        )
        if bars[-1].date != as_of:
            raise DataQualityError(f"Research copy stale for {symbol}")

    report = build_research_report(
        as_of=as_of,
        symbols=symbols,
        official_rows=official_rows,
        load_bars=lambda symbol: load_bars(copy_db, symbol),
        metadata={
            **provenance,
            "research_only": True,
            "frozen_official_directory": True,
            "price_basis": status["price_basis"],
            "source_db_sha256": expected_sha256,
            "research_db_sha256": _sha256(copy_db),
        },
    )
    export_report(report, run_dir / "ranking")
    status["result"] = "COMPLETE_RESEARCH_ONLY"
    status["ranked"] = report["summary"]["ranked"]
    return status


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-db", type=Path, required=True)
    parser.add_argument("--expect-source-sha256", required=True)
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--confirm-research-network", action="store_true")
    args = parser.parse_args()

    status = run_manual_research_refresh(
        source_db=args.source_db,
        expected_sha256=args.expect_source_sha256,
        as_of=args.as_of,
        review_path=args.review,
        run_dir=args.run_dir,
        confirm_research_network=args.confirm_research_network,
        provider=fetch_history_bars if args.confirm_research_network else None,
    )
    print(json.dumps(
        {
            "result": status["result"],
            "as_of": status["as_of"],
            "counts": status["counts"],
            "ranked": status.get("ranked"),
            "sandbox": str(args.run_dir),
            "production": "DISABLED",
        },
        indent=2,
    ))
    return 0 if status["result"] == "COMPLETE_RESEARCH_ONLY" else 2


if __name__ == "__main__":
    raise SystemExit(main())
