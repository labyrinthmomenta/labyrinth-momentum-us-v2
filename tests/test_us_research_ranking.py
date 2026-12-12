"""A6c.49 read-only research reporting contract tests."""
from collections import Counter
from datetime import date, datetime, timezone
import csv
import json
from pathlib import Path
import sqlite3

import exchange_calendars as xcals
import pytest

from src.calculation.engine import PriceBar
from src.research.us_daily_ranking import (
    build_research_report,
    export_report,
    load_pinned_sources,
    main,
)


AS_OF = date(2026, 11, 2)
MANIFEST = Path("config/us_pilot_manifest.json")
SYMBOLS = json.loads(MANIFEST.read_text())["symbols"]


def make_bars(*, base=100.0, daily=0.001, volume=200_000.0):
    sessions = xcals.get_calendar("XNYS").sessions_window(AS_OF, -253)
    return [
        PriceBar(
            date=s.date(),
            open=base * (1 + daily) ** i,
            high=base * (1 + daily) ** i * 1.01,
            low=base * (1 + daily) ** i * 0.99,
            close=base * (1 + daily) ** i,
            volume=volume,
        )
        for i, s in enumerate(sessions)
    ]


def pilot_rows():
    return [
        {
            "symbol": symbol,
            "mic": "XNAS",
            "decision": (
                "INCLUDE" if i < 17
                else "REVIEW_REQUIRED" if i == 17
                else "EXCLUDE" if i == 18
                else "INCLUDE"
            ),
            "reason": "TEST_EVIDENCE",
            "production_eligible": False,
        }
        for i, symbol in enumerate(SYMBOLS)
    ]


def pilot_bars():
    data = {}
    for i, symbol in enumerate(SYMBOLS):
        data[symbol] = make_bars(
            base=3.0 if i >= 19 else 100.0,
            daily=0.001 + i / 100_000,
            volume=100_000 if i >= 19 else 200_000,
        )
    return data


def test_research_ranking_separates_official_and_liquidity_gates():
    history = pilot_bars()
    report = build_research_report(
        as_of=AS_OF,
        symbols=SYMBOLS,
        official_rows=pilot_rows(),
        load_bars=history.__getitem__,
        generated_at=datetime(2026, 11, 3, tzinfo=timezone.utc),
    )

    assert report["summary"]["pilot_symbols"] == 25
    assert report["summary"]["ranked"] == 17
    assert report["summary"]["not_ranked"] == 8
    assert len(report["all_symbols"]) == 25
    assert report["production_approved"] is False
    assert report["trading_signals"] is False
    assert report["universe_point_in_time_verified"] is False
    assert report["fip_role"] == "DISPLAY_ONLY"
    assert report["fip_threshold"] is None
    by_gate = {
        (c["liquidity_status"], c["official_decision"]): c["count"]
        for c in report["summary"]["by_gate"]
    }
    assert by_gate[("PASS", "INCLUDE")] == 17
    assert by_gate[("PASS", "REVIEW_REQUIRED")] == 1
    assert by_gate[("PASS", "EXCLUDE")] == 1
    assert by_gate[("FILTER_FAIL", "INCLUDE")] == 6
    ranks = report["ranked"]
    assert [r["rank"] for r in ranks] == list(range(1, 18))
    assert all(r["fip_12_1"] is not None for r in ranks)
    assert all(r["momentum_21"] is not None for r in ranks)
    assert all(r["official_decision"] == "INCLUDE" for r in ranks)
    assert all(r["liquidity_status"] == "PASS" for r in ranks)
    assert [r["momentum_12_1"] for r in ranks] == sorted(
        [r["momentum_12_1"] for r in ranks], reverse=True,
    )


def test_missing_middle_session_does_not_compress_return_window():
    history = pilot_bars()
    del history[SYMBOLS[0]][90]
    report = build_research_report(
        as_of=AS_OF, symbols=SYMBOLS,
        official_rows=pilot_rows(), load_bars=history.__getitem__,
    )
    first = next(r for r in report["all_symbols"] if r["symbol"] == SYMBOLS[0])
    assert first["liquidity_status"] == "DATA_INCOMPLETE"
    assert first["rank"] is None
    assert first["momentum_12_1"] is None
    assert report["summary"]["ranked"] == 16


def test_ties_resolve_by_symbol_not_fip_or_list_order():
    bars = make_bars()
    rows = [
        {"symbol": sym, "mic": "XNYS", "decision": "INCLUDE",
         "production_eligible": False}
        for sym in ("ZED", "AAA")
    ]
    report = build_research_report(
        as_of=AS_OF, symbols=["ZED", "AAA"],
        official_rows=rows, load_bars=lambda sym: bars,
    )
    assert [r["symbol"] for r in report["ranked"]] == ["AAA", "ZED"]


def test_ambiguous_official_ticker_and_approved_row_fail_closed():
    bars = make_bars()
    row = {"symbol": "AAA", "mic": "XNAS", "decision": "INCLUDE",
           "production_eligible": False}
    with pytest.raises(ValueError, match="ambiguous official"):
        build_research_report(
            as_of=AS_OF, symbols=["AAA"],
            official_rows=[row, row], load_bars=lambda s: bars,
        )

    with pytest.raises(ValueError, match="Production eligibility"):
        build_research_report(
            as_of=AS_OF, symbols=["AAA"],
            official_rows=[{**row, "production_eligible": True}],
            load_bars=lambda s: bars,
        )


def test_export_is_json_csv_and_cannot_overwrite(tmp_path):
    rows = pilot_rows()
    data = pilot_bars()
    report = build_research_report(
        as_of=AS_OF, symbols=SYMBOLS,
        official_rows=rows, load_bars=data.__getitem__,
    )
    path = tmp_path / "ranking"
    json_path, csv_path = export_report(report, path)
    saved = json.loads(json_path.read_text())
    with csv_path.open(newline="") as f:
        csv_rows = list(csv.DictReader(f))
    assert saved["summary"]["ranked"] == 17
    assert len(csv_rows) == 17
    assert csv_rows[0]["symbol"] == saved["ranked"][0]["symbol"]

    with pytest.raises(FileExistsError):
        export_report(report, path)


def _review_fixture():
    rows = pilot_rows()
    counts = dict(Counter(row["decision"] for row in rows))
    sources = [
        {"source": source, "sha256": "a" * 64,
         "created_at": "2026-10-14T08:31:00-04:00"}
        for source in ("nasdaqlisted", "otherlisted")
    ]
    review = {
        "status": "REVIEW_ONLY", "production_eligible": False,
        "total": 25, "policy_version": "research-test",
        "counts": counts, "sources": sources, "rows": rows,
    }
    audit = {
        "production_eligible": False, "total": 25,
        "policy_version": "research-test",
        "counts": counts, "sources": sources,
    }
    return review, audit


def test_pinned_manifest_and_review_must_match_audit(tmp_path):
    review, audit = _review_fixture()
    rp, ap = tmp_path / "review.json", tmp_path / "audit.json"
    rp.write_text(json.dumps(review))
    ap.write_text(json.dumps(audit))
    symbols, rows, meta = load_pinned_sources(MANIFEST, rp, ap)
    assert symbols == SYMBOLS
    assert len(rows) == 25
    assert meta["audit_total"] == 25

    audit["sources"][0]["sha256"] = "b" * 64
    ap.write_text(json.dumps(audit))
    with pytest.raises(ValueError, match="source hash"):
        load_pinned_sources(MANIFEST, rp, ap)


def test_cli_reads_sqlite_read_only_and_exports_research(tmp_path):
    review, audit = _review_fixture()
    rp, ap = tmp_path / "review.json", tmp_path / "audit.json"
    rp.write_text(json.dumps(review))
    ap.write_text(json.dumps(audit))

    db = tmp_path / "market_data.db"
    bars = pilot_bars()
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE daily_bars ("
            "symbol TEXT, session_date TEXT, open REAL, high REAL, "
            "low REAL, close REAL, volume REAL)"
        )
        conn.executemany(
            "INSERT INTO daily_bars VALUES (?,?,?,?,?,?,?)",
            [
                (
                    sym, b.date.isoformat(),
                    b.open, b.high, b.low, b.close, b.volume,
                )
                for sym in SYMBOLS
                for b in bars[sym]
            ],
        )

    out = tmp_path / "research"
    code = main([
        "--db", str(db), "--as-of", AS_OF.isoformat(),
        "--review", str(rp), "--audit", str(ap),
        "--output-dir", str(out),
    ])
    assert code == 0
    saved = json.loads((out / "research.json").read_text())
    assert saved["summary"]["ranked"] == 17
    assert saved["mode"] == "RESEARCH_ONLY"
    assert not (out / "index.html").exists()
    with sqlite3.connect(db) as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM daily_bars"
        ).fetchone() == (25 * 253,)
