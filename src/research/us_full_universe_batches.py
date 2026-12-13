"""A6c.53 — manual, resumable, research-only US directory batch bootstrap.

Explicitly uses a local, hash-pinned December universe review and batch plan.
Each invocation processes ONE batch of at most 25 symbols in an isolated DB.
Does not enable the protected daily ingestion runner, schedule, trusted
authority, full-market percentile, trading signals or public publication.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from typing import Callable, Sequence

import exchange_calendars as xcals

from src.calculation.engine import DataQualityError, PriceBar
from src.data.daily_batch_orchestrator import run_daily_batches
from src.data.daily_run_lock import hold_daily_ingestion_lock
from src.data.providers.controlled_yahoo import (
    make_controlled_yahoo_history_fetcher,
)
from src.data.providers.request_pacer import RequestPacer
from src.data.providers.yahoo_history import fetch_history_bars
from src.data.session_clock import resolve_ingestion_session
from src.research.us_batch_coverage import (
    assess_short_history,
    ensure_short_history_table,
    read_short_histories,
    record_short_history,
)
from src.research.us_provider_symbol_map import (
    EXPLICIT_ALIASES,
    alias_receipt,
    yahoo_symbol_for,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
POLICY_VERSION = "common-stock-directory-review-v2"
SHA_RE = re.compile(r"[0-9a-f]{64}")
# The directory ticker is never transformed into a Yahoo ticker implicitly.
PRICE_BASIS = "YAHOO_SPLIT_ADJUSTED_NOT_TOTAL_RETURN"


@dataclass(frozen=True)
class FrozenBatchPlan:
    plan_sha256: str
    review_sha256: str
    symbols: tuple[str, ...]
    batches: tuple[tuple[str, ...], ...]
    sources: tuple[tuple[str, str, str], ...]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for piece in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(piece)
    return digest.hexdigest()


def _json_file(path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing or unsafe JSON input: {path}")

    def no_duplicates(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(f"Duplicate JSON key: {key}")
            obj[key] = value
        return obj

    result = json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=no_duplicates,
    )
    if not isinstance(result, dict):
        raise ValueError(f"Not a JSON object: {path}")
    return result


def validate_frozen_plan(
    *,
    plan_path: Path,
    review_path: Path,
    expected_plan_sha256: str,
) -> FrozenBatchPlan:
    """Cross-check every batch with every original INCLUDE classification."""
    if (
        not isinstance(expected_plan_sha256, str)
        or SHA_RE.fullmatch(expected_plan_sha256) is None
    ):
        raise ValueError("Expected a valid plan SHA256")
    if _sha256_input_file(plan_path) != expected_plan_sha256:
        raise ValueError("Pinned plan SHA256 mismatch")

    plan, review = _json_file(plan_path), _json_file(review_path)
    if (
        review.get("status") != "REVIEW_ONLY"
        or review.get("production_eligible") is not False
        or review.get("policy_version") != POLICY_VERSION
        or plan.get("mode") != "RESEARCH_PLANNING_ONLY"
        or plan.get("production_approved") is not False
        or plan.get("universe_point_in_time_verified") is not False
        or plan.get("market") != "US"
        or plan.get("policy_version") != POLICY_VERSION
        or plan.get("as_of_source_date_minimum") != "2026-12-11"
    ):
        raise ValueError("Frozen December 2026 research-only policy rejected")

    rows = review.get("rows")
    if not isinstance(rows, list) or len(rows) != review.get("total"):
        raise ValueError("Full classified official review rows required")
    if any(
        not isinstance(row, dict)
        or row.get("production_eligible") is not False
        or row.get("decision") not in {"INCLUDE", "EXCLUDE", "REVIEW_REQUIRED"}
        or not isinstance(row.get("symbol"), str)
        or not row["symbol"].strip()
        for row in rows
    ):
        raise ValueError("Malformed official review row")
    counts = Counter(r["decision"] for r in rows)
    if dict(counts) != review.get("counts") or dict(counts) != plan.get("decision_counts"):
        raise ValueError("Classification totals differ from plan")
    if review["total"] != plan.get("total_official_records"):
        raise ValueError("Official total differs from batch plan")
    if plan.get("official_sources") != review.get("sources"):
        raise ValueError("Official source provenance mismatch")
    sources = review.get("sources")
    if not isinstance(sources, list) or len(sources) != 2:
        raise ValueError("Exactly two official directories required")

    source_receipts = []
    for src in sources:
        if (
            src.get("source") not in {"nasdaqlisted", "otherlisted"}
            or not isinstance(src.get("sha256"), str)
            or SHA_RE.fullmatch(src["sha256"]) is None
        ):
            raise ValueError("Invalid official source receipt")
        created = datetime.fromisoformat(src["created_at"])
        if created.tzinfo is None or created.utcoffset() is None:
            raise ValueError("Official source time must be timezone-aware")
        if created.date() < date(2026, 12, 11):
            raise ValueError("Official source capture is stale")
        source_receipts.append((
            src["source"], src["sha256"], src["created_at"],
        ))
    if {item[0] for item in source_receipts} != {"nasdaqlisted", "otherlisted"}:
        raise ValueError("Duplicate official source")
    if source_receipts[0][2] != source_receipts[1][2]:
        raise ValueError("Official source timestamps disagree")

    included = [r for r in rows if r["decision"] == "INCLUDE"]
    if any(r.get("mic") not in {"XNAS", "XNYS", "XASE"} for r in included):
        raise ValueError("INCLUDE outside approved MIC scope")
    for row in included:
        alias = EXPLICIT_ALIASES.get(row["symbol"])
        if alias is not None and row["mic"] != alias.mic:
            raise ValueError(
                f"Official exchange does not match provider alias: {row['symbol']}"
            )
    candidates = sorted(r["symbol"] for r in included)
    if len(candidates) != len(set(candidates)):
        raise ValueError("Duplicate INCLUDE ticker; quarantine ambiguity")
    if any(s != s.strip() or s.upper() != s for s in candidates):
        raise ValueError("Non-canonical INCLUDE ticker")

    if (
        type(plan.get("batch_size")) is not int
        or plan["batch_size"] != 25
        or plan.get("candidate_count") != len(candidates)
    ):
        raise ValueError("Candidate count or batch size mismatch")
    proposed = plan.get("batches")
    if not isinstance(proposed, list) or not proposed:
        raise ValueError("Missing numbered batches")
    if plan.get("batch_count") != len(proposed):
        raise ValueError("Batch count mismatch")
    chunks = tuple(
        tuple(candidates[i:i + 25])
        for i in range(0, len(candidates), 25)
    )
    if len(chunks) != len(proposed):
        raise ValueError("Number of batches is incorrect")
    for i, (actual, expected) in enumerate(zip(proposed, chunks), start=1):
        if (
            not isinstance(actual, dict)
            or set(actual) != {"batch_id", "symbols"}
            or type(actual["batch_id"]) is not int
            or actual["batch_id"] != i
            or actual["symbols"] != list(expected)
        ):
            raise ValueError(f"Batch {i} differs from canonical plan")

    return FrozenBatchPlan(
        plan_sha256=expected_plan_sha256,
        review_sha256=_sha256(review_path),
        symbols=tuple(candidates),
        batches=chunks,
        sources=tuple(source_receipts),
    )


def _sha256_input_file(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing or symlinked input: {path}")
    return _sha256(path)


def _preflight(
    *,
    as_of: date,
    at: datetime | None,
    config_path: Path,
    operations_path: Path,
) -> None:
    config = _json_file(config_path)
    operations = _json_file(operations_path)
    if (
        config.get("market") != "US"
        or config.get("status") != "BOOTSTRAP_ONLY"
        or config.get("publication_enabled") is not False
        or config.get("vcp_production_enabled") is not False
        or operations.get("market") != "US"
        or operations.get("mode") != "PILOT_ONLY"
        or operations.get("manifest_path") != "config/us_pilot_manifest.json"
        or operations.get("live_provider_enabled") is not False
        or operations.get("scheduled_execution_enabled") is not False
        or operations.get("publication_enabled") is not False
    ):
        raise ValueError("Production or daily operational policy not isolated")
    if isinstance(as_of, datetime) or not isinstance(as_of, date):
        raise ValueError("Expected a completed session date")
    if at is not None and (at.tzinfo is None or at.utcoffset() is None):
        raise ValueError("Injected clock must be timezone-aware")
    if not xcals.get_calendar("XNYS").is_session(as_of):
        raise ValueError("as_of is not an XNYS session")
    latest = resolve_ingestion_session(
        at=at, settlement_delay_minutes=120,
    )
    if as_of > latest:
        raise ValueError(
            f"Requested {as_of} exceeds completed session {latest}"
        )
    if as_of < date(2026, 12, 11):
        raise ValueError("as_of precedes the frozen official directory")


def _workspace_record(plan: FrozenBatchPlan, as_of: date) -> dict:
    return {
        "schema_version": 1,
        "market": "US",
        "mode": "RESEARCH_BATCH_BOOTSTRAP_ONLY",
        "as_of": as_of.isoformat(),
        "plan_sha256": plan.plan_sha256,
        "review_sha256": plan.review_sha256,
        "source_receipts": [list(item) for item in plan.sources],
        "candidate_count": len(plan.symbols),
        "batch_count": len(plan.batches),
        "price_basis": PRICE_BASIS,
        "universe_point_in_time_verified": False,
        "production_approved": False,
        "publication_enabled": False,
        "authority_advanced": False,
    }


def _initialize_workspace(
    workspace: Path, expected: dict,
) -> Path:
    """Create a fresh resumable research DB, or verify an existing workspace."""
    if any(p.is_symlink() for p in (workspace, *workspace.parents)):
        raise ValueError("Symlinked workspace directory is forbidden")
    if workspace.exists() and not workspace.is_dir():
        raise ValueError("Workspace must be a directory")

    db_path = workspace / "research_market_data.db"
    manifest_path = workspace / "workspace.json"

    if not workspace.exists():
        workspace.mkdir(parents=True, exist_ok=False)
        with sqlite3.connect(db_path) as conn:
            conn.executescript(
                "CREATE TABLE daily_bars ("
                "symbol TEXT NOT NULL, session_date TEXT NOT NULL, "
                "open REAL NOT NULL, high REAL NOT NULL, "
                "low REAL NOT NULL, close REAL NOT NULL, volume REAL NOT NULL,"
                "PRIMARY KEY(symbol,session_date));"
                "CREATE TABLE download_status ("
                "symbol TEXT PRIMARY KEY, last_attempt_utc TEXT,"
                "last_success_utc TEXT, last_session TEXT,"
                "status TEXT NOT NULL, error_message TEXT,"
                "error_category TEXT);"
            )
        with manifest_path.open("x", encoding="utf-8") as f:
            json.dump(expected, f, indent=2, sort_keys=True)
            f.write("\n")
    elif _json_file(manifest_path) != expected:
        raise ValueError("Research workspace manifest does not match frozen plan")

    if db_path.is_symlink() or not db_path.is_file():
        raise ValueError("Research DB missing or symlinked")
    with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.execute("PRAGMA query_only=ON")
        if conn.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("Research DB integrity check failed")
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if not {"daily_bars", "download_status"}.issubset(tables):
            raise ValueError("Research DB missing required tables")
    return db_path


def _workspace_progress(db_path: Path, symbols: Sequence[str], as_of: date) -> dict:
    allowed = set(symbols)
    with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.execute("PRAGMA query_only=ON")
        rows = conn.execute(
            "SELECT symbol,status,last_session FROM download_status"
        ).fetchall()
        stored = {
            row[0] for row in conn.execute("SELECT DISTINCT symbol FROM daily_bars")
        }
    if any(sym not in allowed for sym in stored):
        raise ValueError("Research DB contains out-of-plan bars")
    if any(sym not in allowed for sym, _, _ in rows):
        raise ValueError("Research DB contains out-of-plan status")
    status_map = {sym: (status, last) for sym, status, last in rows}
    deferred = read_short_histories(db_path)
    for symbol, evidence in deferred.items():
        if symbol not in allowed:
            raise ValueError("Research coverage contains out-of-plan symbol")
        if evidence["as_of"] != as_of.isoformat():
            raise ValueError("Research coverage as_of mismatch")
        if status_map.get(symbol, (None,))[0] != "FAILED":
            raise ValueError("Research coverage conflicts with ingestion status")
    done = sum(
        state == "SUCCESS" and session == as_of.isoformat()
        for state, session in status_map.values()
    )
    return {
        "total": len(symbols),
        "success_at_as_of": done,
        "deferred_short_history": len(deferred),
        "failure_or_in_progress": sum(
            state in {"FAILED", "IN_PROGRESS"} and symbol not in deferred
            for symbol, (state, _) in status_map.items()
        ),
        "not_attempted": len(symbols) - len(status_map),
    }


def run_one_full_universe_batch(
    *,
    plan_path: Path,
    review_path: Path,
    expected_plan_sha256: str,
    workspace: Path,
    batch_id: int,
    as_of: date,
    dry_run: bool = True,
    confirm_research_network: bool = False,
    provider: Callable[..., list[PriceBar]] | None = None,
    at: datetime | None = None,
    pacer: RequestPacer | None = None,
    config_path: Path = PROJECT_ROOT / "config/us.json",
    operations_path: Path = PROJECT_ROOT / "config/us_daily_operations.json",
) -> dict:
    """Preview or ingest one numbered batch; successful symbols skip on resume."""
    plan = validate_frozen_plan(
        plan_path=plan_path, review_path=review_path,
        expected_plan_sha256=expected_plan_sha256,
    )
    _preflight(
        as_of=as_of, at=at,
        config_path=config_path, operations_path=operations_path,
    )
    if type(batch_id) is not int or not 1 <= batch_id <= len(plan.batches):
        raise ValueError("Requested batch ID is outside the frozen plan")

    symbols = plan.batches[batch_id - 1]
    unresolved = [
        symbol for symbol in symbols if yahoo_symbol_for(symbol) is None
    ]
    aliases = [
        alias_receipt(symbol)
        for symbol in symbols
        if alias_receipt(symbol) is not None
    ]
    preview = {
        "mode": "RESEARCH_ONLY",
        "as_of": as_of.isoformat(),
        "batch_id": batch_id,
        "batch_count": len(plan.batches),
        "batch_symbols": list(symbols),
        "provider_mapping_unresolved": unresolved,
        "explicit_provider_aliases": aliases,
        "plan_sha256": plan.plan_sha256,
        "production_approved": False,
        "publication_enabled": False,
    }
    if dry_run:
        return {"result": "PREFLIGHT_ONLY_NO_WRITES", **preview}

    if confirm_research_network is not True or provider is None or not callable(provider):
        raise ValueError("Explicit provider and research-network approval required")

    workspace = Path(workspace)
    db = _initialize_workspace(workspace, _workspace_record(plan, as_of))

    with hold_daily_ingestion_lock(db):
        # Research schema migration applies to the isolated workspace only.
        ensure_short_history_table(db)

        # A contaminated workspace must never trigger fresh provider calls.
        _workspace_progress(db, plan.symbols, as_of)

        # Check that immutable review/plan inputs did not change while creating DB.
        if (
            _sha256_input_file(plan_path) != plan.plan_sha256
            or _sha256_input_file(review_path) != plan.review_sha256
        ):
            raise ValueError("Frozen source inputs changed during setup")

        reports = workspace / "attempts"
        reports.mkdir(parents=True, exist_ok=True)
        if reports.is_symlink():
            raise ValueError("Symlinked attempt report directory")
        pattern = f"batch_{batch_id:03d}_attempt_*.json"
        number = len(list(reports.glob(pattern))) + 1
        attempt_file = reports / f"batch_{batch_id:03d}_attempt_{number:03d}.json"
        if attempt_file.exists() or attempt_file.is_symlink():
            raise FileExistsError(attempt_file)

        # A verified *short contiguous* history is a coverage limitation,
        # never a valid 12-1 Momentum sample and never proof of an IPO.
        previous_deferrals = read_short_histories(db)
        pending = tuple(s for s in symbols if s not in previous_deferrals)
        short_observations: dict[str, dict] = {}

        # Exact evidence-pinned class aliases only; no generic dot replacement.
        # The ingestion status/database key remains the *official* symbol.
        def guarded_provider(symbol: str, *, start: date, end: date) -> list[PriceBar]:
            provider_symbol = yahoo_symbol_for(symbol)
            if provider_symbol is None:
                raise DataQualityError(
                    f"Provider mapping unresolved for official symbol: {symbol}"
                )
            bars = list(provider(provider_symbol, start=start, end=end))
            evidence = assess_short_history(bars, as_of=as_of)
            if evidence is not None:
                short_observations[symbol] = evidence
            return bars

        fetcher = make_controlled_yahoo_history_fetcher(
            start=date(2025, 1, 1),
            end=as_of + timedelta(days=1),
            pacer=pacer,
            provider=guarded_provider,
        )

        result = run_daily_batches(
            db, pending,
            as_of=as_of, fetcher=fetcher, batch_size=25,
        )

        for item in result.results:
            if (
                item.status == "FAILED"
                and item.error_category == "DATA_QUALITY_ERROR"
                and item.symbol in short_observations
            ):
                record_short_history(
                    db, symbol=item.symbol, as_of=as_of,
                    coverage=short_observations[item.symbol],
                )

        deferrals = read_short_histories(db)
        progress = _workspace_progress(db, plan.symbols, as_of)
        attempted = {item.symbol: item for item in result.results}
        report_results = []
        coverage_counts = {
            "SUCCESS": 0, "SKIPPED": 0,
            "DEFERRED_SHORT_HISTORY": 0,
            "FAILED": 0, "NOT_ATTEMPTED": 0,
        }

        for symbol in symbols:
            item = attempted.get(symbol)
            evidence = deferrals.get(symbol)
            if evidence is not None:
                classification = "DEFERRED_SHORT_HISTORY"
                report_results.append({
                    "symbol": symbol,
                    "status": classification,
                    "raw_ingestion_status": item.status if item else "FAILED",
                    "rows": 0,
                    "eligibility": "DATA_INCOMPLETE",
                    "error_category": None,
                    "retryable": False,
                    "reason": (
                        "Verified contiguous provider history below 253 "
                        "sessions; not yet eligible for Momentum/FIP ranking"
                    ),
                    "coverage": evidence,
                })
            elif item is not None:
                classification = item.status
                report_results.append({
                    "symbol": item.symbol,
                    "status": classification,
                    "raw_ingestion_status": item.status,
                    "rows": item.rows,
                    "eligibility": item.eligibility,
                    "error_category": item.error_category,
                    "retryable": item.retryable,
                    "reason": item.reason,
                    "coverage": None,
                })
            else:
                classification = "NOT_ATTEMPTED"
                report_results.append({
                    "symbol": symbol, "status": classification,
                    "raw_ingestion_status": None,
                    "rows": 0, "eligibility": None,
                    "error_category": None, "retryable": False,
                    "reason": "Batch circuit breaker stopped pending work",
                    "coverage": None,
                })
            coverage_counts[classification] += 1

        run_status = (
            "INTERRUPTED" if result.stopped_early
            else "HAS_FAILURES" if coverage_counts["FAILED"]
            else "BATCH_COVERAGE_LIMITED"
            if coverage_counts["DEFERRED_SHORT_HISTORY"]
            else "BATCH_COMPLETE"
        )

        status = {
            **preview,
            "result": "BATCH_ATTEMPT_RECORDED",
            "run_status": run_status,
            "counts": result.counts,
            "coverage_counts": coverage_counts,
            "stopped_early": result.stopped_early,
            "unprocessed_symbols": list(result.unprocessed_symbols),
            "results": report_results,
            "workspace_progress": progress,
            "price_basis": PRICE_BASIS,
            "full_market_rank_available": False,
            "universe_point_in_time_verified": False,
        }
        # Immutable attempt receipts and SQLite resume are independent.
        with attempt_file.open("x", encoding="utf-8") as stream:
            json.dump(status, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write("\n")
        status["attempt_report"] = str(attempt_file)
        return status


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--expect-plan-sha256", required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--batch-id", type=int, required=True)
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--confirm-research-network", action="store_true")
    args = parser.parse_args()

    result = run_one_full_universe_batch(
        plan_path=args.plan,
        review_path=args.review,
        expected_plan_sha256=args.expect_plan_sha256,
        workspace=args.workspace,
        batch_id=args.batch_id,
        as_of=args.as_of,
        dry_run=not args.confirm_research_network,
        confirm_research_network=args.confirm_research_network,
        provider=fetch_history_bars if args.confirm_research_network else None,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return (
        2 if result.get("run_status") in {"HAS_FAILURES", "INTERRUPTED"}
        else 0
    )


if __name__ == "__main__":
    raise SystemExit(main())
