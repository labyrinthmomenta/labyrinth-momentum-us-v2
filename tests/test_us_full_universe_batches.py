"""A6c.53: offline contracts for the full-universe research batch foundation."""
from collections import Counter
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3

import exchange_calendars as xcals
import pytest

from src.calculation.engine import PriceBar
from src.data.providers.request_pacer import RequestPacer
from src.research.us_full_universe_batches import (
    run_one_full_universe_batch,
    validate_frozen_plan,
)

AS_OF = date(2026, 12, 11)
AT = datetime(2026, 12, 12, 13, 0, tzinfo=timezone.utc)


@pytest.fixture
def pilot(tmp_path):
    symbols = [f"A{i:02}" for i in range(26)]
    rows = [
        {
            "symbol": sym, "mic": "XNAS", "decision": "INCLUDE",
            "production_eligible": False, "reason": "OFFLINE_TEST",
        }
        for sym in symbols
    ]
    rows += [
        {
            "symbol": "REV", "mic": "XNYS",
            "decision": "REVIEW_REQUIRED", "production_eligible": False,
        },
        {
            "symbol": "EXC", "mic": "XASE",
            "decision": "EXCLUDE", "production_eligible": False,
        },
    ]
    sources = [
        {"source": name, "sha256": "a" * 64,
         "created_at": "2026-12-11T18:01:00-05:00",
         "retrieved_at": "2026-12-12T13:03:24+00:00"}
        for name in ("nasdaqlisted", "otherlisted")
    ]
    counts = dict(Counter(row["decision"] for row in rows))
    review = {
        "status": "REVIEW_ONLY", "policy_version": (
            "common-stock-directory-review-v2"
        ),
        "production_eligible": False, "total": len(rows),
        "counts": counts, "sources": sources, "rows": rows,
    }
    plan = {
        "schema_version": 1, "market": "US",
        "mode": "RESEARCH_PLANNING_ONLY",
        "production_approved": False,
        "universe_point_in_time_verified": False,
        "as_of_source_date_minimum": "2026-12-11",
        "policy_version": "common-stock-directory-review-v2",
        "official_sources": sources,
        "total_official_records": len(rows),
        "decision_counts": counts,
        "candidate_count": len(symbols),
        "batch_size": 25,
        "batch_count": 2,
        "batches": [
            {"batch_id": 1, "symbols": symbols[:25]},
            {"batch_id": 2, "symbols": symbols[25:]},
        ],
    }
    plan_file, review_file = tmp_path / "plan.json", tmp_path / "review.json"
    plan_file.write_text(json.dumps(plan), encoding="utf-8")
    review_file.write_text(json.dumps(review), encoding="utf-8")

    def provider(symbol, *, start, end):
        dates = xcals.get_calendar("XNYS").sessions_window(
            AS_OF, -253,
        )
        return [
            PriceBar(
                date=s.date(),
                open=100.0 + i / 50.0,
                high=101.0 + i / 50.0,
                low=99.0 + i / 50.0,
                close=100.0 + i / 50.0,
                volume=100_000,
            )
            for i, s in enumerate(dates)
            if start <= s.date() < end
        ]

    return {
        "plan": plan,
        "review": review,
        "plan_path": plan_file,
        "review_path": review_file,
        "expected_plan_sha256": hashlib.sha256(
            plan_file.read_bytes()
        ).hexdigest(),
        "workspace": tmp_path / "research_batches",
        "as_of": AS_OF,
        "at": AT,
        "provider": provider,
        "pacer": RequestPacer(min_interval_seconds=0),
    }


def arguments(pilot):
    return {
        key: pilot[key]
        for key in (
            "plan_path", "review_path", "expected_plan_sha256",
            "workspace", "as_of", "at", "provider", "pacer",
        )
    }


def test_plan_matches_all_included_symbols_not_review_or_exclude(pilot):
    plan = validate_frozen_plan(
        plan_path=pilot["plan_path"],
        review_path=pilot["review_path"],
        expected_plan_sha256=pilot["expected_plan_sha256"],
    )
    assert len(plan.symbols) == 26
    assert len(plan.batches) == 2
    assert plan.batches[-1] == ("A25",)
    assert "REV" not in plan.symbols
    assert "EXC" not in plan.symbols


def test_preview_creates_no_workspace_and_no_network(pilot):
    kwargs = arguments(pilot)
    kwargs["provider"] = lambda *a, **k: pytest.fail("Network on dry run")
    result = run_one_full_universe_batch(batch_id=1, dry_run=True, **kwargs)
    assert result["result"] == "PREFLIGHT_ONLY_NO_WRITES"
    assert len(result["batch_symbols"]) == 25
    assert result["production_approved"] is False
    assert not pilot["workspace"].exists()


def test_real_batch_success_then_resume_skips_without_fetch(pilot):
    kwargs = arguments(pilot)
    first = run_one_full_universe_batch(
        batch_id=1, dry_run=False, confirm_research_network=True,
        **kwargs,
    )
    assert first["counts"] == {"SUCCESS": 25, "SKIPPED": 0, "FAILED": 0}
    assert first["workspace_progress"] == {
        "total": 26, "success_at_as_of": 25,
        "deferred_short_history": 0,
        "failure_or_in_progress": 0, "not_attempted": 1,
    }
    assert first["full_market_rank_available"] is False
    assert first["publication_enabled"] is False
    assert first["run_status"] == "BATCH_COMPLETE"
    assert Path(first["attempt_report"]).is_file()

    kwargs["provider"] = lambda *a, **k: pytest.fail(
        "Previously complete symbols must not request provider"
    )
    second = run_one_full_universe_batch(
        batch_id=1, dry_run=False, confirm_research_network=True,
        **kwargs,
    )
    assert second["counts"] == {"SUCCESS": 0, "SKIPPED": 25, "FAILED": 0}
    assert second["attempt_report"] != first["attempt_report"]
    assert Path(second["attempt_report"]).is_file()
    assert second["workspace_progress"]["success_at_as_of"] == 25


def test_provider_failure_is_retryable_in_same_workspace(pilot):
    kwargs = arguments(pilot)
    calls = []
    def broken(symbol, *, start, end):
        calls.append(symbol)
        raise TimeoutError("Offline simulated outage")
    kwargs["provider"] = broken
    first = run_one_full_universe_batch(
        batch_id=2, dry_run=False, confirm_research_network=True,
        **kwargs,
    )
    assert first["run_status"] == "HAS_FAILURES"
    assert first["counts"]["FAILED"] == 1
    assert not first["full_market_rank_available"]
    assert first["workspace_progress"]["failure_or_in_progress"] == 1
    assert calls == ["A25"] * 3

    kwargs["provider"] = pilot["provider"]
    second = run_one_full_universe_batch(
        batch_id=2, dry_run=False, confirm_research_network=True,
        **kwargs,
    )
    assert second["counts"]["SUCCESS"] == 1
    assert second["workspace_progress"]["success_at_as_of"] == 1


def test_unresolved_ticker_mapping_never_reaches_provider(pilot):
    plan, review = pilot["plan"], pilot["review"]
    plan["batches"][1]["symbols"] = ["AA.B"]
    review["rows"][25]["symbol"] = "AA.B"
    pilot["plan_path"].write_text(json.dumps(plan))
    pilot["review_path"].write_text(json.dumps(review))
    kwargs = arguments(pilot)
    kwargs["expected_plan_sha256"] = hashlib.sha256(
        pilot["plan_path"].read_bytes()
    ).hexdigest()
    kwargs["provider"] = lambda *a, **k: pytest.fail(
        "Unresolved official symbol sent to provider"
    )
    result = run_one_full_universe_batch(
        batch_id=2, dry_run=False, confirm_research_network=True,
        **kwargs,
    )
    assert result["counts"]["FAILED"] == 1
    assert result["results"][0]["error_category"] == "DATA_QUALITY_ERROR"
    assert "mapping unresolved" in result["results"][0]["reason"].lower()


def test_plan_mutation_and_bad_batch_id_fail_closed(pilot):
    kwargs = arguments(pilot)
    with pytest.raises(ValueError, match="batch ID"):
        run_one_full_universe_batch(
            batch_id=3, dry_run=True, **kwargs,
        )
    pilot["plan"]["batches"][0]["symbols"].reverse()
    pilot["plan_path"].write_text(json.dumps(pilot["plan"]))
    with pytest.raises(ValueError, match="SHA256 mismatch"):
        run_one_full_universe_batch(
            batch_id=1, dry_run=False, confirm_research_network=True,
            **kwargs,
        )
    assert not pilot["workspace"].exists()


def test_no_implicit_live_provider_and_no_early_session(pilot):
    kwargs = arguments(pilot)
    kwargs["provider"] = None
    with pytest.raises(ValueError, match="Explicit provider"):
        run_one_full_universe_batch(
            batch_id=1, dry_run=False, confirm_research_network=False,
            **kwargs,
        )
    with pytest.raises(ValueError, match="exceeds completed session"):
        run_one_full_universe_batch(
            batch_id=1, dry_run=True,
            at=datetime(2026, 12, 11, 20, 0, tzinfo=timezone.utc),
            **{k: v for k, v in kwargs.items() if k != "at"},
        )
    assert not pilot["workspace"].exists()


def test_reject_mismatched_review_before_any_writes(pilot):
    kwargs = arguments(pilot)
    pilot["review"]["rows"][0]["decision"] = "REVIEW_REQUIRED"
    pilot["review_path"].write_text(json.dumps(pilot["review"]))
    with pytest.raises(ValueError, match="Classification totals"):
        run_one_full_universe_batch(
            batch_id=1, dry_run=False, confirm_research_network=True,
            **kwargs,
        )
    assert not pilot["workspace"].exists()


def test_existing_workspace_rejects_review_change(pilot):
    kwargs = arguments(pilot)
    run_one_full_universe_batch(batch_id=1, dry_run=False,
                                confirm_research_network=True, **kwargs)
    # Changing a non-decision attribute changes the review SHA only.
    pilot["review"]["rows"][0]["name"] = "Changed source evidence"
    pilot["review_path"].write_text(json.dumps(pilot["review"]))
    with pytest.raises(ValueError, match="manifest"):
        run_one_full_universe_batch(batch_id=2, dry_run=False,
                                    confirm_research_network=True, **kwargs)


def test_locked_workspace_rejects_unapproved_database_symbol(pilot):
    kwargs = arguments(pilot)
    run_one_full_universe_batch(
        batch_id=1, dry_run=False, confirm_research_network=True,
        **kwargs,
    )
    db = pilot["workspace"] / "research_market_data.db"
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO daily_bars VALUES (?,?,?,?,?,?,?)",
            ("OUTSIDE", AS_OF.isoformat(), 1, 1, 1, 1, 100),
        )
    kwargs["provider"] = lambda *args, **options: pytest.fail(
        "Contaminated workspace must not contact data provider"
    )
    with pytest.raises(ValueError, match="out-of-plan bars"):
        run_one_full_universe_batch(
            batch_id=2, dry_run=False, confirm_research_network=True,
            **kwargs,
        )


def test_recent_contiguous_listing_is_deferred_not_ranked_and_resume_skips(pilot):
    """Like AADX: only 134 of required 253 sessions are available."""
    kwargs = arguments(pilot)
    original = kwargs["provider"]
    requested = []

    def shortened(symbol, *, start, end):
        requested.append(symbol)
        full = original(symbol, start=start, end=end)
        return full[-134:] if symbol == "A00" else full

    kwargs["provider"] = shortened
    first = run_one_full_universe_batch(
        batch_id=1, dry_run=False, confirm_research_network=True,
        **kwargs,
    )
    assert first["run_status"] == "BATCH_COVERAGE_LIMITED"
    assert first["counts"] == {"SUCCESS": 24, "SKIPPED": 0, "FAILED": 1}
    assert first["coverage_counts"] == {
        "SUCCESS": 24, "SKIPPED": 0, "DEFERRED_SHORT_HISTORY": 1,
        "FAILED": 0, "NOT_ATTEMPTED": 0,
    }
    assert first["workspace_progress"] == {
        "total": 26, "success_at_as_of": 24,
        "deferred_short_history": 1,
        "failure_or_in_progress": 0, "not_attempted": 1,
    }
    deferred = next(r for r in first["results"] if r["symbol"] == "A00")
    assert deferred["status"] == "DEFERRED_SHORT_HISTORY"
    assert deferred["eligibility"] == "DATA_INCOMPLETE"
    assert deferred["coverage"]["available_sessions"] == 134
    assert deferred["coverage"]["missing_for_momentum"] == 119
    assert deferred["coverage"]["ipo_verified"] is False
    assert first["full_market_rank_available"] is False
    assert len(requested) == 25

    # A second run on the same frozen as_of uses both SQLite checkpoints.
    kwargs["provider"] = lambda *args, **opts: pytest.fail(
        "Short coverage or stored successes must never re-request on resume"
    )
    second = run_one_full_universe_batch(
        batch_id=1, dry_run=False, confirm_research_network=True,
        **kwargs,
    )
    assert second["counts"] == {"SUCCESS": 0, "SKIPPED": 24, "FAILED": 0}
    assert second["coverage_counts"] == {
        "SUCCESS": 0, "SKIPPED": 24, "DEFERRED_SHORT_HISTORY": 1,
        "FAILED": 0, "NOT_ATTEMPTED": 0,
    }
    assert second["run_status"] == "BATCH_COVERAGE_LIMITED"
    assert Path(first["attempt_report"]).is_file()
    assert Path(second["attempt_report"]).is_file()


def test_internal_missing_session_is_failure_not_short_history(pilot):
    """A one-day gap is not evidence of a newly listed company."""
    kwargs = arguments(pilot)
    original = kwargs["provider"]

    def internal_gap(symbol, *, start, end):
        rows = original(symbol, start=start, end=end)
        if symbol == "A00":
            del rows[30]
        return rows

    kwargs["provider"] = internal_gap
    result = run_one_full_universe_batch(
        batch_id=1, dry_run=False, confirm_research_network=True,
        **kwargs,
    )
    assert result["run_status"] == "HAS_FAILURES"
    assert result["coverage_counts"]["FAILED"] == 1
    assert result["coverage_counts"]["DEFERRED_SHORT_HISTORY"] == 0
    assert result["workspace_progress"]["deferred_short_history"] == 0
    assert result["workspace_progress"]["failure_or_in_progress"] == 1
    failed = next(item for item in result["results"] if item["symbol"] == "A00")
    assert failed["status"] == "FAILED"
    assert failed["error_category"] == "DATA_QUALITY_ERROR"
    assert failed["coverage"] is None


def test_agm_class_a_explicit_provider_alias_retains_official_sqlite_identity(pilot):
    """NYSE AGM.A maps to Yahoo AGM-A; it is NOT NYSE AGM Class C."""
    plan, review = pilot["plan"], pilot["review"]
    plan["batches"][1]["symbols"] = ["AGM.A"]
    review["rows"][25]["symbol"] = "AGM.A"
    review["rows"][25]["mic"] = "XNYS"
    pilot["plan_path"].write_text(json.dumps(plan), encoding="utf-8")
    pilot["review_path"].write_text(json.dumps(review), encoding="utf-8")
    args = arguments(pilot)
    args["expected_plan_sha256"] = hashlib.sha256(
        pilot["plan_path"].read_bytes()
    ).hexdigest()

    calls = []
    base = pilot["provider"]

    def provider(symbol, *, start, end):
        calls.append(symbol)
        if symbol != "AGM-A":
            raise AssertionError("Provider must receive AGM-A Class A symbol")
        return base(symbol, start=start, end=end)

    args["provider"] = provider
    preview = run_one_full_universe_batch(
        batch_id=2, dry_run=True, **args
    )
    assert preview["provider_mapping_unresolved"] == []
    assert preview["explicit_provider_aliases"][0]["official_symbol"] == "AGM.A"
    assert preview["explicit_provider_aliases"][0]["provider_symbol"] == "AGM-A"
    assert preview["explicit_provider_aliases"][0]["mic"] == "XNYS"
    assert not pilot["workspace"].exists()

    first = run_one_full_universe_batch(
        batch_id=2, dry_run=False, confirm_research_network=True, **args
    )
    assert first["counts"] == {"SUCCESS": 1, "SKIPPED": 0, "FAILED": 0}
    assert first["run_status"] == "BATCH_COMPLETE"
    assert first["explicit_provider_aliases"] == preview["explicit_provider_aliases"]
    assert calls == ["AGM-A"]
    db = pilot["workspace"] / "research_market_data.db"
    with sqlite3.connect(db) as conn:
        assert conn.execute(
            "SELECT symbol FROM download_status"
        ).fetchall() == [("AGM.A",)]
        assert conn.execute(
            "SELECT COUNT(*) FROM daily_bars WHERE symbol='AGM.A'"
        ).fetchone()[0] == 253
        assert conn.execute(
            "SELECT COUNT(*) FROM daily_bars WHERE symbol='AGM-A'"
        ).fetchone()[0] == 0

    args["provider"] = lambda *a, **k: pytest.fail(
        "Previously complete Class A data must not be re-fetched"
    )
    second = run_one_full_universe_batch(
        batch_id=2, dry_run=False, confirm_research_network=True, **args
    )
    assert second["counts"] == {"SUCCESS": 0, "SKIPPED": 1, "FAILED": 0}
    assert second["run_status"] == "BATCH_COMPLETE"


def test_agm_class_a_alias_requires_nyse_official_listing(pilot):
    """Proven alias is not accepted for an unrelated venue or fake roster."""
    plan, review = pilot["plan"], pilot["review"]
    plan["batches"][1]["symbols"] = ["AGM.A"]
    review["rows"][25]["symbol"] = "AGM.A"
    # fixture defaults to XNAS; verified class A security is XNYS.
    pilot["plan_path"].write_text(json.dumps(plan), encoding="utf-8")
    pilot["review_path"].write_text(json.dumps(review), encoding="utf-8")
    args = arguments(pilot)
    args["expected_plan_sha256"] = hashlib.sha256(
        pilot["plan_path"].read_bytes()
    ).hexdigest()
    with pytest.raises(ValueError, match="Official exchange"):
        run_one_full_universe_batch(
            batch_id=2, dry_run=True, **args
        )
    assert not pilot["workspace"].exists()


def test_ako_distinct_nyse_ads_classes_both_ingest_with_official_identity(pilot):
    """AKO.A and AKO.B must never use each other's NYSE ADS history."""
    plan, review = pilot["plan"], pilot["review"]
    plan["batches"][1]["symbols"] = ["AKO.A", "AKO.B"]
    plan["candidate_count"] = 27
    plan["total_official_records"] = 29
    plan["decision_counts"]["INCLUDE"] = 27

    review["rows"][25].update(symbol="AKO.A", mic="XNYS")
    review["rows"].insert(
        26,
        {"symbol": "AKO.B", "mic": "XNYS",
         "decision": "INCLUDE", "production_eligible": False,
         "reason": "OFFLINE_TEST"},
    )
    review["total"] = 29
    review["counts"]["INCLUDE"] = 27
    pilot["plan_path"].write_text(json.dumps(plan))
    pilot["review_path"].write_text(json.dumps(review))
    args = arguments(pilot)
    args["expected_plan_sha256"] = hashlib.sha256(
        pilot["plan_path"].read_bytes()
    ).hexdigest()
    calls = []

    def provider(symbol, *, start, end):
        calls.append(symbol)
        assert symbol in {"AKO-A", "AKO-B"}
        return pilot["provider"](symbol, start=start, end=end)

    args["provider"] = provider
    preview = run_one_full_universe_batch(
        batch_id=2, dry_run=True, **args,
    )
    assert preview["provider_mapping_unresolved"] == []
    assert {
        (r["official_symbol"], r["provider_symbol"], r["mic"])
        for r in preview["explicit_provider_aliases"]
    } == {
        ("AKO.A", "AKO-A", "XNYS"),
        ("AKO.B", "AKO-B", "XNYS"),
    }
    assert not pilot["workspace"].exists()
    first = run_one_full_universe_batch(
        batch_id=2, dry_run=False, confirm_research_network=True,
        **args,
    )
    assert first["counts"] == {"SUCCESS": 2, "SKIPPED": 0, "FAILED": 0}
    assert first["run_status"] == "BATCH_COMPLETE"
    assert calls == ["AKO-A", "AKO-B"]
    assert first["production_approved"] is False
    assert first["full_market_rank_available"] is False
    db = pilot["workspace"] / "research_market_data.db"
    with sqlite3.connect(db) as conn:
        assert conn.execute(
            "SELECT symbol,status FROM download_status ORDER BY symbol"
        ).fetchall() == [
            ("AKO.A", "SUCCESS"),
            ("AKO.B", "SUCCESS"),
        ]
        for symbol in ("AKO.A", "AKO.B"):
            assert conn.execute(
                "SELECT COUNT(*) FROM daily_bars WHERE symbol=?",
                (symbol,),
            ).fetchone()[0] == 253
        assert conn.execute(
            "SELECT COUNT(*) FROM daily_bars "
            "WHERE symbol IN ('AKO-A','AKO-B')"
        ).fetchone()[0] == 0
    args["provider"] = lambda *a, **kw: pytest.fail(
        "Stored NYSE ADS histories must be skipped"
    )
    resumed = run_one_full_universe_batch(
        batch_id=2, dry_run=False, confirm_research_network=True,
        **args,
    )
    assert resumed["counts"] == {"SUCCESS": 0, "SKIPPED": 2, "FAILED": 0}


@pytest.mark.parametrize("symbol", ("AKO.A", "AKO.B"))
def test_ako_alias_disallows_wrong_official_exchange(pilot, symbol):
    plan, review = pilot["plan"], pilot["review"]
    plan["batches"][1]["symbols"] = [symbol]
    review["rows"][25]["symbol"] = symbol
    # XNAS is deliberately wrong: these are XNYS ADS classes.
    pilot["plan_path"].write_text(json.dumps(plan))
    pilot["review_path"].write_text(json.dumps(review))
    args = arguments(pilot)
    args["expected_plan_sha256"] = hashlib.sha256(
        pilot["plan_path"].read_bytes()
    ).hexdigest()
    with pytest.raises(ValueError, match="Official exchange"):
        run_one_full_universe_batch(
            batch_id=2, dry_run=True, **args,
        )
    assert not pilot["workspace"].exists()
