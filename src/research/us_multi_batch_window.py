"""A6c.55 — manually approved bounded US research multi-batch window.

Default mode is a read-only preview. A manual opt-in may ingest at most THREE
consecutive 25-symbol cohorts, with a shared request pacer. No unattended
loop over 180 cohorts, no production/scheduling/publication authorization.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime
import json
from pathlib import Path
from typing import Callable

from src.calculation.engine import PriceBar
from src.data.providers.request_pacer import RequestPacer
from src.data.providers.yahoo_history import fetch_history_bars
from src.research.us_full_universe_batches import (
    PROJECT_ROOT,
    _json_file,
    _preflight,
    _workspace_progress,
    _workspace_record,
    run_one_full_universe_batch,
    validate_frozen_plan,
)

MAX_BATCHES_PER_MANUAL_WINDOW = 3


def run_controlled_batch_window(
    *,
    plan_path: Path,
    review_path: Path,
    expected_plan_sha256: str,
    workspace: Path,
    first_batch_id: int,
    batch_count: int,
    as_of: date,
    dry_run: bool = True,
    confirm_research_network: bool = False,
    provider: Callable[..., list[PriceBar]] | None = None,
    at: datetime | None = None,
    pacer: RequestPacer | None = None,
    config_path: Path = PROJECT_ROOT / "config/us.json",
    operations_path: Path = PROJECT_ROOT / "config/us_daily_operations.json",
) -> dict:
    """Preview, or explicitly execute, no more than three sequential batches.

    Stops before the next batch on any unresolved failure, provider/circuit
    interruption, or exception. Per-batch immutable receipts and SQLite
    checkpoints are owned by the existing one-batch runner.
    """
    plan = validate_frozen_plan(
        plan_path=plan_path,
        review_path=review_path,
        expected_plan_sha256=expected_plan_sha256,
    )
    _preflight(
        as_of=as_of,
        at=at,
        config_path=config_path,
        operations_path=operations_path,
    )
    if (
        type(first_batch_id) is not int
        or not 1 <= first_batch_id <= len(plan.batches)
    ):
        raise ValueError("Invalid first batch id")
    if (
        type(batch_count) is not int
        or not 1 <= batch_count <= MAX_BATCHES_PER_MANUAL_WINDOW
    ):
        raise ValueError("Batch count must be from 1 to 3")
    last_batch_id = first_batch_id + batch_count - 1
    if last_batch_id > len(plan.batches):
        raise ValueError("Requested batch window exceeds frozen plan")

    workspace = Path(workspace)
    if any(p.is_symlink() for p in (workspace, *workspace.parents)):
        raise ValueError("Symlinked workspace is forbidden")
    if workspace.exists() and not workspace.is_dir():
        raise ValueError("Research workspace is not a directory")

    progress_before = None
    if workspace.exists():
        expected = _workspace_record(plan, as_of)
        actual = _json_file(workspace / "workspace.json")
        if actual != expected:
            raise ValueError("Existing workspace conflicts with frozen plan")
        db_path = workspace / "research_market_data.db"
        if db_path.is_symlink() or not db_path.is_file():
            raise ValueError("Research workspace database missing or unsafe")
        progress_before = _workspace_progress(db_path, plan.symbols, as_of)

    batch_ids = tuple(range(first_batch_id, last_batch_id + 1))
    batches = [
        {
            "batch_id": batch_id,
            "symbols": list(plan.batches[batch_id - 1]),
        }
        for batch_id in batch_ids
    ]
    response = {
        "mode": "RESEARCH_MULTI_BATCH_MANUAL_ONLY",
        "as_of": as_of.isoformat(),
        "first_batch_id": first_batch_id,
        "last_batch_id": last_batch_id,
        "batch_count": batch_count,
        "candidate_count": len(plan.symbols),
        "planned_symbol_count": sum(len(b["symbols"]) for b in batches),
        "plan_sha256": plan.plan_sha256,
        "review_sha256": plan.review_sha256,
        "production_approved": False,
        "publication_enabled": False,
        "scheduled_execution_enabled": False,
        "full_market_rank_available": False,
        "workspace_progress_before": progress_before,
    }
    if dry_run:
        return {
            **response,
            "result": "PREFLIGHT_ONLY_NO_NETWORK_NO_WRITES",
            "planned_batches": batches,
        }

    if confirm_research_network is not True or provider is None or not callable(provider):
        raise ValueError("Manual research-network opt-in and provider required")

    # One instance across the entire window; never reset pacing between groups.
    shared_pacer = pacer if pacer is not None else RequestPacer()
    runs = []
    for batch_id in batch_ids:
        item = run_one_full_universe_batch(
            plan_path=plan_path,
            review_path=review_path,
            expected_plan_sha256=expected_plan_sha256,
            workspace=workspace,
            batch_id=batch_id,
            as_of=as_of,
            dry_run=False,
            confirm_research_network=True,
            provider=provider,
            pacer=shared_pacer,
            at=at,
            config_path=config_path,
            operations_path=operations_path,
        )
        runs.append({
            "batch_id": batch_id,
            "status": item["run_status"],
            "counts": item["counts"],
            "coverage_counts": item["coverage_counts"],
            "attempt_report": item["attempt_report"],
            "workspace_progress": item["workspace_progress"],
            "unprocessed_symbols": item["unprocessed_symbols"],
        })

        if item["run_status"] in {"HAS_FAILURES", "INTERRUPTED"}:
            return {
                **response,
                "result": "STOPPED_ON_BATCH_FAILURE",
                "executed_batch_count": len(runs),
                "next_unstarted_batch_id": (
                    batch_id + 1 if batch_id < last_batch_id else None
                ),
                "runs": runs,
                "workspace_progress_after": item["workspace_progress"],
            }

    after = runs[-1]["workspace_progress"]
    return {
        **response,
        "result": (
            "WINDOW_COMPLETE_WITH_COVERAGE_DEFERRALS"
            if any(
                r["coverage_counts"]["DEFERRED_SHORT_HISTORY"] > 0
                for r in runs
            ) else "WINDOW_COMPLETE"
        ),
        "executed_batch_count": len(runs),
        "next_unstarted_batch_id": None,
        "runs": runs,
        "workspace_progress_after": after,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--expect-plan-sha256", required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--first-batch-id", type=int, required=True)
    parser.add_argument("--batch-count", type=int, required=True)
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--confirm-research-network", action="store_true")
    args = parser.parse_args()

    result = run_controlled_batch_window(
        plan_path=args.plan,
        review_path=args.review,
        expected_plan_sha256=args.expect_plan_sha256,
        workspace=args.workspace,
        first_batch_id=args.first_batch_id,
        batch_count=args.batch_count,
        as_of=args.as_of,
        dry_run=not args.confirm_research_network,
        confirm_research_network=args.confirm_research_network,
        provider=fetch_history_bars if args.confirm_research_network else None,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return 2 if result["result"] == "STOPPED_ON_BATCH_FAILURE" else 0


if __name__ == "__main__":
    raise SystemExit(main())
