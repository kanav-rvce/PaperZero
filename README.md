# PaperZero — Zero-Trust Examination Paper Generation & Secure Controlled Release

A database-centric prototype (DBMS Experiential Learning project, evolved from SIH26207). **PostgreSQL is the
source of truth and the enforcement point**: lifecycle rules, immutability, audit hash-chain, row-level security,
threshold authorisation and concurrency control live in the database; FastAPI, React and the AI modules sit around it.

> *No individual should possess enough information to reconstruct the final paper before its authorised release.*

| | |
|---|---|
| Database | PostgreSQL 16 — **40 tables, 59 FKs, 54 triggers, 22 RLS policies, 115 indexes, 9 views + 5 materialized views**, 7 DB roles |
| Backend | FastAPI · SQLAlchemy 2 (engine/session, SQL-first) · Alembic · psycopg 3 · Argon2id · JWT · `cryptography` |
| Frontend | React 18 · TypeScript · Vite · Tailwind · TanStack Query · React Hook Form + Zod · Recharts · Framer Motion |
| Tests | **116 backend** (74 DB, 35 API, 6 concurrency, 1 full-lifecycle E2E) · **10 Vitest** · **4 Playwright** — all passing |

## Quick start (macOS / Linux, PostgreSQL 16 running locally, Node 20+, Python 3.11+)

```bash
cd paperzero/backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python scripts/db_setup.py --reset     # create DB + roles + schema/functions/triggers/views/indexes/RLS  (needs a superuser; default: your OS user)
python -m app.seed                     # ~10 s: 22 users, 132+ questions, reviews, access logs, alerts, 5 exams (1 released)
uvicorn app.main:app --port 8000       # API  → http://localhost:8000/docs

cd ../frontend && npm install && npm run dev   # UI → http://localhost:5173
```
Alternative schema install via migrations: `PZ_MIGRATE_URL=postgresql+psycopg:///paperzero alembic upgrade head` (baseline migration applies `database/*.sql`).
`docker-compose.yml` is provided but was **not run** in the build environment (no Docker available).

### Demo accounts
On the sign-in page open **Demo accounts** and pick one: username and password fill in automatically.

| user | role | try |
|---|---|---|
| `admin` | ADMIN | dashboard, users, assign reviewers, DB analytics |
| `auth1`, `auth2` | EXAM_AUTHORITY | create exams, blueprints, generate candidates, final selection |
| `setter1`…`setter5` | SETTER (`setter4`, `setter5` are also REVIEWER → role switcher) | author questions |
| `reviewer1`…`reviewer8` | REVIEWER | review assigned questions only |
| `auditor1`, `auditor2` | AUDITOR | audit explorer, security ops, verify ledger |
| `release1`…`release4` | RELEASE_AUTHORITY | 3-of-4 authorisation (simulated palm-vein step) |

`reviewer5` is intentionally **locked** (seeded brute-force scenario); `reviewer6` is the seeded "bulk harvesting" insider.

| username | password |
|---|---|
| `admin` | `Admin@Orbit41` |
| `auth1` | `Exam@Falcon27` |
| `auth2` | `Exam@Heron58` |
| `setter1` | `Setter@Maple14` |
| `setter2` | `Setter@Cedar62` |
| `setter3` | `Setter@Birch39` |
| `setter4` | `Setter@Aspen85` |
| `setter5` | `Setter@Willow23` |
| `reviewer1` | `Review@Quartz71` |
| `reviewer2` | `Review@Topaz46` |
| `reviewer3` | `Review@Onyx93` |
| `reviewer4` | `Review@Amber18` |
| `reviewer5` | `Review@Coral54` |
| `reviewer6` | `Review@Jade37` |
| `reviewer7` | `Review@Opal82` |
| `reviewer8` | `Review@Pearl65` |
| `auditor1` | `Audit@Granite29` |
| `auditor2` | `Audit@Basalt76` |
| `release1` | `Release@Comet12` |
| `release2` | `Release@Nova47` |
| `release3` | `Release@Lunar83` |
| `release4` | `Release@Solar56` |

Existing database created with the old shared password? Run `python scripts/set_demo_passwords.py` from `backend/` (keeps all data).

## Tests
```bash
cd backend && pytest                              # builds paperzero_test / paperzero_e2e databases itself
cd frontend && npm test                           # Vitest
cd frontend && npx playwright install chromium && npx playwright test   # needs API on :8000 and Vite on :5173 with the seeded DB
```

## Repository map
`database/` SQL (roles, schema, functions, triggers, views, indexes, seed, security/RLS, `demo_queries.sql`, `perf_demo.sql`) ·
`backend/app/` (api, core, services, ai, db, schemas, seed, tests) · `backend/alembic/` · `frontend/src/` · `docs/` (all deliverables, screenshots).

## Documentation
[architecture](docs/architecture.md) · [ER diagram](docs/er_diagram.md) · [database design](docs/database_design.md) · [normalization](docs/normalization.md) ·
[security model](docs/security_model.md) · [API](docs/api_documentation.md) · [testing](docs/testing.md) · [user manual](docs/user_manual.md) ·
**[DBMS EL evaluation guide](docs/dbms_el_guide.md)**

## Honest scope notes
* Threshold approval, AES-GCM packaging and Shamir key sharing are real code, but **key-share custody is simulated** (files in `backend/.keystore/`) — not an HSM and not distributed threshold decryption.
* The palm-vein factor is a **development adapter that simulates a result**; no biometric data is collected. The hardware-key interface is a documented stub.
* "AI" services are deterministic local implementations (constraint search, TF-IDF, rule/pattern solver). An external LLM can plug into `ai/provider.py`; none is required and none can alter keys, approvals or releases.
* Exposure/risk thresholds are prototype values, not validated national-exam standards. Graph/ML signals are advisory and never proof of collusion.
