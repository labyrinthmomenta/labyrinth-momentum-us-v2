"""Evidence-pinned Yahoo aliases for the *isolated US research* ingestion path.

This is NOT a blanket dot-to-hyphen policy. Only explicitly corroborated
NYSE securities are allowed; all other ambiguous punctuation remains
unresolved. The official directory ticker remains the research SQLite key,
never the Yahoo provider symbol.

Evidence (verified 2026-12-13):
- SEC issuer filing identifies NYSE Class A *voting* common stock as AGM.A,
  distinct from NYSE AGM Class C non-voting common stock:
  https://www.sec.gov/Archives/edgar/data/845877/000084587726000139/agm-20260930.htm
- Yahoo Finance quote and history pages designate the same Class A issue
  by provider ticker AGM-A:
  https://finance.yahoo.com/quote/AGM-A/
  https://finance.yahoo.com/quote/AGM-A/history/
- Embotelladora Andina's SEC annual report (filed 2026-04-01) names
  NYSE AKO.A and AKO.B as Series A / Series B American Depositary Shares,
  each ADS corresponding to an ADR holding six underlying common shares.
  These are distinct US-listed share classes, NOT Chilean local symbols:
  https://www.sec.gov/Archives/edgar/data/925261/000110465926038506/akoa-20251231x20f.htm
- Yahoo Finance separately quotes NYSE AKO-A / AKO-B for those ADS classes:
  https://finance.yahoo.com/quote/AKO-A/
  https://finance.yahoo.com/quote/AKO-B/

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
    "AKO.A": ApprovedResearchAlias(
        official_symbol="AKO.A",
        provider_symbol="AKO-A",
        mic="XNYS",
        security_class="Series A American Depositary Shares (ADS)",
        evidence_issuer=(
            "https://www.sec.gov/Archives/edgar/data/925261/"
            "000110465926038506/akoa-20251231x20f.htm"
        ),
        evidence_provider="https://finance.yahoo.com/quote/AKO-A/",
    ),
    "AKO.B": ApprovedResearchAlias(
        official_symbol="AKO.B",
        provider_symbol="AKO-B",
        mic="XNYS",
        security_class="Series B American Depositary Shares (ADS)",
        evidence_issuer=(
            "https://www.sec.gov/Archives/edgar/data/925261/"
            "000110465926038506/akoa-20251231x20f.htm"
        ),
        evidence_provider="https://finance.yahoo.com/quote/AKO-B/",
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
