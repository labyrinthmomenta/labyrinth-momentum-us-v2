# A6c.46 — External Authority G1/G2 Decision Register

Status: PROPOSED — REVIEW_REQUIRED — NOT APPROVED

No independent authority has been deployed.
No production trust root has been established.

Related contracts:
- A6C36_EXTERNAL_AUTHORITY_TRUST_MODEL.md
- A6C37_EXTERNAL_AUTHORITY_ARCHITECTURE_ADR.md
- A6C42_EXTERNAL_AUTHORITY_IMPLEMENTATION_GATES.md
- A6C45_AUTHENTICATION_AUTHORIZATION_INTERFACE_PROPOSAL.md

## 1. Purpose

Create an explicit decision register for G1 ownership
and G2 request/decision/receipt contracts.

This is an architecture planning artifact, not
deployment approval or authorization evidence.

## 2. Verified engineering baseline

- A6c.43: caller-controlled authority claims denied.
- A6c.44: principal and policy claims denied.
- A6c.45: proposed interface document recorded.
- Offline baseline: 618 passed, 13 skipped.
- Trusted head: GENESIS.
- US status: BOOTSTRAP_ONLY.
- Production and publication: DISABLED.

These facts do not establish real external authority.

## 3. Candidate architecture

Preferred candidate for evaluation:

Trading client
    |
    | Untrusted operation proposal
    v
Independent authority service
    |
    +-- Independent workload identity verifier
    |
    +-- Authority-owned deny-by-default policy
    |
    +-- Separately administered PostgreSQL
    |
    +-- Independently controlled evidence store
    |
    +-- External KMS/HSM signing service
    |
    +-- Protected audit and recovery records

All components above are candidate interfaces.

The existing disposable PostgreSQL CI database is
not a deployed or independently protected authority.

No hosting vendor or service operator is selected.

## 4. G1 — Ownership decision register

Every item starts in REVIEW_REQUIRED status.

| ID | Decision | Candidate direction | Status |
|---|---|---|---|
| G1-01 | Service hosting | Separate deployment boundary | REVIEW_REQUIRED |
| G1-02 | Service operator | Independent administration | REVIEW_REQUIRED |
| G1-03 | Identity trust | Externally verified workload identity | REVIEW_REQUIRED |
| G1-04 | Policy ownership | Server-side least-privilege policy | REVIEW_REQUIRED |
| G1-05 | Protected state | Separately administered PostgreSQL | REVIEW_REQUIRED |
| G1-06 | Evidence custody | Independent immutable evidence store | REVIEW_REQUIRED |
| G1-07 | Time and replay | Authority clock and durable nonce store | REVIEW_REQUIRED |
| G1-08 | Signing ownership | External KMS/HSM trust root | REVIEW_REQUIRED |
| G1-09 | Audit operations | Durable retention and tested recovery | REVIEW_REQUIRED |
| G1-10 | Repository controls | Reviewed changes and enforced CI | REVIEW_REQUIRED |

The concrete provider, administrator, ownership
evidence, approval identity and decision date are
unassigned for every item.

Candidate direction does not equal selection.

G1 status: OPEN — NOT APPROVED.

## 5. G1 — Evidence required for approval

Before G1 can close, record for each decision:

- Selected technical mechanism or provider.
- Administrative owner independent from client.
- Credential and secret ownership boundary.
- Access-control enforcement mechanism.
- Operational recovery responsibility.
- Evidence of configuration or deployment.
- Independent review and approval record.

No client developer assertion alone can substitute
for independent ownership and controls.

## 6. G2 — Request contract candidate

The untrusted client may propose:

- Contract version.
- Decision request identity.
- Operation identity.
- Market and stream.
- Proposed operation type.
- Expected protected-state identity.
- Expected authority generation.
- Candidate checkpoint and manifest identities.
- Proposed evidence identities.
- Request nonce and validity claims.

The client may not supply trusted authentication,
server policy, current authority state or trusted UTC.

All fields are contract candidates, not final schemas.

G2 request schema: NOT FROZEN.

## 7. G2 — Decision contract candidate

A future independently produced decision may bind:

- Authenticated principal identity and provenance.
- Authority identity.
- Evaluated operation and request identities.
- Authority-controlled policy identifier/version.
- Policy effect and reason.
- Verified market, scope and stream.
- Current authoritative state and generation.
- Verified evidence identities.
- Authority-controlled evaluation timestamp.

Authentication must not imply authorization.

An internal policy evaluation must not be treated
as a committed protected-state transaction.

G2 decision schema: NOT FROZEN.

## 8. G2 — Receipt contract candidate

A future independently verifiable receipt may bind:

- Receipt contract version.
- Authority identity and signing key reference.
- Transaction, request and operation identities.
- Authenticated principal and policy version.
- Before/after protected-state identities.
- Previous and committed generation.
- Durable transaction outcome.
- Authority-controlled timestamp.
- Verifiable external signature or trust chain.

A local SHA-256 digest is not a signature.

Signing failure after a successful database commit
must not be represented as transaction rollback.

Receipt recovery must reference the independently
verified durable transaction result.

G2 receipt schema: NOT FROZEN.

## 9. G2 — Canonicalization and replay decisions

The following remain OPEN:

- Contract versioning and upgrade compatibility.
- Canonical serialization and digest rules.
- Field types, limits and unknown-field handling.
- Request identity and operation identity binding.
- Nonce format, uniqueness and retention.
- Trusted UTC validity window and clock tolerance.
- Retry semantics after lost responses.
- Concurrent duplicate and conflicting operations.
- Signing algorithm, key ID and trust-chain rules.
- Receipt verification and recovery procedure.

No algorithm or credential format is approved here.

## 10. Failure and adversarial behavior

Required future tests include:

- Forged identity and self-reported administrator.
- Invalid issuer, audience, subject or credential.
- Expired or revoked workload identity.
- Caller-supplied policy and wildcard privilege.
- Cross-stream or cross-market escalation.
- Stale protected generation.
- Reused or conflicting nonce.
- Concurrent duplicate operation requests.
- Missing or modified independent evidence.
- Unavailable identity provider or policy store.
- Database unavailability and interrupted CAS.
- Successful commit with lost client response.
- Successful commit followed by signing failure.
- Invalid, missing or tampered external receipt.

All unresolved conditions must fail closed.

## 11. Approval and separation of duties

G1 and G2 cannot be closed by a successful
local test run or document-only commit.

Future approval records must identify:

- Decision owner.
- Independent security reviewer.
- Selected architecture and rationale.
- Risks and rejected alternatives.
- Supporting evidence and verification.
- Review date and approved contract version.

Approval record status: NOT ESTABLISHED.

The trading client cannot approve its own
production authority or trusted-head advancement.

## 12. Gate status and next actions

G1: OPEN — ownership and trust-root selection.
G2: OPEN — request/decision/receipt contract freeze.
G3: OPEN — strict policy interface review.
G4: NOT IMPLEMENTED — authenticated authority service.
G5: TEST MODEL ONLY — protected transaction backend.
G6: NOT IMPLEMENTED — independent evidence verification.
G7: NOT IMPLEMENTED — external signing/verification.
G8: NOT COMPLETE — adversarial integration tests.
G9: NOT COMPLETE — independent security review.
G10: NOT APPROVED — production authorization.

Next engineering action:

Review the candidate decisions, choose actual
independent ownership and infrastructure controls,
then freeze versioned G2 contracts only after review.

No gate becomes complete automatically.

BIST V2.0.1 production remains unchanged.
US production, scheduling and publication remain
disabled. Trusted head remains GENESIS.
