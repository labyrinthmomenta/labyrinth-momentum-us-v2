"""A6c.44 — Principal and policy trust boundary.

FAIL-CLOSED LOCAL CONTRACT ONLY.

An independent identity provider, authenticated
principal context, authority-owned policy store
and server-side authorization engine have not
been established.

Client-supplied principal, issuer, audience, role,
scope, policy version, signature and approval claims
are untrusted.

This module does not verify credentials, authenticate
principals, resolve a trusted policy, authorize an
operation, execute CAS or issue signed receipts.

No trusted identity or authorization can be obtained
by importing or calling this local module.

Production usage is prohibited.
"""


def assess_untrusted_principal_policy(*, caller_claims):
    """Deny all requests without trusting caller claims.

    The input is controlled by the caller and must not
    influence authority identity or authorization.

    No external identity provider or server-side policy
    is contacted.

    No database, file, network or state mutation occurs.

    A future real authority must establish independent
    identity and policy trust before using either.
    """

    return {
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
