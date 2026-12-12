"""Research-only coverage triage for short, calendar-contiguous Yahoo histories.

A verified contiguous sequence of fewer than 253 sessions may represent a
recent listing OR a provider-limited history. This is *not* independent proof
of IPO date, security identity, corporate actions or valid total returns.

Never shorten the Momentum/FIP 253-session requirement. Never interpret an
internal missing trading session as a young listing. Deferrals are scoped to
one frozen workspace/as_of and are not production eligibility.
"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path
import sqlite3

from src.calculation.engine import DataQualityError, PriceBar
from src.data.providers.sessions import validate_recent_sessions


COVERAGE_CODE = "CONTIGUOUS_SHORT_HISTORY"
REQUIRED_SESSIONS = 253


def assess_short_history(
    bars: Sequence[PriceBar], *, as_of: date,
) -> dict | None:
    """Return coverage evidence only for a valid *contiguous* short tail.

    Returns None for full windows, internal gaps, malformed bars, stale last
    dates, or empty histories; none of those can be silently deferred.
    """
    sample = list(bars)
    if not 1 <= len(sample) < REQUIRED_SESSIONS:
        return None
    dates = [item.date for item in sample]
    if dates != sorted(set(dates)) or dates[-1] != as_of:
        return None
    try:
        validated = validate_recent_sessions(
            sample,
            as_of=as_of,
            required_sessions=len(sample),
        )
    except (ValueError, DataQualityError):
        return None
    if [bar.date for bar in validated] != dates:
        return None

    return {
        "coverage_code": COVERAGE_CODE,
        "first_session": dates[0].isoformat(),
        "last_session": dates[-1].isoformat(),
        "available_sessions": len(sample),
        "required_sessions": REQUIRED_SESSIONS,
        "missing_for_momentum": REQUIRED_SESSIONS - len(sample),
        "ipo_verified": False,
        "reason": (
            "Valid contiguous available history is shorter than 253 "
            "required sessions; IPO/provider-limited cause not established"
        ),
    }


def ensure_short_history_table(db_path: Path) -> None:
    """Research-specific local-only table, independent of core ingestion."""
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS research_short_history (
                symbol TEXT PRIMARY KEY,
                as_of TEXT NOT NULL,
                coverage_code TEXT NOT NULL,
                first_session TEXT NOT NULL,
                last_session TEXT NOT NULL,
                available_sessions INTEGER NOT NULL,
                required_sessions INTEGER NOT NULL
            )
            """
        )


def record_short_history(
    db_path: Path,
    *,
    symbol: str,
    as_of: date,
    coverage: dict,
) -> None:
    """Persist once; do not overwrite a conflicting earlier observation."""
    if coverage.get("coverage_code") != COVERAGE_CODE:
        raise ValueError("Invalid research-only coverage record")
    if coverage.get("last_session") != as_of.isoformat():
        raise ValueError("Short-history as_of does not match")
    if not 1 <= coverage.get("available_sessions", 0) < REQUIRED_SESSIONS:
        raise ValueError("Invalid available session count")
    if coverage.get("required_sessions") != REQUIRED_SESSIONS:
        raise ValueError("Short-history required window changed")

    record = (
        symbol,
        as_of.isoformat(),
        COVERAGE_CODE,
        coverage["first_session"],
        coverage["last_session"],
        coverage["available_sessions"],
        REQUIRED_SESSIONS,
    )
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """INSERT OR IGNORE INTO research_short_history
               (symbol, as_of, coverage_code, first_session,
                last_session, available_sessions, required_sessions)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            record,
        )
        current = conn.execute(
            """SELECT symbol, as_of, coverage_code, first_session,
                      last_session, available_sessions, required_sessions
               FROM research_short_history WHERE symbol=?""",
            (symbol,),
        ).fetchone()
        if current != record:
            raise ValueError("Conflicting research coverage; separate review required")


def read_short_histories(db_path: Path) -> dict[str, dict]:
    with sqlite3.connect(db_path) as conn:
        records = conn.execute(
            """SELECT symbol, as_of, coverage_code, first_session,
                      last_session, available_sessions, required_sessions
               FROM research_short_history"""
        ).fetchall()
    return {
        symbol: {
            "as_of": as_of,
            "coverage_code": code,
            "first_session": first,
            "last_session": last,
            "available_sessions": available,
            "required_sessions": required,
            "missing_for_momentum": required - available,
            "ipo_verified": False,
        }
        for symbol, as_of, code, first, last, available, required
        in records
    }
