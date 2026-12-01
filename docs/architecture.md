# Architecture

## 1. Abstract
PaperZero demonstrates how a relational database can enforce examination integrity end to end: cryptographically identified, versioned questions; a database-enforced review state machine; randomised reviewer fragmentation; a tamper-evident audit ledger; constraint-based paper assembly with independent AI checks; verifiable random selection; and t-of-n release authorisation with concurrency control. The DBMS is the central component; AI, cryptography and the UI support it.

## 2. Problem statement & existing system
Manual paper preparation (create → review → assemble → store → distribute → examine) exposes insider threats: over-privileged experts, collaborating reviewers, silent edits, predictable allocation, administrators who can read everything, no traceability, and leakage during distribution. Typical systems rely on application-level checks and trust the database administrator.

## 3. Proposed system
Zero-trust: *no single actor can reconstruct the paper*. Controls: per-user cryptographic identities (Ed25519), per-question SHA-256 identity, immutable versions, hash-chained audit with Merkle roots, randomised assignment with commit-reveal proof, row-level security, exposure scoring, insider-risk monitoring, constraint-based candidates, multi-candidate verification, verifiable random final selection, t-of-n authorisation.

## 4. Layers
| Layer | Technology | Responsibility |
|---|---|---|
| Presentation | React/TS | role-based dashboards; never the only control |
| Application | FastAPI | authN (Argon2id, JWT + server-side session), RBAC, validation, orchestration, AI services |
| **DBMS** | PostgreSQL 16 | schema, constraints, triggers, SECURITY DEFINER functions, RLS, views, audit chain, locking |
| Security | `cryptography`, pgcrypto | hashes, signatures, sealing, Shamir, AES-GCM |
| Intelligence | scikit-learn, rules | assembler, solver, ambiguity, similarity, exposure assistant |

```
Browser ──JWT──▶ FastAPI ──(per request) SET LOCAL ROLE paperzero_<role>; set_config('paperzero.user_id')──▶ PostgreSQL
                    │                                        │  GRANT + column privileges + RLS apply to the ACTING user
                    └── system services (assembly, AI solver, auth) run as paperzero_owner after RBAC checks
```
**Request model.** `paperzero_app` is the only LOGIN role used by the API (NOINHERIT). Each request opens one transaction, runs `SET LOCAL ROLE` to the role matching the user's acting capacity (multi-role users choose via `X-Acting-Role`) and sets `paperzero.user_id`. Writes happen exclusively through SECURITY DEFINER functions; no role has INSERT/UPDATE/DELETE on any table.

## 5. Data flow
```mermaid
flowchart LR
  S[Setter] -->|create_question: hash+sig+sealed key| Q[(questions / versions)]
  Q -->|submit_question → identity verify| IV[IDENTITY_VERIFIED]
  IV -->|assign_reviewers + randomization record| R[3 stages, 3 distinct reviewers]
  R -->|submit_review → trigger| AP[APPROVED]
  AP -->|release_to_vault + exposure gate| V[AVAILABLE_FOR_EXAMINATION]
  V --> G[assembler: constraint search] --> C[candidate papers + paper_questions]
  C --> VAL[DB validators + AI validators] --> F[VALID candidates]
  F -->|commit-reveal random selection| FP[final paper, sealed per centre]
  FP -->|t-of-n signed authorisations| AU[AUTHORIZED] -->|execute_release| RL[RELEASED]
  Q & R & C & AU -.every step.-> A[(audit_logs hash chain → Merkle blocks)]
```

## 6. Functional requirements (implemented)
FR1 authentication/session/lockout · FR2 role-based access (API + DB) · FR3 question CRUD with immutable versions · FR4 strict lifecycle · FR5 randomised assignment & conflict rules · FR6 reviews & approvals · FR7 exposure scoring & quarantine · FR8 insider-risk, alerts, canaries · FR9 blueprints, candidates, validation · FR10 verifiable random selection · FR11 threshold authorisation & release · FR12 audit explorer, ledger verification · FR13 DB analytics & curated SQL panel.

## 7. Non-functional requirements
Integrity (ACID, constraints), confidentiality (RLS, column privileges, sealing), accountability (hash chain), concurrency safety (row locks, advisory lock, optimistic versions), runnable locally without paid services, explainability of scores, test coverage (see testing.md), responsive UI.

## 8. Key design decisions
* **Database-first, SQL-first.** SQLAlchemy provides the engine/session; queries are explicit SQL. Alembic's baseline migration applies `database/*.sql` (autogenerate from ORM models cannot express triggers/RLS/privileges). This is a deliberate trade-off.
* **Answer keys never leave sealed form.** Fernet ciphertext in `question_answer_keys`, no table privilege for any role; only `reviewer_answer_ciphertext` (stage-scoped, audited) and the owner-only system function can read it.
* **Administrators are not trusted with content.** Admin/auditor roles have no column privilege on `question_text` and no grant on options or keys.
* **One advisory lock (727001) serialises audit appends**; ids are drawn *inside* the lock so id order = chain order = commit order. Consequence: operations that write audit events must not hold that lock while another transaction waits for it — a deadlock found and fixed during testing (`submit_question` now verifies identity inside one transaction).
* **Seed clock.** `pz_now()` lets a trusted seeding session back-date data; it is ignored for any other session user.
