# PaperZero

**Zero-trust examination paper generation and controlled release, enforced by the database.**

![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)

Exam paper leaks often come from insiders: someone with too much access, reviewers who collude, or an edit nobody can trace. PaperZero is a full-stack prototype built around one rule:

> No individual should possess enough information to reconstruct the final paper before its authorised release.

The rule is enforced inside PostgreSQL, so application code is never the only line of defence.

**Contents:** [Problem](#the-problem) · [Highlights](#highlights) · [Architecture](#architecture) · [Workflow](#workflow) · [Database design](#database-design) · [Security](#security) · [Concurrency and performance](#concurrency-and-performance) · [Features](#features-by-role) · [Setup](#getting-started) · [Testing](#running-tests) · [Limitations](#scope-and-limitations)

![Audit explorer verifying the hash-chained log](docs/screenshots/07-audit.png)

## The problem

Conventional paper setting (create → review → assemble → store → distribute) often relies on application-level checks and fully trusts anyone with database access.

| Threat | PaperZero's response |
|---|---|
| An administrator can read every question and answer | Column privileges deny admin and auditor roles any access to question text or keys |
| The same people keep reviewing each other's work | Random assignment, conflict-of-interest rules and a reviewer relationship graph |
| A question or key is edited after approval | Immutable versions, SHA-256 content hashes and Ed25519 signatures |
| Someone predicts or chooses the reviewer or final paper | Commit-reveal randomness that an auditor can replay |
| Nobody can prove who saw or changed what | Hash-chained audit log sealed with Merkle roots |
| One person holds the readable paper early | Per-centre encryption and *t*-of-*n* release approval |

## Highlights

- **Least privilege in the database.** Each API request runs under the acting user's PostgreSQL role. Row-level security and column privileges limit what that role can read, and writes go through `SECURITY DEFINER` functions. Admin and auditor roles cannot read question text or answer keys.
- **Tamper-evident audit trail.** Events are hash-chained and sealed into Merkle-tree blocks. Tests show that even a full rewrite of the chain is detected by the sealed roots.
- **Threshold release.** A paper is released only after *t* of *n* officials (for example 3 of 4) sign approvals. Packages are encrypted with AES-256-GCM and the key is split with Shamir's secret sharing.
- **Verifiable randomness.** Reviewer assignment and final paper selection use commit-reveal with HMAC-DRBG, so each draw can be checked afterwards.
- **Safe under concurrency.** Row locks, an advisory lock and optimistic versioning stop double submissions, double releases and out-of-order audit entries.
- **Insider-threat detection.** Exposure scoring, access-burst alerts, honeypot questions, watermark tokens and reviewer collusion graphs.

## By the numbers

| Area | Details |
|---|---|
| Database | 40 tables · 59 foreign keys · 54 triggers · 22 RLS policies · 115 indexes · 9 views · 5 materialized views |
| Backend tests | 116: database, API, concurrency and a full-lifecycle end-to-end scenario |
| Frontend tests | 10 Vitest tests and 4 Playwright tests |
| API | 60 REST endpoints |
| Roles in the app | Admin, Exam Authority, Setter, Reviewer, Auditor, Release Authority |

## Architecture

```mermaid
flowchart LR
    UI["React + TypeScript"] -->|JWT| API["FastAPI<br/>auth · RBAC · validation"]
    API -->|SET LOCAL ROLE per request| DB[("PostgreSQL 16<br/>constraints · triggers · RLS<br/>functions · audit chain")]
    API --- SVC["Paper assembly and checks<br/>scikit-learn · rules"]
```

### How a request is secured

1. The API connects to PostgreSQL as `paperzero_app`, a `NOINHERIT` role with no table rights of its own.
2. After verifying the token and server-side session, it opens one transaction.
3. It switches to the acting user's role:

   ```sql
   SET LOCAL ROLE paperzero_reviewer;
   SELECT set_config('paperzero.user_id', '9', true);
   ```

4. Grants, column privileges and row-level security now apply to that user.
5. Application roles have no direct `INSERT`, `UPDATE` or `DELETE`. Writes go through functions that check the rules.

Trusted internal services (login, paper assembly, validators) run as the owner role, only after the API's role check.

## Workflow

### Question-to-release lifecycle

```mermaid
flowchart LR
    A["Author<br/>hash + sign"] --> B["Review<br/>3 stages, 3 reviewers"]
    B --> C["Vault<br/>exposure check"]
    C --> D["Candidate papers<br/>blueprint constraints"]
    D --> E["Random final<br/>selection"]
    E --> F["t-of-n<br/>approval"]
    F --> G["Release"]
```

### Question state machine

Allowed transitions are stored as data and checked by a trigger.

```mermaid
stateDiagram-v2
    [*] --> DRAFT
    DRAFT --> SUBMITTED
    SUBMITTED --> IDENTITY_VERIFIED: hash and signature check
    IDENTITY_VERIFIED --> TECHNICAL_REVIEW: reviewers assigned
    TECHNICAL_REVIEW --> SUBJECT_REVIEW: approve
    SUBJECT_REVIEW --> DIFFICULTY_REVIEW: approve
    DIFFICULTY_REVIEW --> APPROVED: approve
    APPROVED --> AVAILABLE_FOR_EXAMINATION: exposure gate
    TECHNICAL_REVIEW --> REVISION_REQUIRED: request changes
    TECHNICAL_REVIEW --> REJECTED: reject
    REVISION_REQUIRED --> DRAFT: new version
    AVAILABLE_FOR_EXAMINATION --> QUARANTINED: critical exposure
```

Subject and difficulty reviewers can also reject or request changes.

### Paper validation

Candidate papers are generated in one transaction, then checked by seven validators. A paper is `VALID` only when all seven pass.

| Validator | Run by | Checks |
|---|---|---|
| Composition | Database | Question count, marks and blueprint rules |
| Answer integrity | Database | Stored hashes still match content and key |
| Exposure | Database | Within the exam's exposure limit |
| Duplicates | Database | No question appears twice |
| Similarity | Service | No near-identical pair (TF-IDF cosine similarity) |
| Solver | Service | Independently solved answer agrees with the key |
| Ambiguity | Service | No unclear wording or equivalent options |

## Database design

The core schema is normalized to BCNF, with a few documented denormalizations for read speed; see [normalization](docs/normalization.md) and the [ER diagram](docs/er_diagram.md).

| Area | Main tables |
|---|---|
| Identity and access | `users`, `roles`, `user_roles`, `institutions`, `authentication_sessions` |
| Question bank | `questions`, `question_versions`, `question_options`, `question_answer_keys` |
| Review | `review_cycles`, `review_assignments`, `review_records`, `randomization_records` |
| Examination and release | `examinations`, `exam_blueprints`, `candidate_papers`, `release_authorizations`, `release_packages` |
| Audit and ledger | `audit_logs`, `merkle_roots`, `ledger_blocks` |
| Security monitoring | `question_access_logs`, `security_alerts`, `canary_tokens`, `insider_risk_scores` |

**DBMS concepts used:** keys and constraints, joins and nested queries ([demo_queries.sql](database/demo_queries.sql)), views and materialized views, stored functions, triggers, transactions, locking, indexing, roles and row-level security.

## Security

| Layer | Control |
|---|---|
| Authentication | Argon2id hashes, revocable JWT sessions, lockout after 5 failed attempts |
| API | Role check on every route; denied attempts are audited |
| Database | Grants, column privileges, row-level security |
| Data | Answer keys stored only as ciphertext |
| Integrity | SHA-256 content hashes, Ed25519 signatures, immutable versions |

### Tamper-evident audit ledger

```
event_hash = SHA256(prev_hash | id | user | event | entity type | entity id | timestamp | metadata)
block_hash = SHA256(block number | previous block hash | Merkle root | first id | last id | count)
```

| Attack | Result |
|---|---|
| Edit or delete a log row | Refused by trigger and privileges |
| Disable the trigger, then edit a row | `verify_audit_chain()` reports the first bad row |
| Recompute the whole hash chain | `verify_ledger()` finds a Merkle root mismatch |
| Rewrite both chain and ledger | Not detected; needs external anchoring (future work) |

### Release cryptography

- One 256-bit key per examination, with the paper encrypted by AES-256-GCM separately for each centre.
- The key is split with Shamir secret sharing, implemented over GF(2^521 − 1).
- Each approval carries an Ed25519 signature over the exam, authority, paper hash and decision.

### Insider-risk monitoring

Each question gets an exposure score from 0 to 100 based on viewers, access frequency, unusual access and alerts. Critical approved questions are quarantined automatically. A separate user risk score weighs access bursts, out-of-scope requests, unusual collaboration, failed logins and device changes.

## Concurrency and performance

- `SELECT ... FOR UPDATE` serialises simultaneous reviews, approvals and releases.
- A transaction-level advisory lock keeps audit IDs in the same order as the hash chain.
- A `row_version` column provides optimistic locking for question edits.
- Concurrency tests confirm that exactly one parallel release succeeds and that the audit chain stays valid under parallel writes.

**Indexing benchmark** on 500,000 synthetic rows ([perf_demo.sql](database/perf_demo.sql), `EXPLAIN ANALYZE`, on a development Mac):

| Query | Before | After |
|---|---|---|
| One user's accesses in a time window | Sequential scan, ~35 ms | Composite index (index-only scan), ~0.04 ms |
| Out-of-scope rows (about 2%) | Sequential scan, ~33 ms | Partial index, ~10 ms |

### Problems found and fixed through testing

- **Deadlock on the audit lock** between a request transaction and a second system transaction; question submission now verifies identity in a single transaction.
- **Data leak for dual-role users**, who received the setter view (including the answer key) of a question they were only meant to review.
- **Over-restrictive access** that stopped release authorities from reading the selected paper's hash.

## Features by role

| Role | Can do | Cannot do |
|---|---|---|
| Admin | Manage users, assign reviewers, view security and analytics | Read question text or answer keys |
| Exam Authority | Create blueprints, generate candidates, trigger final selection | Read question text or answer keys |
| Setter | Create, revise and submit their own questions | See other setters' questions |
| Reviewer | Review assigned questions during the active stage | See the author or unassigned questions |
| Auditor | Inspect audit trail and alerts, verify hashes and random draws | Change workflow data |
| Release Authority | Approve release; read the paper after release | See it before release or vote twice |

The interface also includes an operations dashboard, security operations console, audit explorer with Merkle inclusion proofs, and a database analytics page with a read-only SQL demonstration panel.

## API

A REST API with 60 endpoints, covering authentication, users, questions, reviews, examinations, releases, security, audit and analytics. Interactive documentation is served at `/docs`; see also the [API reference](docs/api_documentation.md). Database rule violations are returned as HTTP 403, 409 or 422 errors.

## Tech stack

| Layer | Technologies |
|---|---|
| Database | PostgreSQL 16, PL/pgSQL, row-level security, pgcrypto |
| Backend | FastAPI, SQLAlchemy 2 (SQL-first), Alembic, psycopg 3 |
| Security | Argon2id, JWT with server-side sessions, Ed25519, AES-256-GCM, Shamir secret sharing |
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, React Hook Form, Zod, Recharts |
| Analysis | scikit-learn (TF-IDF, IsolationForest), constraint search, rule-based solver |
| Testing | pytest, Vitest, Playwright |

## Screenshots

**Reviewer relationship graph:** highlights reciprocal reviews and unusual co-assignments.

![Reviewer relationship graph](docs/screenshots/06-reviewer-graph.png)

<details>
<summary><b>Operations dashboard</b></summary>

![Operations dashboard](docs/screenshots/02-dashboard.png)
</details>

<details>
<summary><b>Database analytics</b></summary>

![Database analytics](docs/screenshots/09-database-intelligence.png)
</details>

## Getting started

**Prerequisites:** PostgreSQL 16 running locally (with superuser access), Python 3.11+, Node.js 20+. Instructions are for macOS and Linux.

```bash
git clone https://github.com/kanav-rvce/PaperZero.git
cd PaperZero/backend

python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python scripts/db_setup.py --reset    # creates the database, roles, schema, triggers and policies
python -m app.seed                    # loads synthetic demo data
uvicorn app.main:app --port 8000      # API docs at http://localhost:8000/docs
```

In a second terminal:

```bash
cd PaperZero/frontend
npm install
npm run dev                           # http://localhost:5173
```

On the sign-in page, open **Demo accounts** and pick a role to fill in its credentials.

<details>
<summary><b>Demo roles and what to try</b></summary>

| User | Role | Try |
|---|---|---|
| `admin` | Admin | Dashboard, users, reviewer assignment, database analytics |
| `auth1`, `auth2` | Exam Authority | Create exams and blueprints, generate and select papers |
| `setter1` – `setter5` | Setter | Author questions (`setter4` and `setter5` can also review) |
| `reviewer1` – `reviewer8` | Reviewer | Review assigned questions only |
| `auditor1`, `auditor2` | Auditor | Audit explorer, security operations, ledger verification |
| `release1` – `release4` | Release Authority | 3-of-4 release authorisation |

The demo data includes two security scenarios: `reviewer5` is locked after a brute-force attempt, and `reviewer6` is an insider harvesting questions in bulk.

Passwords are defined in [`demo_accounts.py`](backend/app/core/demo_accounts.py). They are for local demonstration only.
</details>

<details>
<summary><b>Other setup options</b></summary>

- **Alembic:** `PZ_MIGRATE_URL=postgresql+psycopg:///paperzero alembic upgrade head`
- **Docker:** a `docker-compose.yml` is included but has not been tested.
- **Updating an older database:** `python scripts/set_demo_passwords.py` sets per-user demo passwords and keeps your data.
</details>

## Running tests

| Suite | Tests | Covers |
|---|---|---|
| Database | 74 | Constraints, triggers, functions, views, tamper detection, row-level security |
| API | 35 | Authentication, role matrix, validation, lifecycle, release |
| Concurrency | 6 | Parallel approvals, releases, reviews and audit writes |
| End-to-end | 1 | Full lifecycle from an empty database |
| Vitest | 10 | Login, route protection, forms, error states |
| Playwright | 4 | Real-browser flows |

```bash
cd backend && pytest                  # builds its own test databases
cd frontend && npm test               # Vitest
cd frontend && npx playwright install chromium && npx playwright test   # needs the API and UI running on seeded data
```

## Project structure

```
database/       SQL: schema, functions, triggers, views, indexes, security policies
backend/app/    API routes, services, analysis modules, tests
backend/alembic Migrations
frontend/src/   React pages, components, charts
docs/           Design documents and screenshots
```

## Documentation

[Architecture](docs/architecture.md) · [ER diagram](docs/er_diagram.md) · [Database design](docs/database_design.md) · [Normalization](docs/normalization.md) · [Security model](docs/security_model.md) · [API](docs/api_documentation.md) · [Testing](docs/testing.md) · [User manual](docs/user_manual.md)

## Scope and limitations

This is an academic prototype using synthetic data, not a certified examination system.

- **Key custody is simulated.** Key shares are local files, not held in an HSM or by separate custodians.
- **The palm-vein step is simulated.** No biometric data is collected.
- **No large language model is used.** The analysis modules are deterministic algorithms and classical machine learning.
- **The database trusts the API for user identity.** Someone with raw database credentials could set the session's user ID.
- **Randomness parties run in one process.** Real deployments need independent sources.
- **Not load-tested,** and only single-node PostgreSQL has been used.
- **Risk thresholds are illustrative.** Collusion and anomaly signals are advisory, not proof.

## Future work

Hardware security modules and FIDO2 keys, per-user database identities, external anchoring of ledger blocks, independent randomness sources, embedding-based similarity, partitioned audit logs and replication.

## Background

Built as a DBMS Experiential Learning project, evolved from SIH26207.
