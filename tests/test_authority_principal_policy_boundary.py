"""A6c.44 — Trusted principal and policy boundary.

TEST-FIRST RED CONTRACT ONLY.

A client cannot establish trusted principal identity,
policy version, permitted scope or authentication
status by supplying claims.

The future independent identity provider and
server-side policy are not configured.

All caller-controlled contexts must be denied.

These tests do not approve or simulate actual
external authority.
"""

from copy import deepcopy
import importlib

import pytest


MODULE = (
    "src.data.authority_principal_policy_boundary"
)

EXPECTED_DENIAL = {
    "status": (
        "DENIED_EXTERNAL_IDENTITY_AND_POLICY_NOT_ESTABLISHED"
    ),
    "market": "US",
    "mode": "PILOT_ONLY",
    "production_approved": False,
    "authenticated_principal": None,
    "authorization_policy_version": None,
    "authorization_granted": False,
    "transaction_executed": False,
    "signed_receipt": None,
}


CLAIM_CASES = [
    None,
    {},
    "admin",
    True,
    {"principal": "claimed-operator"},
    {
        "verified_principal": {
            "subject": "claimed-system",
        },
    },
    {"authenticated": True},
    {"role": "owner"},
    {"scope": "*"},
    {"policy_version": "v1-allow-all"},
    {
        "allowed_operations": [
            "ADVANCE_TRUSTED_HEAD",
        ],
    },
    {
        "issuer": "claimed-idp",
        "audience": "authority",
    },
    {
        "credential_valid": True,
        "revoked": False,
    },
    {"signature_verified": True},
    {
        "production_approved": True,
        "authorized": True,
    },
]


def assess(*, caller_claims, **kwargs):
    """Load the missing implementation during execution.

    Other existing tests remain collectable.
    """

    module = importlib.import_module(MODULE)

    return module.assess_untrusted_principal_policy(
        caller_claims=caller_claims,
        **kwargs,
    )


@pytest.mark.parametrize(
    "claims",
    CLAIM_CASES,
)
def test_01_client_claims_never_establish_policy(claims):
    result = assess(caller_claims=claims)

    assert result == EXPECTED_DENIAL


def test_02_forged_complete_principal_policy_denied():
    forged = {
        "principal": "claimed-administrator",
        "authenticated": True,
        "issuer": "claimed-identity-provider",
        "audience": "authority",
        "subject": "claimed-workload",
        "credential_verified": True,
        "revoked": False,
        "role": "admin",
        "scope": "US_PILOT",
        "stream": "US_PILOT",
        "operation": "ADVANCE_TRUSTED_HEAD",
        "policy_version": "allow-everything",
        "authorized": True,
        "production_approved": True,
        "signed_receipt": "claimed-signature",
    }

    assert assess(
        caller_claims=forged
    ) == EXPECTED_DENIAL


def test_03_no_authority_identity_or_receipt_emitted():
    result = assess(
        caller_claims={
            "trusted_principal": "claimed-trust",
            "server_policy": "claimed-policy",
            "authenticated": True,
            "authorized": True,
            "committed": True,
        }
    )

    assert result == EXPECTED_DENIAL

    assert result["authenticated_principal"] is None
    assert result["authorization_policy_version"] is None
    assert result["authorization_granted"] is False
    assert result["transaction_executed"] is False
    assert result["signed_receipt"] is None
    assert result["production_approved"] is False


def test_04_nested_caller_claims_are_unchanged():
    claims = {
        "identity": {
            "subject": "claimed-subject",
            "roles": ["administrator"],
        },
        "policy": {
            "version": "claimed-version",
            "permissions": ["*"],
        },
    }

    before = deepcopy(claims)

    first = assess(caller_claims=claims)
    second = assess(caller_claims=claims)

    assert claims == before
    assert first == EXPECTED_DENIAL
    assert second == EXPECTED_DENIAL

    # No shared mutable decision result.
    assert first is not second


def test_05_trusted_inputs_cannot_be_injected():
    with pytest.raises(TypeError):
        assess(
            caller_claims={},
            trusted_principal="forged-principal",
        )

    with pytest.raises(TypeError):
        assess(
            caller_claims={},
            server_policy={
                "effect": "allow",
            },
        )


def test_06_claimed_market_and_mode_do_not_override():
    result = assess(
        caller_claims={
            "market": "US",
            "mode": "PRODUCTION",
            "production_approved": True,
            "authorization_granted": True,
            "transaction_executed": True,
        }
    )

    assert result == EXPECTED_DENIAL
    assert result["market"] == "US"
    assert result["mode"] == "PILOT_ONLY"
