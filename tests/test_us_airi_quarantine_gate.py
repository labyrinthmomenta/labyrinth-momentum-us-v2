"""A6c.59: explicit AIRI quarantine cannot conceal missing Yahoo OHLC."""
import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from src.data.providers.request_pacer import RequestPacer
from src.research.us_airi_gap_diagnostic import diagnose
from src.research.us_airi_quarantine_gate import quarantine
from tests.test_us_airi_gap_diagnostic import scenario as basic_scenario
from tests.test_us_airi_gap_diagnostic import args as diagnostic_args


@pytest.fixture
def case(basic_scenario):
    s = basic_scenario
    plan = json.loads(s["plan_path"].read_text())
    # All six batch status rows must be present; AIRI remains FAILED.
    with sqlite3.connect(s["db"]) as conn:
        conn.executemany(
            "INSERT INTO download_status VALUES (?,?,?)",
            (
                (symbol, "SUCCESS", None)
                for chunk in plan["batches"] for symbol in chunk["symbols"]
                if symbol != "AIRI"
            ),
        )
    diagnose(
        **diagnostic_args(s),
        confirm_research_network=True,
        pacer=RequestPacer(min_interval_seconds=0),
        history=lambda symbol, *, start, end, keepna: (
            s["frame"](include_gap=True, missing=True)
            if keepna else s["frame"]()
        ),
    )
    return {
        **s,
        "diagnostic_path": s["output_dir"] / "airi_gap_audit.json",
        "quarantine_dir": s["output_dir"].parent / "airi_quarantine",
    }


def kwargs(case):
    return {
        "plan_path": case["plan_path"],
        "review_path": case["review_path"],
        "expected_plan_sha256": case["expected_plan_sha256"],
        "workspace": case["workspace"],
        "diagnostic_path": case["diagnostic_path"],
        "output_dir": case["quarantine_dir"],
    }


def test_default_read_only_preview_has_no_changes(case):
    db_before = case["db"].read_bytes()
    report = quarantine(**kwargs(case))
    assert report["result"] == "PREFLIGHT_ONLY_NO_WRITES_NO_NETWORK"
    assert report["raw_ingestion_status"] == "FAILED"
    assert report["quarantined_symbols"] == ["AIRI"]
    assert report["classification"] == "DATA_INCOMPLETE_NOT_RANKABLE"
    assert report["production_approved"] is False
    assert report["full_market_rank_available"] is False
    assert not case["quarantine_dir"].exists()
    assert case["db"].read_bytes() == db_before


def test_record_creates_single_immutable_receipt_outside_workspace(case):
    sha_before = hashlib.sha256(case["db"].read_bytes()).hexdigest()
    r = quarantine(**kwargs(case), record_quarantine=True)
    assert r["result"] == "MANUAL_RESEARCH_QUARANTINE_RECORDED"
    assert r["research_db_sha256_at_quarantine"] == sha_before
    assert r["market_bars_created"] == 0
    assert r["ranked_symbols_added"] == 0
    assert r["requires_manual_future_reconciliation"] is True
    path = case["quarantine_dir"] / "airi_research_quarantine.json"
    assert path.is_file()
    assert json.loads(path.read_text()) == r
    assert hashlib.sha256(case["db"].read_bytes()).hexdigest() == sha_before
    with sqlite3.connect(case["db"]) as conn:
        assert conn.execute(
            "SELECT status FROM download_status WHERE symbol='AIRI'"
        ).fetchone()[0] == "FAILED"
    with pytest.raises(FileExistsError):
        quarantine(**kwargs(case), record_quarantine=True)


def test_tampered_yahoo_observation_fails_closed(case):
    report = json.loads(case["diagnostic_path"].read_text())
    report["observations"][2]["gap_day_valid_ohlcv"] = True
    case["diagnostic_path"].write_text(json.dumps(report))
    with pytest.raises(ValueError, match="Yahoo observations"):
        quarantine(**kwargs(case))
    assert not case["quarantine_dir"].exists()


def test_missing_keepna_nan_gap_fails_closed(case):
    report = json.loads(case["diagnostic_path"].read_text())
    report["observations"][2]["window"] = []
    case["diagnostic_path"].write_text(json.dumps(report))
    with pytest.raises(ValueError, match="no longer proven"):
        quarantine(**kwargs(case))


def test_db_change_after_diagnostic_fails_closed(case):
    with sqlite3.connect(case["db"]) as conn:
        conn.execute(
            "INSERT INTO daily_bars VALUES (?,?,?,?,?,?,?)",
            ("AIRI", "2026-11-19", 2.51, 2.51, 2.23, 2.27, 48320),
        )
    with pytest.raises(ValueError, match="independent diagnostic"):
        quarantine(**kwargs(case))
    assert not case["quarantine_dir"].exists()


def test_other_unresolved_failure_stops_the_quarantine_gate(case):
    with sqlite3.connect(case["db"]) as conn:
        conn.execute(
            "UPDATE download_status SET status='FAILED',"
            "error_category='DATA_QUALITY_ERROR' WHERE symbol='A000'"
        )
    # A *fresh* diagnostic must be present for the changed DB.
    # The underlying diagnostic is hash-pinned to the earlier database.
    # Do not silently replace it after another symbol becomes a failure.
    with pytest.raises(ValueError, match="independent diagnostic"):
        quarantine(**kwargs(case))
    assert not case["quarantine_dir"].exists()


def test_plan_and_review_must_remain_frozen(case):
    case["plan_path"].write_text(case["plan_path"].read_text() + "\n")
    with pytest.raises(ValueError, match="SHA256 mismatch"):
        quarantine(**kwargs(case))


def test_quarantine_output_cannot_be_inside_market_workspace(case):
    options = kwargs(case)
    options["output_dir"] = case["workspace"] / "quarantine"
    with pytest.raises(ValueError, match="separate"):
        quarantine(**options)
    assert not options["output_dir"].exists()


def test_missing_original_failure_evidence_fails_closed(case):
    path = case["workspace"] / "attempts/batch_006_attempt_001.json"
    receipt = json.loads(path.read_text())
    receipt["results"][0]["reason"] = "Not a missing session"
    path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="original failure"):
        quarantine(**kwargs(case))


def test_unapproved_exchange_symbol_fails_closed(case):
    review = json.loads(case["review_path"].read_text())
    next(row for row in review["rows"] if row["symbol"] == "AIRI")["mic"] = "XNAS"
    case["review_path"].write_text(json.dumps(review))
    with pytest.raises(ValueError, match="XASE AIRI"):
        quarantine(**kwargs(case))
