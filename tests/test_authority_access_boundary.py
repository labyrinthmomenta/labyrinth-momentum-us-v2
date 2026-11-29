"""A6c.43 — Untrusted authority access boundary.

TEST-FIRST RED CONTRACT.

No independent identity provider is configured.

Caller-supplied identities, tokens, roles, approvals
and apparent authorization evidence must never
grant external authority.

All valid and malformed caller claims must produce
a non-authorizing denial.

This is not a real authentication service.
"""

from copy import deepcopy
import importlib

import pytest


MODULE = "src.data.authority_access_boundary"

EXPECTED_DENIAL = {
    "status": (
        "DENIED_EXTERNAL_AUTHORITY_NOT_ESTABLISHED"
    ),
    "market": "US",
    "mode": "PILOT_ONLY",
    "production_approved": False,
    "authorization_granted": False,
    "transaction_executed": False,
    "signed_receipt": None,
}


CLAIM_VARIANTS = [
    None,
    {},
    "claimed-principal",
    {"principal": "trader"},
    {"authenticated": True},
    {"role": "admin"},
    {"production_approved": True},
    {"approved": True},
    {"credential_verified": True},
    {
        "issuer": "self-declared",
        "audience": "authority",
    },
    {
        "operation": "ADVANCE_TRUSTED_HEAD",
        "stream": "US_PILOT",
    },
    {
        "scope": "*",
        "revoked": False,
    },
]


def assess(*, request_claims, **kwargs):
    """Load the target at test execution time.

    This permits a controlled RED result without
    breaking collection of unrelated tests.
    """

    module = importlib.import_module(MODULE)

    return module.assess_untrusted_authority_access(
        request_claims=request_claims,
        **kwargs,
    )


@pytest.mark.parametrize(
    "claims",
    CLAIM_VARIANTS,
)
def test_01_caller_claims_cannot_grant_authority(claims):
    result = assess(request_claims=claims)

    assert result == EXPECTED_DENIAL


def test_02_consistent_forged_claims_still_denied():
    claims = {
        "principal": "claimed-system-identity",
        "authenticated": True,
        "credential_verified": True,
        "role": "admin",
        "scope": "US_PILOT",
        "stream": "US_PILOT",
        "operation": "ADVANCE_TRUSTED_HEAD",
        "production_approved": True,
        "approved": True,
        "nonce_consumed": True,
        "signature_valid": True,
    }

    assert assess(
        request_claims=claims
    ) == EXPECTED_DENIAL


def test_03_no_authorization_or_receipt_created():
    result = assess(
        request_claims={
            "authenticated": True,
            "authorized": True,
            "committed": True,
            "signed_receipt": "claimed-receipt",
        }
    )

    assert result == EXPECTED_DENIAL
    assert result["authorization_granted"] is False
    assert result["transaction_executed"] is False
    assert result["signed_receipt"] is None
    assert result["production_approved"] is False


def test_04_input_unchanged_and_fresh_denials():
    claims = {
        "principal": "claimed-system",
        "scope": ["US_PILOT"],
        "approval": {"granted": True},
    }

    before = deepcopy(claims)

    first = assess(request_claims=claims)
    second = assess(request_claims=claims)

    assert claims == before
    assert first == EXPECTED_DENIAL
    assert second == EXPECTED_DENIAL

    # Prevent cross-request mutation through a
    # shared mutable result dictionary.
    assert first is not second


def test_05_caller_cannot_inject_trusted_principal():
    with pytest.raises(TypeError):
        assess(
            request_claims={},
            trusted_principal="claimed-admin",
        )
