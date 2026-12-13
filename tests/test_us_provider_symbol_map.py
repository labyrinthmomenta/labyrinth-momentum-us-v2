"""US research provider aliases are exact evidence-backed identifiers."""
from src.research.us_provider_symbol_map import (
    EXPLICIT_ALIASES,
    alias_receipt,
    yahoo_symbol_for,
)


def test_only_explicitly_verified_class_aliases_are_available():
    assert set(EXPLICIT_ALIASES) == {"AGM.A", "AKO.A", "AKO.B"}
    assert yahoo_symbol_for("AGM.A") == "AGM-A"
    assert yahoo_symbol_for("AGM") == "AGM"
    assert yahoo_symbol_for("AKO.A") == "AKO-A"
    assert yahoo_symbol_for("AKO.B") == "AKO-B"
    assert yahoo_symbol_for("AKO-A") is None
    assert yahoo_symbol_for("AKO-B") is None
    assert yahoo_symbol_for("AGM-A") is None
    assert yahoo_symbol_for("AGM.B") is None
    assert yahoo_symbol_for("BRK.B") is None
    assert yahoo_symbol_for("AA.B") is None
    assert yahoo_symbol_for("AKO.C") is None
    assert yahoo_symbol_for("AAPL") == "AAPL"


def test_no_generic_symbol_guessing_or_case_normalization():
    for value in ("agm.a", "AGM.A ", " AGM.A", "ako.a", "ako.b", "AKO.A ", "foo.bar", "aapl",
                  "AGM/A", "", "AGM A", None, 123):
        assert yahoo_symbol_for(value) is None


def test_explicit_class_receipt_preserves_security_and_evidence():
    receipt = alias_receipt("AGM.A")
    assert receipt["official_symbol"] == "AGM.A"
    assert receipt["provider_symbol"] == "AGM-A"
    assert receipt["mic"] == "XNYS"
    assert receipt["security_class"] == "Class A voting common stock"
    assert receipt["evidence_issuer"].startswith("https://www.sec.gov/")
    assert receipt["evidence_provider"] == "https://finance.yahoo.com/quote/AGM-A/"
    assert receipt["scope"] == "RESEARCH_ONLY"
    assert receipt["production_approved"] is False
    assert alias_receipt("AGM") is None


def test_ako_ads_classes_are_distinct_and_evidence_pinned():
    a = alias_receipt("AKO.A")
    b = alias_receipt("AKO.B")
    for symbol, provider, share_class in (
        ("AKO.A", "AKO-A", "Series A"),
        ("AKO.B", "AKO-B", "Series B"),
    ):
        r = alias_receipt(symbol)
        assert r["official_symbol"] == symbol
        assert r["provider_symbol"] == provider
        assert r["mic"] == "XNYS"
        assert share_class in r["security_class"]
        assert "American Depositary Shares" in r["security_class"]
        assert r["evidence_issuer"].startswith(
            "https://www.sec.gov/Archives/edgar/data/925261/"
        )
        assert r["evidence_provider"] == (
            f"https://finance.yahoo.com/quote/{provider}/"
        )
        assert r["scope"] == "RESEARCH_ONLY"
        assert r["production_approved"] is False
    assert a["official_symbol"] != b["official_symbol"]
    assert a["provider_symbol"] != b["provider_symbol"]
    assert alias_receipt("AKO.C") is None
