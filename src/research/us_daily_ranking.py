"""A6c.49: read-only, non-production US Momentum/FIP research export.

This CLI NEVER fetches provider data, modifies SQLite, advances authority
state, enables scheduling, or creates a production publication.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
import csv
from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from typing import Callable, Sequence

from src.calculation.engine import (
    DataQualityError,
    PriceBar,
    compute_snapshot,
)
from src.data.eligibility import check_eligibility
from src.data.providers.sessions import validate_recent_sessions
from src.data.session_clock import resolve_ingestion_session


PILOT_MANIFEST_SHA256 = (
    "0b35135a9e55f9ff974dcab795f9ba52"
    "d8522b8fa50a033bc340d74acccffebd"
)
VALID_DECISIONS = {"INCLUDE", "EXCLUDE", "REVIEW_REQUIRED"}
CSV_FIELDS = (
    "rank", "symbol", "mic", "momentum_12_1_pct",
    "fip_12_1", "momentum_21_pct", "close", "adv90_usd",
)


def _read_json(path: Path) -> dict:
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Missing or symlinked input: {path}")

    def unique_keys(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result

    data = json.loads(
        path.read_bytes().decode("utf-8"),
        object_pairs_hook=unique_keys,
    )
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return data


def load_pinned_sources(
    manifest_path: Path,
    review_path: Path,
    audit_path: Path,
) -> tuple[list[str], list[dict], dict]:
    """Verify official preclassification and the unchanged 25-name pilot."""
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise ValueError("Pilot manifest missing or symlinked")
    actual = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    if actual != PILOT_MANIFEST_SHA256:
        raise ValueError("Pilot manifest SHA256 changed")

    manifest = _read_json(manifest_path)
    review = _read_json(review_path)
    audit = _read_json(audit_path)

    if (
        set(manifest) != {
            "market", "mode", "production_approved", "symbols",
        }
        or manifest["market"] != "US"
        or manifest["mode"] != "PILOT_ONLY"
        or manifest["production_approved"] is not False
    ):
        raise ValueError("Not an unchanged, non-production US pilot")

    symbols = manifest["symbols"]
    if (
        not isinstance(symbols, list)
        or len(symbols) != 25
        or len(set(symbols)) != 25
        or any(not isinstance(s, str) or not s for s in symbols)
    ):
        raise ValueError("Expected 25 unique pilot symbols")

    if (
        review.get("status") != "REVIEW_ONLY"
        or review.get("production_eligible") is not False
        or audit.get("production_eligible") is not False
        or review.get("total") != audit.get("total")
        or review.get("policy_version") != audit.get("policy_version")
        or review.get("counts") != audit.get("counts")
    ):
        raise ValueError("Official review/audit status mismatch")

    source_pairs = []
    for record in (review, audit):
        sources = record.get("sources")
        if not isinstance(sources, list) or len(sources) != 2:
            raise ValueError("Expected two official source records")
        source_pairs.append({
            item["source"]: (item["sha256"], item["created_at"])
            for item in sources
        })
    if (
        source_pairs[0] != source_pairs[1]
        or set(source_pairs[0]) != {"nasdaqlisted", "otherlisted"}
    ):
        raise ValueError("Official source hash or timestamp mismatch")

    rows = review.get("rows")
    if not isinstance(rows, list) or len(rows) != review["total"]:
        raise ValueError("Full official review rows are required")
    if Counter(row["decision"] for row in rows) != Counter(review["counts"]):
        raise ValueError("Official classification counts mismatch")

    return symbols, rows, {
        "policy_version": review["policy_version"],
        "sources": review["sources"],
        "audit_total": review["total"],
        "pilot_manifest_sha256": actual,
    }


def build_research_report(
    *,
    as_of: date,
    symbols: Sequence[str],
    official_rows: Sequence[dict],
    load_bars: Callable[[str], Sequence[PriceBar]],
    metadata: dict | None = None,
    generated_at: datetime | None = None,
) -> dict:
    """Analyze every pilot symbol. FIP and MOM21 never affect ordering."""
    if isinstance(as_of, datetime) or not isinstance(as_of, date):
        raise ValueError("as_of must be a date")
    if (
        not symbols
        or len(symbols) != len(set(symbols))
        or any(not isinstance(s, str) or not s for s in symbols)
    ):
        raise ValueError("Duplicate, empty or invalid pilot symbols")
    if generated_at is None:
        generated_at = datetime.now(timezone.utc)
    if generated_at.tzinfo is None or generated_at.utcoffset() is None:
        raise ValueError("generated_at must have a timezone")

    by_symbol: dict[str, list[dict]] = {}
    for item in official_rows:
        symbol = item["symbol"]
        if symbol in symbols:
            by_symbol.setdefault(symbol, []).append(item)

    results = []
    ranked = []
    counts = Counter()

    for symbol in symbols:
        found = by_symbol.get(symbol, [])
        if len(found) != 1:
            raise ValueError(f"Missing or ambiguous official identity: {symbol}")
        official = found[0]
        decision = official["decision"]
        if decision not in VALID_DECISIONS:
            raise ValueError(f"Invalid official classification: {symbol}")
        if official.get("production_eligible") is not False:
            raise ValueError(f"Production eligibility unexpectedly set: {symbol}")

        bars = list(load_bars(symbol))
        status = "DATA_INCOMPLETE"
        reason = ""
        eligibility = None

        try:
            validated = validate_recent_sessions(
                bars, as_of=as_of, required_sessions=253,
            )
            if len(validated) != 253:
                raise DataQualityError("253-session validation failed")
            eligibility = check_eligibility(bars, as_of=as_of)
            status = eligibility.status
            reason = eligibility.reason
        except (DataQualityError, ValueError) as exc:
            reason = str(exc)

        if status not in {"PASS", "FILTER_FAIL", "DATA_INCOMPLETE"}:
            raise ValueError(f"Unexpected liquidity status: {status}")

        record = {
            "symbol": symbol,
            "mic": official["mic"],
            "official_decision": decision,
            "official_reason": official.get("reason"),
            "liquidity_status": status,
            "reason": reason,
            "rank": None,
            "momentum_12_1": None,
            "fip_12_1": None,
            "momentum_21": None,
            "close": eligibility.last_close if eligibility else None,
            "adv90_usd": eligibility.adv90_usd if eligibility else None,
        }

        counts[(status, decision)] += 1

        if status == "PASS" and decision == "INCLUDE":
            snapshot = compute_snapshot(bars, as_of=as_of)
            values = (
                snapshot.momentum_12_1,
                snapshot.fip_12_1,
                snapshot.momentum_21,
            )
            if any(v is None or not math.isfinite(v) for v in values):
                raise DataQualityError(f"Invalid indicator snapshot: {symbol}")
            if not -1 <= snapshot.fip_12_1 <= 1:
                raise DataQualityError(f"FIP out of range: {symbol}")
            record.update(
                momentum_12_1=snapshot.momentum_12_1,
                fip_12_1=snapshot.fip_12_1,
                momentum_21=snapshot.momentum_21,
            )
            ranked.append(record)

        results.append(record)

    ranked.sort(key=lambda row: (-row["momentum_12_1"], row["symbol"]))
    for rank, row in enumerate(ranked, start=1):
        row["rank"] = rank

    return {
        "schema_version": 1,
        "market": "US",
        "mode": "RESEARCH_ONLY",
        "as_of": as_of.isoformat(),
        "generated_at_utc": generated_at.astimezone(timezone.utc).isoformat(),
        "production_approved": False,
        "trading_signals": False,
        "universe_point_in_time_verified": False,
        "ranking_metric": "momentum_12_1",
        "fip_role": "DISPLAY_ONLY",
        "fip_threshold": None,
        "momentum21_role": "DISPLAY_ONLY",
        "source_provenance": metadata or {},
        "summary": {
            "pilot_symbols": len(symbols),
            "ranked": len(ranked),
            "not_ranked": len(symbols) - len(ranked),
            "by_gate": [
                {
                    "liquidity_status": status,
                    "official_decision": decision,
                    "count": count,
                }
                for (status, decision), count in sorted(counts.items())
            ],
        },
        "ranked": ranked,
        "all_symbols": results,
    }


def export_report(report: dict, output_dir: Path) -> tuple[Path, Path]:
    """Write research outputs to a new folder; never overwrite prior work."""
    if output_dir.exists() or output_dir.is_symlink():
        raise FileExistsError(f"Report directory already exists: {output_dir}")

    json_content = json.dumps(
        report, ensure_ascii=False, indent=2, sort_keys=True,
        allow_nan=False,
    ) + "\n"
    output_dir.mkdir(parents=True, exist_ok=False)

    report_path = output_dir / "research.json"
    report_path.write_text(json_content, encoding="utf-8")
    csv_path = output_dir / "ranking.csv"
    with csv_path.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for item in report["ranked"]:
            writer.writerow({
                "rank": item["rank"],
                "symbol": item["symbol"],
                "mic": item["mic"],
                "momentum_12_1_pct": 100 * item["momentum_12_1"],
                "fip_12_1": item["fip_12_1"],
                "momentum_21_pct": 100 * item["momentum_21"],
                "close": item["close"],
                "adv90_usd": item["adv90_usd"],
            })
    return report_path, csv_path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--audit", type=Path,
                        default=Path("docs/audits/universe-2026-10-14.json"))
    parser.add_argument("--manifest", type=Path,
                        default=Path("config/us_pilot_manifest.json"))
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--expect-db-sha256", default=None)
    args = parser.parse_args(argv)

    # No use of today's date is permitted before the close/settlement window.
    latest = resolve_ingestion_session(settlement_delay_minutes=120)
    if args.as_of > latest:
        parser.error(f"as_of {args.as_of} is later than eligible {latest}")

    if not args.db.is_file() or args.db.is_symlink():
        parser.error("SQLite snapshot must be an existing regular file")
    symbols, rows, metadata = load_pinned_sources(
        args.manifest, args.review, args.audit,
    )

    def db_digest() -> str:
        return hashlib.sha256(args.db.read_bytes()).hexdigest()

    if args.expect_db_sha256 is not None:
        if db_digest() != args.expect_db_sha256:
            raise ValueError("Expected DB SHA256 mismatch")

    uri = args.db.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("BEGIN")
        if conn.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError("SQLite integrity check failed")

        def load_bars(symbol: str) -> list[PriceBar]:
            rows = conn.execute(
                "SELECT session_date, open, high, low, close, volume "
                "FROM daily_bars WHERE symbol = ? ORDER BY session_date",
                (symbol,),
            ).fetchall()
            return [
                PriceBar(
                    date.fromisoformat(row[0]),
                    row[1], row[2], row[3], row[4], row[5],
                )
                for row in rows
            ]

        report = build_research_report(
            as_of=args.as_of,
            symbols=symbols,
            official_rows=rows,
            load_bars=load_bars,
            metadata=metadata,
        )

    if args.expect_db_sha256 is not None:
        if db_digest() != args.expect_db_sha256:
            raise ValueError("DB SHA256 changed during research read")

    json_path, csv_path = export_report(report, args.output_dir)
    print("=== A6c.49 STEP 365 — RESEARCH EXPORT ===")
    print("As of:", report["as_of"])
    print("Pilot:", report["summary"]["pilot_symbols"])
    print("Ranked:", report["summary"]["ranked"])
    print("Not ranked:", report["summary"]["not_ranked"])
    print("Research JSON:", json_path)
    print("Ranking CSV:", csv_path)
    print("Production: DISABLED; live provider: NOT USED")
    for row in report["ranked"]:
        print(
            f"{row['rank']:2d} {row['symbol']:7} "
            f"{100 * row['momentum_12_1']:8.2f}% "
            f"FIP {row['fip_12_1']:7.4f} "
            f"MOM21 {100 * row['momentum_21']:8.2f}%"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
