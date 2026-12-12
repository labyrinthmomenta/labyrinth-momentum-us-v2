"""A6c.55 offline manual multi-batch window contracts; never call Yahoo."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json

import pytest

from src.data.providers.request_pacer import RequestPacer
from src.research.us_multi_batch_window import (
    run_controlled_batch_window,
)
from tests.test_us_full_universe_batches import (
    arguments, pilot as pilot_fixture,
)

pilot = pilot_fixture


def kwargs(pilot):
    args = arguments(pilot)
    args["first_batch_id"] = 1
    args["batch_count"] = 2
    return args


def test_preview_is_bounded_and_writes_nothing(pilot):
    args = kwargs(pilot)
    args["provider"] = lambda *a, **k: pytest.fail("No network in preview")
    r = run_controlled_batch_window(dry_run=True, **args)
    assert r["result"] == "PREFLIGHT_ONLY_NO_NETWORK_NO_WRITES"
    assert r["planned_symbol_count"] == 26
    assert [b["batch_id"] for b in r["planned_batches"]] == [1, 2]
    assert r["publication_enabled"] is False
    assert r["scheduled_execution_enabled"] is False
    assert not pilot["workspace"].exists()


def test_bounds_reject_more_than_three_groups_even_dry(pilot):
    args = kwargs(pilot)
    with pytest.raises(ValueError, match="1 to 3"):
        run_controlled_batch_window(
            dry_run=True, **{**args, "batch_count": 4},
        )
    with pytest.raises(ValueError, match="exceeds frozen plan"):
        run_controlled_batch_window(
            dry_run=True,
            **{**args, "first_batch_id": 2},
        )
    with pytest.raises(ValueError, match="Invalid first batch"):
        run_controlled_batch_window(
            dry_run=True,
            **{**args, "first_batch_id": 0},
        )
    assert not pilot["workspace"].exists()


def test_two_groups_share_pacer_and_accumulate_progress(pilot):
    args = kwargs(pilot)
    calls = []
    def provider(symbol, *, start, end):
        calls.append(symbol)
        return pilot["provider"](symbol, start=start, end=end)
    args["provider"] = provider
    paced = []
    pacer = RequestPacer(min_interval_seconds=0)
    pacer.wait_for_slot = lambda: paced.append(1)
    args["pacer"] = pacer

    result = run_controlled_batch_window(
        dry_run=False, confirm_research_network=True, **args,
    )
    assert result["result"] == "WINDOW_COMPLETE"
    assert result["executed_batch_count"] == 2
    assert result["next_unstarted_batch_id"] is None
    assert result["workspace_progress_after"] == {
        "total": 26,
        "success_at_as_of": 26,
        "deferred_short_history": 0,
        "failure_or_in_progress": 0,
        "not_attempted": 0,
    }
    assert len(calls) == len(paced) == 26
    assert result["runs"][0]["counts"]["SUCCESS"] == 25
    assert result["runs"][1]["counts"]["SUCCESS"] == 1
    assert result["full_market_rank_available"] is False
    assert result["production_approved"] is False


def test_short_history_deferral_does_not_stop_next_batch(pilot):
    args = kwargs(pilot)
    base = pilot["provider"]
    def short(symbol, *, start, end):
        full = base(symbol, start=start, end=end)
        return full[-134:] if symbol == "A00" else full

    args["provider"] = short
    result = run_controlled_batch_window(
        dry_run=False, confirm_research_network=True, **args,
    )
    assert result["result"] == "WINDOW_COMPLETE_WITH_COVERAGE_DEFERRALS"
    assert result["executed_batch_count"] == 2
    assert result["runs"][0]["status"] == "BATCH_COVERAGE_LIMITED"
    assert result["runs"][0]["coverage_counts"]["DEFERRED_SHORT_HISTORY"] == 1
    assert result["runs"][1]["status"] == "BATCH_COMPLETE"
    assert result["workspace_progress_after"]["success_at_as_of"] == 25
    assert result["workspace_progress_after"]["deferred_short_history"] == 1
    assert result["workspace_progress_after"]["failure_or_in_progress"] == 0


def test_provider_failure_stops_next_group_and_preserves_receipts(pilot):
    args = kwargs(pilot)
    base = pilot["provider"]
    calls = []
    def provider(symbol, *, start, end):
        calls.append(symbol)
        if symbol == "A00":
            raise TimeoutError("Simulated outage")
        return base(symbol, start=start, end=end)
    args["provider"] = provider

    r = run_controlled_batch_window(
        dry_run=False, confirm_research_network=True, **args,
    )
    assert r["result"] == "STOPPED_ON_BATCH_FAILURE"
    assert r["executed_batch_count"] == 1
    assert r["next_unstarted_batch_id"] == 2
    assert r["runs"][0]["status"] == "HAS_FAILURES"
    assert r["workspace_progress_after"]["failure_or_in_progress"] == 1
    assert not (pilot["workspace"] / "attempts/batch_002_attempt_001.json").exists()
    assert (pilot["workspace"] / "attempts/batch_001_attempt_001.json").exists()
    assert "A25" not in calls


def test_resume_skips_finished_symbols_across_batches(pilot):
    args = kwargs(pilot)
    first = run_controlled_batch_window(
        dry_run=False, confirm_research_network=True,
        **{**args, "batch_count": 1},
    )
    assert first["result"] == "WINDOW_COMPLETE"
    only = []
    original = pilot["provider"]
    def provider(symbol, *, start, end):
        only.append(symbol)
        assert symbol == "A25"
        return original(symbol, start=start, end=end)
    second = run_controlled_batch_window(
        dry_run=False, confirm_research_network=True,
        **{**args, "provider": provider},
    )
    assert second["result"] == "WINDOW_COMPLETE"
    assert second["runs"][0]["counts"]["SKIPPED"] == 25
    assert second["runs"][1]["counts"]["SUCCESS"] == 1
    assert second["workspace_progress_before"]["success_at_as_of"] == 25
    assert second["workspace_progress_after"]["success_at_as_of"] == 26
    assert only == ["A25"]


def test_manual_opt_in_is_required(pilot):
    args = kwargs(pilot)
    with pytest.raises(ValueError, match="opt-in"):
        run_controlled_batch_window(
            dry_run=False, confirm_research_network=False, **args,
        )
    assert not pilot["workspace"].exists()


def test_existing_workspace_plan_and_session_must_match(pilot):
    args = kwargs(pilot)
    run_controlled_batch_window(
        dry_run=False, confirm_research_network=True,
        **{**args, "batch_count": 1},
    )
    new = {
        **args,
        "as_of": datetime(2026, 12, 12, tzinfo=timezone.utc),
    }
    with pytest.raises(ValueError):
        run_controlled_batch_window(dry_run=True, **new)

    pilot["review"]["rows"][0]["name"] = "Other evidence"
    pilot["review_path"].write_text(json.dumps(pilot["review"]))
    with pytest.raises(ValueError, match="workspace conflicts"):
        run_controlled_batch_window(dry_run=True, **args)
