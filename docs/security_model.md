# Security model

## Threat → control matrix
| Threat (spec §1.1) | Control | Where / evidence |
|---|---|---|
| Setter reads others' questions | RLS `can_view_question`; column grants | `security.sql`; `test_setter_sees_only_own_questions`, API 404 test |
| Excess access by an expert | stage-scoped RLS: reviewer sees an item only while *their* stage is active; blind review (no `creator_id`/`created_by` column privilege) | `test_rls_*`, `test_full_lifecycle_via_api…` |
| Reviewer collusion | randomised assignment with proof; distinct reviewers per stage (`UNIQUE(cycle,reviewer)`); different institution; declared-relationship check; co-assignment z-score + reciprocal detection | `review_service`, `security_service.graph` |
| Unauthorised modification | immutable versions (trigger), content hash, Ed25519 signature, optimistic lock | `test_versions_are_immutable` |
| Leakage / harvesting | exposure score, ACCESS_BURST rule, out-of-scope alerts, honeypot question, per-view watermark tokens | seeded scenarios; `test_security_alerts_cover_seeded_scenarios` |
| Predictable allocation | commit-reveal + HMAC-DRBG, rejection sampling; secret seed sealed, never returned | `randomization_service`, `test_randomization_records_are_verifiable` |
| Insider admin | admin/auditor roles have **no** privilege on question text, options, answer keys, password hashes, sealed seeds, package ciphertext | `test_admin_cannot_read_question_text_or_password_hash` |
| No traceability | every domain change emits exactly one hash-chained audit event; domain event types cannot be forged by the app tier (`app_log_event` allow-list) | `test_app_cannot_forge_domain_audit_events` |
| Manual errors | blueprint validation, 7 validators, DB-enforced composition | `run_paper_constraint_validation` |
| Disclosure at distribution | per-centre AES-256-GCM packages; key only as Shamir shares; release requires t signed approvals | `authorization_service` |

## Audit integrity
`event_hash = SHA256(prev_hash | id | user | type | entity | ts | metadata)`. Appends are serialised by an advisory lock so id order equals chain order. `verify_audit_chain()` recomputes everything. Every ~batch, `seal_ledger_block()` builds a binary Merkle tree over event hashes and links blocks `block_hash = SHA256(no | prev | root | range | count)`.
Attack ladder demonstrated in tests:
1. `UPDATE/DELETE/TRUNCATE` → refused by trigger (and no privilege).
2. Superuser disables the trigger and edits a row → `verify_audit_chain()` fails at that id.
3. Attacker also **recomputes the whole chain** → chain verifies, but `verify_ledger()` fails because sealed Merkle roots differ (`test_full_chain_rewrite_is_caught_by_merkle_ledger`).
4. Remaining gap: rewriting chain *and* ledger needs the external anchor of block hashes (see backup section).

## Cryptography
Argon2id passwords · JWT (HS256, server-side session table so logout/lock revokes immediately) · Ed25519 signatures on question versions, reviews and authorisations (private keys outside the DB) · Fernet-sealed answer keys and seeds · AES-256-GCM release packages with AAD `exam:<id>:centre:<code>` · Shamir (t,n) over GF(2⁵²¹−1).

## Simulations & limitations (stated plainly)
* **Key custody is simulated.** Shares and private keys are files in `backend/.keystore`; the API process can read them. Real deployments need HSMs/hardware tokens and genuinely separate custodians; the t-of-n *approval* is database-enforced, the *key reconstruction* is not distributed.
* **Palm-vein is simulated** (`SIMULATED-PALM-OK:<id>`); no biometrics are captured. `HardwareKeyAdapter` is an unimplemented interface for WebAuthn/FIDO2.
* **`paperzero.user_id` is a session GUC set by the trusted API tier.** A party holding raw DB credentials of a non-superuser role could set it themselves. Production: per-user DB roles or signed context.
* Randomness parties run in one process; production needs independent entropy sources (HSM, drand).
* The browser cannot prevent photography/memorisation; watermarks/canaries only make leaks *attributable*.
* Exposure and risk thresholds are prototype values. ML (IsolationForest) is advisory; statistical overlap is not proof of collusion.
* The controlled-release timing window (`release_not_before`) is enforced; time-lock beyond that is out of scope.
