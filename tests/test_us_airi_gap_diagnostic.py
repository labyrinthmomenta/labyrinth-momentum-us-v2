"""A6c.58: AIRI gap diagnostic must never repair bars or touch market DB."""
from collections import Counter
from datetime import date
import hashlib
import json
from pathlib import Path
import sqlite3

import pandas as pd
import pytest

from src.research.us_airi_gap_diagnostic import (
    GAP_DATE,
    diagnose,
    summarize_frame,
)
from src.research.us_full_universe_batches import (
    _workspace_record,
    validate_frozen_plan,
)


@pytest.fixture
def scenario(tmp_path):
    symbols = [f"A{i:03}" for i in range(149)] + ["AIRI"]
    sources = [
        {
            "source": name,
            "sha256": "a" * 64,
            "created_at": "2026-12-11T18:01:00-05:00",
            "retrieved_at": "2026-12-12T13:03:24+00:00",
        }
        for name in ("nasdaqlisted", "otherlisted")
    ]
    review = {
        "status": "REVIEW_ONLY",
        "policy_version": "common-stock-directory-review-v2",
        "production_eligible": False,
        "total": 150,
        "counts": {"INCLUDE": 150},
        "sources": sources,
        "rows": [
            {
                "symbol": sym,
                "mic": "XASE" if sym == "AIRI" else "XNAS",
                "decision": "INCLUDE",
                "production_eligible": False,
            }
            for sym in symbols
        ],
    }
    plan = {
        "schema_version": 1,
        "market": "US",
        "mode": "RESEARCH_PLANNING_ONLY",
        "production_approved": False,
        "universe_point_in_time_verified": False,
        "as_of_source_date_minimum": "2026-12-11",
        "policy_version": "common-stock-directory-review-v2",
        "official_sources": sources,
        "total_official_records": 150,
        "decision_counts": {"INCLUDE": 150},
        "candidate_count": 150,
        "batch_size": 25,
        "batch_count": 6,
        "batches": [
            {"batch_id": i + 1, "symbols": symbols[i*25:(i+1)*25]}
            for i in range(6)
        ],
    }
    plan_path = tmp_path / "plan.json"
    review_path = tmp_path / "review.json"
    plan_path.write_text(json.dumps(plan))
    review_path.write_text(json.dumps(review))
    sha = hashlib.sha256(plan_path.read_bytes()).hexdigest()
    frozen = validate_frozen_plan(
        plan_path=plan_path,
        review_path=review_path,
        expected_plan_sha256=sha,
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "workspace.json").write_text(json.dumps(
        _workspace_record(frozen, date(2026, 12, 11))
    ))
    (workspace / "attempts").mkdir()
    (workspace / "attempts" / "batch_006_attempt_001.json").write_text(
        json.dumps({
            "as_of": "2026-12-11", "batch_id": 6,
            "plan_sha256": sha,
            "production_approved": False,
            "publication_enabled": False,
            "results": [{
                "symbol": "AIRI", "status": "FAILED",
                "error_category": "DATA_QUALITY_ERROR",
                "reason": "Missing 1 required sessions; first missing: 2026-11-19",
            }],
        })
    )
    db = workspace / "research_market_data.db"
    with sqlite3.connect(db) as conn:
        conn.executescript(
            "CREATE TABLE daily_bars ("
            "symbol TEXT, session_date TEXT, open REAL,"
            "high REAL, low REAL, close REAL, volume REAL);"
            "CREATE TABLE download_status ("
            "symbol TEXT, status TEXT, error_category TEXT);"
        )
        conn.execute(
            "INSERT INTO download_status VALUES (?,?,?)",
            ("AIRI", "FAILED", "DATA_QUALITY_ERROR"),
        )

    def frame(include_gap=False, missing=False):
        dates = ["2026-11-17", "2026-11-18",
                 "2026-11-20", "2026-11-23"]
        if include_gap:
            dates.insert(2, "2026-11-19")
        return pd.DataFrame({
            "Open": [2.5] * len(dates),
            "High": [2.6] * len(dates),
            "Low": [2.2] * len(dates),
            "Close": [2.27] * len(dates),
            "Adj Close": [2.27] * len(dates),
            "Volume": [48000] * len(dates),
            "Stock Splits": [0] * len(dates),
            "Dividends": [0] * len(dates),
        }, index=pd.DatetimeIndex(dates, name="Date")).pipe(
            lambda data: _blank_gap(data) if missing else data
        )

    return {
        "plan_path": plan_path,
        "review_path": review_path,
        "expected_plan_sha256": sha,
        "workspace": workspace,
        "output_dir": tmp_path / "audit",
        "db": db,
        "frame": frame,
    }


def _blank_gap(data):
    data.loc["2026-11-19", ["Open","High","Low","Close","Adj Close","Volume"]] = float("nan")
    return data


def args(scenario):
    return {
        key: scenario[key]
        for key in (
            "workspace", "plan_path", "review_path",
            "expected_plan_sha256", "output_dir",
        )
    }


def test_preview_is_read_only_without_network(scenario):
    calls = []
    result = diagnose(
        **args(scenario),
        history=lambda *a, **kw: calls.append(1),
    )
    assert result["result"] == "PREFLIGHT_ONLY_NO_NETWORK_NO_WRITES"
    assert result["planned_queries"] == 3
    assert not scenario["output_dir"].exists()
    assert calls == []


def test_three_queries_yahoo_gap_persists_and_sqlite_unchanged(scenario):
    orig_sha = hashlib.sha256(scenario["db"].read_bytes()).hexdigest()
    calls = []

    def history(symbol, *, start, end, keepna):
        calls.append((symbol, start, end, keepna))
        if keepna:
            return scenario["frame"](include_gap=True, missing=True)
        return scenario["frame"]()

    r = diagnose(
        **args(scenario),
        confirm_research_network=True,
        history=history,
    )
    assert r["result"] == "DIAGNOSTIC_RECORDED_NO_MARKET_DB_WRITES"
    assert r["observation"] == "YAHOO_GAP_PERSISTS_OR_UNUSABLE"
    assert len(r["observations"]) == len(calls) == 3
    assert all(call[0] == "AIRI" for call in calls)
    assert [call[-1] for call in calls] == [False, False, True]
    assert [o["gap_day_present"] for o in r["observations"]] == [False, False, True]
    assert not any(o["gap_day_valid_ohlcv"] for o in r["observations"])
    assert hashlib.sha256(scenario["db"].read_bytes()).hexdigest() == orig_sha
    assert (scenario["output_dir"] / "airi_gap_audit.json").is_file()
    assert json.loads(
        (scenario["output_dir"] / "airi_gap_audit.json").read_text()
    )["production_approved"] is False

    with pytest.raises(FileExistsError):
        diagnose(**args(scenario), confirm_research_network=True,
                 history=lambda *a, **kw: pytest.fail("No overwrite"))


def test_new_history_does_not_implicitly_fix_our_ingestion(scenario):
    original = scenario["db"].read_bytes()
    r = diagnose(
        **args(scenario),
        confirm_research_network=True,
        history=lambda *a, **kw: scenario["frame"](include_gap=True),
    )
    assert r["observation"] == (
        "YAHOO_GAP_RECOVERED_REQUIRES_INDEPENDENT_ACTION_RECONCILIATION"
    )
    assert r["automatic_bar_repair"] is False
    assert scenario["db"].read_bytes() == original
    with sqlite3.connect(scenario["db"]) as conn:
        assert conn.execute("SELECT COUNT(*) FROM daily_bars").fetchone()[0] == 0


def test_nan_gap_is_not_valid_ohlcv(scenario):
    frame = scenario["frame"](include_gap=True, missing=True)
    data = summarize_frame(frame, keepna=True, scope="FAKE")
    assert data["gap_day_present"] is True
    assert data["gap_day_valid_ohlcv"] is False
    assert any(
        r["date"] == GAP_DATE.isoformat() and r["Close"] is None
        for r in data["window"]
    )


def test_missing_explicit_network_provider_fails_closed(scenario):
    with pytest.raises(ValueError, match="Explicit diagnostic"):
        diagnose(**args(scenario), confirm_research_network=True)
    assert not scenario["output_dir"].exists()


def test_wrong_original_failure_never_triggers_network(scenario):
    receipt = scenario["workspace"] / "attempts/batch_006_attempt_001.json"
    data = json.loads(receipt.read_text())
    data["results"][0]["reason"] = "Different error"
    receipt.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Expected AIRI"):
        diagnose(
            **args(scenario),
            confirm_research_network=True,
            history=lambda *a, **kw: pytest.fail("No network after bad receipt"),
        )
    assert not scenario["output_dir"].exists()


def test_database_must_still_contain_failed_airi(scenario):
    with sqlite3.connect(scenario["db"]) as conn:
        conn.execute("UPDATE download_status SET status='SUCCESS'")
    with pytest.raises(ValueError, match="no longer an unresolved"):
        diagnose(**args(scenario))
    assert not scenario["output_dir"].exists()


def test_research_plan_hash_is_immutable(scenario):
    scenario["plan_path"].write_text(
        scenario["plan_path"].read_text() + "\n"
    )
    with pytest.raises(ValueError, match="SHA256 mismatch"):
        diagnose(**args(scenario))
    assert not scenario["output_dir"].exists()


def test_active_database_sidecar_is_rejected(scenario):
    sidecar = Path(str(scenario["db"]) + "-wal")
    sidecar.write_bytes(b"active")
    with pytest.raises(ValueError, match="sidecars"):
        diagnose(**args(scenario))
    assert not scenario["output_dir"].exists()
