"""US research provider aliases are exact evidence-backed identifiers."""
from src.research.us_provider_symbol_map import (
    EXPLICIT_ALIASES,
    alias_receipt,
    yahoo_symbol_for,
)


def test_only_verified_agm_class_a_alias_is_available():
    assert set(EXPLICIT_ALIASES) == {"AGM.A"}
    assert yahoo_symbol_for("AGM.A") == "AGM-A"
    assert yahoo_symbol_for("AGM") == "AGM"
    assert yahoo_symbol_for("AGM-A") is None
    assert yahoo_symbol_for("AGM.B") is None
    assert yahoo_symbol_for("BRK.B") is None
    assert yahoo_symbol_for("AA.B") is None
    assert yahoo_symbol_for("AAPL") == "AAPL"


def test_no_generic_symbol_guessing_or_case_normalization():
    for value in ("agm.a", "AGM.A ", " AGM.A", "foo.bar", "aapl",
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
