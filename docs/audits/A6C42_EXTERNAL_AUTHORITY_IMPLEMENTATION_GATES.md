# A6c.42 — External Authority Implementation Gates

Status: PROPOSED — REVIEW_REQUIRED — NOT IMPLEMENTED

Related:
- A6C36_EXTERNAL_AUTHORITY_TRUST_MODEL.md
- A6C37_EXTERNAL_AUTHORITY_ARCHITECTURE_ADR.md

## 1. Purpose

Define a reviewable implementation boundary for a future
independent authority service governing US pilot
trusted-head advancement.

This document is a proposed implementation contract.
It does not approve any deployment or transaction.

BIST V2.0.1 production remains unchanged.
US production and publication remain disabled.
Trusted head remains GENESIS.

## 2. Established engineering evidence

The existing repository provides:

- Read-only authority evidence reconstruction.
- Read-only authority execution-boundary checks.
- Decision-request and nonexecuted CAS-intent preparation.
- Local authority precondition checks.
- Disposable PostgreSQL transaction-model integration tests.
- Concurrent idempotency RED/GREEN evidence.
- Disposable PostgreSQL CI target safeguards.

Verified A6c.41 baseline:
- Offline: 582 passed, 13 PostgreSQL tests skipped.
- CI guard: 10 passed.
- Real disposable PostgreSQL: 13 passed.

These results validate test infrastructure and local
contracts only.

No actual external authority has been established.

## 3. Independent ownership requirements

The proposed authority service must have independent
administration and controls for:

1. Workload identity and trusted credential verification.
2. Server-side authorization policy and policy version.
3. Protected transactional authority state.
4. Authoritative time and durable nonce registry.
5. Immutable independently retrieved evidence.
6. Cryptographic signing and key management.
7. Audit storage, retention and recovery.

The trading client may propose an operation but must not
control these protected resources.

Actual ownership and hosting are NOT SELECTED.

## 4. Authentication gate

The future service must independently authenticate
its caller before processing a state-changing request.

Candidate mechanisms may include workload identity
with independently verified issuer, audience, subject,
credential validity and revocation status.

The verified principal must come from the authenticated
transport or credential, never a caller-controlled
principal field.

Unknown or invalid identities must be denied.

Authentication alone does not grant authorization.

Implementation status: NOT IMPLEMENTED.

## 5. Authorization gate

Authorization must be enforced server-side using a
deny-by-default policy.

The decision must bind at least:

- Authenticated principal identity.
- Allowed US pilot scope.
- Requested authority stream.
- Allowed operation.
- Explicit policy version.
- Applicable approval constraints.

Client-supplied approval flags are never authoritative.

No automatic US production approval is permitted.

Implementation status: NOT IMPLEMENTED.

## 6. Protected-state transaction gate

The service must use separately administered
transactional storage.

Only the authority service may conditionally advance
the protected authority head.

Within a durable transaction, enforce:

- Expected state identity and generation.
- Expected checkpoint head and pilot manifest.
- One-generation advancement.
- Operation-ID and request-ID identity constraints.
- Durable nonce uniqueness.
- Current authority-controlled validity window.
- Applicable server-side authorization.
- Atomic state update and transaction-result storage.

A failed transaction must leave no partial transition
or consumed nonce.

An identical concurrent retry must resolve to the
single committed result.

A conflicting retry must be denied.

The exact schema, isolation strategy and ownership
remain subject to a separate design review.

Implementation status: TEST MODEL ONLY.

## 7. Independent evidence gate

The authority must independently retrieve and verify
required evidence, including the relevant checkpoint,
SQLite snapshot, manifest, authority state and
provenance records.

Caller-provided paths, hashes and status strings are
claims, not independently authenticated provenance.

Content integrity must be checked from retrieved bytes.

Immutable-object semantics and access controls remain
unselected.

Implementation status: NOT IMPLEMENTED.

## 8. Signed receipt gate

A receipt must bind at least:

- Authority and policy identity.
- Authenticated principal.
- Transaction and operation identity.
- Decision-request identity.
- Before/after protected state.
- Committed generation transition.
- Verified transaction outcome.
- Authority-controlled timestamp.

Signing keys must not be stored in the client repository.

A receipt signature must be verifiable using a separately
trusted authority public key or trust chain.

A SHA-256 digest alone is not a signature.

The design must explicitly handle signing failure
AFTER database commit without claiming that the
database transaction was rolled back.

A recovery path must retrieve the durable committed
result and permit safe receipt issuance or recovery.

A client must not equate an unsigned local receipt
with an independently verified authority decision.

Implementation status: NOT IMPLEMENTED.

## 9. Time, replay and recovery gate

Time used for authority decisions must not be supplied
as trusted time by the caller.

Nonce consumption and operation identity must be durable.

Required negative and failure tests include:

- Expired or future-dated requests.
- Duplicate nonce with different identity.
- Duplicate concurrent requests.
- Stale-generation requests.
- Lost client response after commit.
- Interrupted transaction.
- Authority database unavailability.
- Missing or invalid signed receipt.
- Unauthorized or revoked principal.
- Changed evidence or rollback attempts.

All uncertain states must fail closed until the
authority's durable result is independently resolved.

## 10. Infrastructure and repository controls

Before claiming real independent authority:

- Select separate hosting and administrative ownership.
- Select identity provider and credential trust roots.
- Select protected database and service identities.
- Select evidence-store controls.
- Select independent signing key management.
- Establish tested backup, restore and audit retention.
- Review logging, secret exposure and incident response.
- Establish branch protection or equivalent rulesets.
- Require reviewed changes and successful CI checks.

The current GitHub API reports main protected=false.
Repository rulesets and effective policy require
separate verification.

Disposable CI credentials are never production secrets.

## 11. Implementation sequence

Proposed order:

G1. Approve trust ownership and service boundaries.
G2. Freeze request/decision/receipt data contracts.
G3. Define strict deny-by-default policy interfaces.
G4. Implement independently authenticated service.
G5. Implement protected transactional persistence.
G6. Implement independent evidence verification.
G7. Implement external receipt signing/verification.
G8. Run adversarial and recovery integration tests.
G9. Complete independent security review.
G10. Obtain explicit production authorization.

No gate is implied complete by this document.

## 12. Open decisions

REVIEW_REQUIRED:

- Hosting and administrative organization.
- Identity provider and workload credential type.
- Authority service authorization policy.
- Database hosting, ownership and privileges.
- Transaction isolation and recovery semantics.
- Evidence storage and provenance trust roots.
- Trusted time and drift monitoring.
- Signing service, algorithm and verification roots.
- Audit retention and immutable receipt semantics.
- Branch protection or repository ruleset policy.

These decisions must not be silently inferred from
the current test environment.

## 13. Explicit non-goals

This phase does not:

- Deploy any authority service.
- Authenticate a real workload identity.
- Grant a production approval.
- Provision keys or credentials.
- Execute a production compare-and-swap.
- Advance any trusted authority state.
- Modify BIST production.
- Enable US live ingestion, scheduling or publishing.

FINAL STATUS: CONTRACT PROPOSAL ONLY.
