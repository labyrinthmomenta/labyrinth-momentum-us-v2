"""A6c.59 — explicit, auditable AIRI *unresolved* research quarantine.

A Yahoo data gap is NOT automatically repaired, reclassified as a recent IPO,
or accepted for 12-1 Momentum ranking. This standalone, non-production
checkpoint permits separate, manually approved future batches to proceed
while preserving the original AIRI=FAILED status and zero AIRI price bars.

The receipt MUST NOT be interpreted as permission to use AIRI prices,
enable full-market ranking, approve the universe, or publish trading signals.
Default CLI performs read-only validation. --record-quarantine writes exactly
one fresh receipt *outside* the research market-data workspace, never SQLite.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import date
import hashlib
import json
from pathlib import Path
import sqlite3

from src.research.us_airi_gap_diagnostic import (
    AS_OF,
    BATCH_ID,
    GAP_DATE,
    TICKER,
)
from src.research.us_full_universe_batches import (
    PROJECT_ROOT,
    _json_file,
    _preflight,
    _workspace_record,
    validate_frozen_plan,
)


AUDIT_SCOPE = "RESEARCH_ONLY_UNRESOLVED_DATA_GAP"
EXPECTED_QUERY_ORDER = (
    ("FULL_ORIGINAL_SEMANTICS", False, False),
    ("FOCUSED_ORIGINAL_SEMANTICS", False, False),
    ("FOCUSED_KEEP_NAN", True, True),
)


def _sha256(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _reject_symlinks(path: Path) -> None:
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError(f"Symlinked research input/output forbidden: {path}")


def _validated_evidence(
    *,
    plan_path: Path,
    review_path: Path,
    expected_plan_sha256: str,
    workspace: Path,
    diagnostic_path: Path,
    output_dir: Path,
) -> dict:
    plan = validate_frozen_plan(
        plan_path=plan_path,
        review_path=review_path,
        expected_plan_sha256=expected_plan_sha256,
    )
    _preflight(
        as_of=AS_OF,
        at=None,
        config_path=PROJECT_ROOT / "config/us.json",
        operations_path=PROJECT_ROOT / "config/us_daily_operations.json",
    )
    for path in (plan_path, review_path, workspace, diagnostic_path, output_dir):
        _reject_symlinks(path)
    if output_dir.exists() or output_dir.is_symlink():
        raise FileExistsError(f"Research quarantine already exists: {output_dir}")
    if output_dir.is_relative_to(workspace) or workspace.is_relative_to(output_dir):
        raise ValueError("Quarantine must be separate from market-data workspace")
    if any(path.is_relative_to(output_dir) for path in (
        plan_path, review_path, diagnostic_path,
    )):
        raise ValueError("Quarantine output would contain source evidence")

    if (
        len(plan.batches) < BATCH_ID
        or plan.batches[BATCH_ID - 1].count(TICKER) != 1
    ):
        raise ValueError("AIRI must appear exactly once in frozen batch six")
    review = _json_file(review_path)
    matches = [
        item for item in review["rows"]
        if item.get("symbol") == TICKER and item.get("decision") == "INCLUDE"
    ]
    if len(matches) != 1 or matches[0].get("mic") != "XASE":
        raise ValueError("Frozen directory does not confirm XASE AIRI identity")

    workspace_receipt = _json_file(workspace / "workspace.json")
    if workspace_receipt != _workspace_record(plan, AS_OF):
        raise ValueError("Research workspace does not match frozen evidence")

    db = workspace / "research_market_data.db"
    _reject_symlinks(db)
    if not db.is_file():
        raise ValueError("Research DB not found")
    if any(Path(str(db) + ext).exists() for ext in ("-wal", "-journal", "-shm")):
        raise ValueError("Research DB has an active journal/sidecar")
    db_sha = _sha256(db)

    attempt_path = workspace / "attempts" / "batch_006_attempt_001.json"
    attempt = _json_file(attempt_path)
    matches = [
        row for row in attempt.get("results", [])
        if row.get("symbol") == TICKER
    ]
    if (
        attempt.get("as_of") != AS_OF.isoformat()
        or attempt.get("batch_id") != BATCH_ID
        or attempt.get("plan_sha256") != plan.plan_sha256
        or attempt.get("production_approved") is not False
        or attempt.get("publication_enabled") is not False
        or len(matches) != 1
        or matches[0].get("status") != "FAILED"
        or matches[0].get("error_category") != "DATA_QUALITY_ERROR"
        or "first missing: 2026-11-19" not in matches[0].get("reason", "")
    ):
        raise ValueError("AIRI original failure receipt is not as expected")

    diagnostic = _json_file(diagnostic_path)
    if (
        diagnostic.get("result") != "DIAGNOSTIC_RECORDED_NO_MARKET_DB_WRITES"
        or diagnostic.get("mode") != "OFFLINE_RESEARCH_DIAGNOSTIC"
        or diagnostic.get("symbol") != TICKER
        or diagnostic.get("official_batch_id") != BATCH_ID
        or diagnostic.get("as_of") != AS_OF.isoformat()
        or diagnostic.get("missing_session") != GAP_DATE.isoformat()
        or diagnostic.get("plan_sha256") != plan.plan_sha256
        or diagnostic.get("review_sha256") != plan.review_sha256
        or diagnostic.get("source_workspace") != str(workspace)
        or diagnostic.get("source_db") != str(db)
        or diagnostic.get("research_db_sha256") != db_sha
        or diagnostic.get("source_db_sha256_after") != db_sha
        or diagnostic.get("original_error") != matches[0]["reason"]
        or diagnostic.get("observation") != "YAHOO_GAP_PERSISTS_OR_UNUSABLE"
        or diagnostic.get("corporate_action_status") != "UNVERIFIED_PROVIDER_ADJUSTMENTS"
        or diagnostic.get("automatic_bar_repair") is not False
        or diagnostic.get("raw_data_persistence_enabled") is not False
        or diagnostic.get("production_approved") is not False
        or diagnostic.get("publication_enabled") is not False
    ):
        raise ValueError("AIRI independent diagnostic is not consistent with source DB")

    observations = diagnostic.get("observations")
    if not isinstance(observations, list) or len(observations) != 3:
        raise ValueError("Exactly three diagnostic Yahoo queries required")
    for obs, (scope, keepna, present) in zip(
        observations, EXPECTED_QUERY_ORDER
    ):
        if (
            obs.get("scope") != scope
            or obs.get("keepna") is not keepna
            or obs.get("gap_day_present") is not present
            or obs.get("gap_day_valid_ohlcv") is not False
        ):
            raise ValueError("Yahoo observations do not substantiate the gap")
    gap_rows = [
        row for row in observations[2]["window"]
        if row.get("date") == GAP_DATE.isoformat()
    ]
    if len(gap_rows) != 1 or any(
        gap_rows[0].get(key) is not None
        for key in ("Open", "High", "Low", "Close")
    ):
        raise ValueError("Yahoo gap is no longer proven OHLC-empty")

    uri = db.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.execute("PRAGMA query_only=ON")
        if conn.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("Research DB integrity check failed")
        airi = conn.execute(
            "SELECT status,error_category FROM download_status WHERE symbol=?",
            (TICKER,),
        ).fetchone()
        bar_count = conn.execute(
            "SELECT COUNT(*) FROM daily_bars WHERE symbol=?",
            (TICKER,),
        ).fetchone()[0]
        if airi != ("FAILED", "DATA_QUALITY_ERROR") or bar_count:
            raise ValueError("AIRI must remain failed and have no stored bars")

        table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' "
            "AND name='research_short_history'"
        ).fetchone()
        deferred_symbols = (
            {row[0] for row in conn.execute("SELECT symbol FROM research_short_history")}
            if table else set()
        )
        status_rows = conn.execute(
            "SELECT symbol,status FROM download_status"
        ).fetchall()
        if any(status not in {"SUCCESS", "FAILED"} for _, status in status_rows):
            raise ValueError("Other market ingestion is still in progress")
        unresolved = {
            symbol for symbol, status in status_rows
            if status == "FAILED" and symbol not in deferred_symbols
        }
        if unresolved != {TICKER}:
            raise ValueError("More than one unresolved data-quality failure")
        if TICKER in deferred_symbols:
            raise ValueError("AIRI cannot masquerade as a short-history deferral")
        if set(symbol for symbol, _ in status_rows) != set(
            symbol for batch in plan.batches[:6] for symbol in batch
        ):
            raise ValueError("Expected first six 25-name batches checkpointed")

    if (
        _sha256(db) != db_sha
        or _sha256(plan_path) != plan.plan_sha256
        or _sha256(review_path) != plan.review_sha256
    ):
        raise ValueError("Source data changed during read-only quarantine checks")

    return {
        "schema_version": 1,
        "mode": AUDIT_SCOPE,
        "market": "US",
        "symbol": TICKER,
        "as_of": AS_OF.isoformat(),
        "source_batch_id": BATCH_ID,
        "source_gap_session": GAP_DATE.isoformat(),
        "research_status": "QUARANTINED_UNRESOLVED_PROVIDER_GAP",
        "raw_ingestion_status": "FAILED",
        "raw_ingestion_error_category": "DATA_QUALITY_ERROR",
        "classification": "DATA_INCOMPLETE_NOT_RANKABLE",
        "diagnostic_observation": "YAHOO_GAP_PERSISTS_OR_UNUSABLE",
        "corporate_action_status": "UNVERIFIED_PROVIDER_ADJUSTMENTS",
        "plan_sha256": plan.plan_sha256,
        "review_sha256": plan.review_sha256,
        "workspace_manifest_sha256": _sha256(workspace / "workspace.json"),
        "diagnostic_sha256": _sha256(diagnostic_path),
        "original_batch_attempt_sha256": _sha256(attempt_path),
        "research_db_sha256_at_quarantine": db_sha,
        "workspace": str(workspace),
        "diagnostic_file": str(diagnostic_path),
        "research_market_db_unchanged": True,
        "quarantined_symbols": [TICKER],
        "unresolved_failure_count": 1,
        "ranked_symbols_added": 0,
        "market_bars_created": 0,
        "production_approved": False,
        "publication_enabled": False,
        "scheduled_execution_enabled": False,
        "full_market_rank_available": False,
        "requires_manual_future_reconciliation": True,
        "scope": (
            "This manual evidence receipt permits independent future research "
            "batch windows to be executed; it does not change the AIRI failure, "
            "repair data, validate rankings, or authorize production."
        ),
    }


def quarantine(
    *,
    plan_path: Path,
    review_path: Path,
    expected_plan_sha256: str,
    workspace: Path,
    diagnostic_path: Path,
    output_dir: Path,
    record_quarantine: bool = False,
) -> dict:
    evidence = _validated_evidence(
        plan_path=Path(plan_path),
        review_path=Path(review_path),
        expected_plan_sha256=expected_plan_sha256,
        workspace=Path(workspace),
        diagnostic_path=Path(diagnostic_path),
        output_dir=Path(output_dir),
    )
    if not record_quarantine:
        return {
            **evidence,
            "result": "PREFLIGHT_ONLY_NO_WRITES_NO_NETWORK",
            "output_dir": str(output_dir),
        }
    output_dir.mkdir(parents=True, exist_ok=False)
    receipt = output_dir / "airi_research_quarantine.json"
    result = {
        **evidence,
        "result": "MANUAL_RESEARCH_QUARANTINE_RECORDED",
        "quarantine_receipt": str(receipt),
    }
    with receipt.open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, sort_keys=True,
                  indent=2, allow_nan=False)
        f.write("\n")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--expect-plan-sha256", required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--diagnostic", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--record-quarantine", action="store_true")
    args = parser.parse_args()

    report = quarantine(
        plan_path=args.plan,
        review_path=args.review,
        expected_plan_sha256=args.expect_plan_sha256,
        workspace=args.workspace,
        diagnostic_path=args.diagnostic,
        output_dir=args.output_dir,
        record_quarantine=args.record_quarantine,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
