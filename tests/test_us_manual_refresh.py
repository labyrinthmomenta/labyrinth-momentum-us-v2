"""A6c.50 isolated manual research-refresh regression tests (no network)."""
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
from src.research.us_manual_refresh import (
    _safety_preflight,
    run_manual_research_refresh,
)


AS_OF = date(2026, 11, 3)
READY = datetime(2026, 11, 3, 23, 30, tzinfo=timezone.utc)
SYMBOLS = json.loads(
    Path("config/us_pilot_manifest.json").read_text()
)["symbols"]


def sample_bars(index):
    sessions = xcals.get_calendar("XNYS").sessions_window(AS_OF, -254)
    base = 3.0 if index >= 19 else 50.0 + index
    return [
        PriceBar(
            date=s.date(),
            open=base * (1 + 0.0005 * i),
            high=base * (1 + 0.0005 * i) * 1.01,
            low=base * (1 + 0.0005 * i) * 0.99,
            close=base * (1 + 0.0005 * i),
            volume=100_000.0 if index >= 19 else 200_000.0,
        )
        for i, s in enumerate(sessions)
    ]


@pytest.fixture
def pilot(tmp_path):
    full = {symbol: sample_bars(i) for i, symbol in enumerate(SYMBOLS)}
    source = tmp_path / "source_market_data.db"
    with sqlite3.connect(source) as conn:
        conn.executescript(
            "CREATE TABLE daily_bars ("
            "symbol TEXT, session_date TEXT, open REAL, high REAL, "
            "low REAL, close REAL, volume REAL, "
            "PRIMARY KEY(symbol, session_date));"
            "CREATE TABLE download_status ("
            "symbol TEXT PRIMARY KEY, last_attempt_utc TEXT, "
            "last_success_utc TEXT, last_session TEXT, status TEXT, "
            "error_message TEXT, error_category TEXT);"
        )
        conn.executemany(
            "INSERT INTO daily_bars VALUES (?,?,?,?,?,?,?)",
            [
                (symbol, bar.date.isoformat(), bar.open,
                 bar.high, bar.low, bar.close, bar.volume)
                for symbol in SYMBOLS
                for bar in full[symbol][:-1]
            ],
        )
    digest = hashlib.sha256(source.read_bytes()).hexdigest()

    sources = [
        {"source": source_name, "sha256": "a" * 64,
         "created_at": "2026-10-14T08:31:00-04:00"}
        for source_name in ("nasdaqlisted", "otherlisted")
    ]
    rows = []
    for i, symbol in enumerate(SYMBOLS):
        decision = (
            "INCLUDE" if i < 17 else
            "REVIEW_REQUIRED" if i == 17 else
            "EXCLUDE" if i == 18 else "INCLUDE"
        )
        rows.append({
            "symbol": symbol, "mic": "XNAS",
            "decision": decision, "reason": "OFFLINE_TEST",
            "production_eligible": False,
        })
    counts = dict(Counter(row["decision"] for row in rows))
    review = {
        "status": "REVIEW_ONLY",
        "production_eligible": False,
        "total": 25, "policy_version": "offline-test",
        "counts": counts, "sources": sources, "rows": rows,
    }
    audit = {
        "production_eligible": False,
        "total": 25, "policy_version": "offline-test",
        "counts": counts, "sources": sources,
    }
    review_path = tmp_path / "review.json"
    audit_path = tmp_path / "audit.json"
    review_path.write_text(json.dumps(review))
    audit_path.write_text(json.dumps(audit))
    return {
        "source_db": source,
        "expected_sha256": digest,
        "run_dir": tmp_path / "fresh_research",
        "as_of": AS_OF,
        "review_path": review_path,
        "confirm_research_network": True,
        "at": READY,
        "audit_path": audit_path,
        "full": full,
    }


def make_provider(pilot, *, missing_latest=None):
    def provider(symbol, *, start, end):
        bars = [
            bar for bar in pilot["full"][symbol]
            if start <= bar.date < end
        ]
        if symbol == missing_latest:
            return bars[:-1]
        return bars
    return provider


def run(pilot, **changes):
    args = {key: value for key, value in pilot.items() if key != "full"}
    args["provider"] = make_provider(pilot)
    args["pacer"] = RequestPacer(min_interval_seconds=0)
    args.update(changes)
    return run_manual_research_refresh(**args)


def test_offline_manual_research_refresh_25_symbols_and_original_immutable(pilot):
    original_bytes = pilot["source_db"].read_bytes()
    status = run(pilot)
    assert status["result"] == "COMPLETE_RESEARCH_ONLY"
    assert status["counts"] == {"SUCCESS": 25, "SKIPPED": 0, "FAILED": 0}
    assert status["ranked"] == 17
    assert status["production_approved"] is False
    assert status["publication_enabled"] is False
    assert status["authority_advanced"] is False
    assert pilot["source_db"].read_bytes() == original_bytes

    report = json.loads(
        (pilot["run_dir"] / "ranking/research.json").read_text()
    )
    assert report["summary"]["ranked"] == 17
    assert len(report["all_symbols"]) == 25
    assert report["as_of"] == AS_OF.isoformat()
    assert report["production_approved"] is False
    assert report["source_provenance"]["frozen_official_directory"] is True
    assert "T" not in {r["symbol"] for r in report["ranked"]}
    assert "NOK" not in {r["symbol"] for r in report["ranked"]}

    with sqlite3.connect(pilot["run_dir"] / "research_market_data.db") as db:
        assert db.execute(
            "SELECT COUNT(*) FROM daily_bars"
        ).fetchone() == (25 * 254,)


def test_partial_provider_history_has_no_new_ranking(pilot):
    original_digest = hashlib.sha256(pilot["source_db"].read_bytes()).hexdigest()
    status = run(
        pilot,
        provider=make_provider(pilot, missing_latest=SYMBOLS[0]),
    )
    assert status["result"] == "INCOMPLETE_NO_RANKING"
    assert status["counts"]["FAILED"] == 1
    assert status["counts"]["SUCCESS"] == 24
    assert not (pilot["run_dir"] / "ranking").exists()
    assert (pilot["run_dir"] / "ingestion.json").exists()
    assert hashlib.sha256(
        pilot["source_db"].read_bytes()
    ).hexdigest() == original_digest


def test_explicit_opt_in_required_before_any_provider_call(pilot):
    called = []
    def provider(*args, **kwargs):
        called.append(1)
        return []

    with pytest.raises(ValueError, match="confirm-research-network"):
        run(pilot, confirm_research_network=False, provider=provider)
    assert not called
    assert not pilot["run_dir"].exists()


def test_existing_output_and_wrong_hash_fail_before_network(pilot):
    calls = []
    def provider(*args, **kwargs):
        calls.append(1)
        return []

    with pytest.raises(ValueError, match="SHA256"):
        run(pilot, expected_sha256="0" * 64, provider=provider)
    assert not pilot["run_dir"].exists()

    pilot["run_dir"].mkdir()
    with pytest.raises(FileExistsError):
        run(pilot, provider=provider)
    assert not calls


def test_latest_session_and_weekend_clock(pilot):
    with pytest.raises(ValueError, match="not the latest eligible"):
        run(
            pilot,
            at=datetime(2026, 11, 3, 20, 30, tzinfo=timezone.utc),
        )
    assert not pilot["run_dir"].exists()

    # Saturday midday UTC: Friday's completed session is eligible.
    _safety_preflight(
        source_db=pilot["source_db"],
        expected_sha256=pilot["expected_sha256"],
        run_dir=pilot["run_dir"],
        as_of=date(2026, 12, 11),
        at=datetime(2026, 12, 12, 12, 33, tzinfo=timezone.utc),
        config_path=Path("config/us.json"),
        operations_path=Path("config/us_daily_operations.json"),
    )


def test_production_configuration_change_rejected(pilot, tmp_path):
    unsafe = json.loads(Path("config/us.json").read_text())
    unsafe["publication_enabled"] = True
    path = tmp_path / "unsafe_config.json"
    path.write_text(json.dumps(unsafe))

    with pytest.raises(ValueError, match="isolation policy"):
        run(pilot, config_path=path)
    assert not pilot["run_dir"].exists()
