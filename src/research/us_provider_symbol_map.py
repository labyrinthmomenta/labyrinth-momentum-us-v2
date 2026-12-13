"""Evidence-pinned Yahoo aliases for the *isolated US research* ingestion path.

This is NOT a blanket dot-to-hyphen policy. One specifically corroborated
NYSE Class A common-share identifier is allowed; all other ambiguous
punctuation remains unresolved. The official directory ticker remains the
research SQLite key, never the Yahoo provider symbol.

Evidence (verified 2026-12-13):
- SEC issuer filing identifies NYSE Class A *voting* common stock as AGM.A,
  distinct from NYSE AGM Class C non-voting common stock:
  https://www.sec.gov/Archives/edgar/data/845877/000084587726000139/agm-20260930.htm
- Yahoo Finance quote and history pages designate the same Class A issue
  by provider ticker AGM-A:
  https://finance.yahoo.com/quote/AGM-A/
  https://finance.yahoo.com/quote/AGM-A/history/

This evidence authorizes a provider identifier lookup only. It does not
validate Yahoo bar coverage, corporate-action adjustment, security master
identity, availability, ranking, or production eligibility.
"""
from __future__ import annotations

from dataclasses import dataclass
import re


PLAIN_YAHOO_SYMBOL = re.compile(r"[A-Z][A-Z0-9]{0,9}")


@dataclass(frozen=True)
class ApprovedResearchAlias:
    official_symbol: str
    provider_symbol: str
    mic: str
    security_class: str
    evidence_issuer: str
    evidence_provider: str


EXPLICIT_ALIASES = {
    "AGM.A": ApprovedResearchAlias(
        official_symbol="AGM.A",
        provider_symbol="AGM-A",
        mic="XNYS",
        security_class="Class A voting common stock",
        evidence_issuer=(
            "https://www.sec.gov/Archives/edgar/data/845877/"
            "000084587726000139/agm-20260930.htm"
        ),
        evidence_provider="https://finance.yahoo.com/quote/AGM-A/",
    ),
}


def yahoo_symbol_for(official_symbol: str) -> str | None:
    """Only use exact approved aliases; fail closed on all other punctuation."""
    if not isinstance(official_symbol, str):
        return None
    if PLAIN_YAHOO_SYMBOL.fullmatch(official_symbol) is not None:
        return official_symbol
    alias = EXPLICIT_ALIASES.get(official_symbol)
    return alias.provider_symbol if alias else None


def alias_receipt(official_symbol: str) -> dict | None:
    """Return independent evidence fields for the per-batch audit receipt."""
    alias = EXPLICIT_ALIASES.get(official_symbol)
    if alias is None:
        return None
    return {
        "official_symbol": alias.official_symbol,
        "provider_symbol": alias.provider_symbol,
        "mic": alias.mic,
        "security_class": alias.security_class,
        "evidence_issuer": alias.evidence_issuer,
        "evidence_provider": alias.evidence_provider,
        "scope": "RESEARCH_ONLY",
        "production_approved": False,
    }
