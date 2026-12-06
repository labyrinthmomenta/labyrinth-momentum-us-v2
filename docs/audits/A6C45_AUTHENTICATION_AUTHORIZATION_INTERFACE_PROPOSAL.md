# A6c.45 — External Authority Identity and Policy Interfaces

Status: PROPOSED — REVIEW_REQUIRED — NOT IMPLEMENTED

Related contracts:
- A6C36_EXTERNAL_AUTHORITY_TRUST_MODEL.md
- A6C37_EXTERNAL_AUTHORITY_ARCHITECTURE_ADR.md
- A6C42_EXTERNAL_AUTHORITY_IMPLEMENTATION_GATES.md

## 1. Purpose

Propose interface boundaries between an untrusted US
pilot client, an independent authentication verifier,
and an authority-owned authorization policy engine.

This document neither freezes a final protocol nor
selects an infrastructure provider.

No authority approval, CAS, receipt or deployment
is established by this proposal.

## 2. Current verified baseline

A6c.43:
- Caller-controlled access claims are denied.
- 16 negative boundary tests passed.

A6c.44:
- Caller-controlled principal and policy claims are denied.
- 20 additional negative boundary tests passed.

A6c.44 main baseline:
- 618 offline tests passed.
- 13 disposable PostgreSQL tests skipped.
- Trusted head remains GENESIS.
- US production and publication remain disabled.

These are local fail-closed contracts only.

## 3. Trust ownership — G1 OPEN

The future authority must be independently
administered from the trading client.

The following ownership decisions remain open:

- Authority service hosting and operator.
- Identity provider and credential trust roots.
- Principal-to-policy ownership.
- Protected authority database administration.
- Evidence store and provenance trust roots.
- Trusted time and durable nonce ownership.
- Receipt signing key management.
- Audit retention, incident response and recovery.

No provider or production credential is selected.

G1 status: REVIEW_REQUIRED — NOT COMPLETE.

## 4. Client request boundary

The client may submit a candidate decision request
and supporting claims.

All client-provided identity, role, approval, issuer,
audience, policy version, credential status, current
authority state and timestamp fields are untrusted.

The client must not choose the authenticated principal,
the authority policy or the authorization outcome.

A request digest is not proof of authenticated origin.

## 5. Proposed authenticated principal context

A future independently verified principal context
may contain:

- Subject identifier.
- Identity issuer and audience.
- Workload/service identity reference.
- Credential validation method and trust-root ID.
- Credential validity window and revocation result.
- Authority-controlled verification timestamp.
- Verification provenance or audit reference.

These are candidate fields, not an approved schema.

The context must be produced by the independent
verifier, not deserialized as a trusted client object.

Unknown, invalid, expired or revoked identities
must be denied.

Authentication is not authorization.

## 6. Proposed authorization policy context

A future policy context may contain:

- Authority-controlled policy identifier.
- Immutable policy version or policy digest.
- Authorized principal or workload mapping.
- Permitted market and environment.
- Permitted authority stream.
- Permitted operation.
- Applicable approval constraints.
- Explicit policy decision and reason.
- Authority-controlled evaluation timestamp.
- Audit/provenance reference.

The policy must be selected and evaluated by the
authority, not supplied or overridden by the client.

Default effect is DENY.

No wildcard or administrator claim from an
untrusted request grants privileges.

US production authorization is excluded.

## 7. Proposed decision evaluation sequence

1. Receive untrusted request.
2. Independently verify caller credentials.
3. Reject unknown, expired or revoked identity.
4. Construct trusted principal context internally.
5. Load the applicable authority-owned policy.
6. Bind principal, operation, market and stream.
7. Evaluate explicit constraints and policy version.
8. Record the non-authorizing evaluation evidence.
9. Proceed to protected transaction gates only
   after all independent prerequisites are satisfied.

This sequence is a design proposal only.

No protected transaction may be inferred from
passing identity or policy evaluation alone.

## 8. Fail-closed and adversarial requirements

Future negative tests must cover:

- Self-attested principal or authenticated flag.
- Forged issuer, audience or role.
- Claimed administrator and wildcard scope.
- Unknown, expired or revoked credentials.
- Missing or mismatched policy version.
- Unauthorized operation or authority stream.
- Production-mode escalation.
- Cross-market privilege escalation.
- Caller-supplied server policy.
- Replayed or tampered identity evidence.
- Unavailable identity provider.
- Unavailable policy store.
- Partial authentication information.
- Changed principal between checks.
- Changed policy or scope before commit.
- Claimed signed receipt without verification.

All uncertainty must deny; it must not create
a provisional successful authority decision.

## 9. Separation from protected state

Authentication and policy evaluation do not:

- Advance the trusted checkpoint head.
- Execute compare-and-swap.
- Consume an authority nonce.
- Create or verify an external signed receipt.
- Approve production or publication.

A real transaction requires separately owned,
durable authority state and the additional gates
defined in A6c.42.

## 10. Proposed acceptance criteria — G2 OPEN

Before a final interface contract can be frozen:

- G1 ownership decisions must be reviewed.
- Identity provider verification semantics chosen.
- Trusted principal provenance specified.
- Policy ownership and versioning specified.
- The request-to-decision binding defined.
- Failure and replay behavior agreed.
- Adversarial tests and independent review planned.
- No client-supplied trusted values permitted.

G2 status: PROPOSED — NOT FROZEN.

## 11. Explicit non-goals

This proposal does not:

- Establish a real identity provider.
- Implement credential verification.
- Deploy a server-side authorization engine.
- Create production secrets or signing keys.
- Execute protected CAS or durable nonce operations.
- Issue a signed authority receipt.
- Modify BIST V2.0.1 production.
- Enable US production, live execution or publishing.
