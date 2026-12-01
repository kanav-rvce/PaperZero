# Testing

| Suite | Count | Command | What it proves |
|---|---|---|---|
| `test_database.py` | 74 | `cd backend && pytest app/tests/test_database.py` | PK/UNIQUE/FK/CHECK, composite FK, triggers (immutability, state machine, conflicts, workflow), functions (atomic creation, versioning, optimistic lock, hash recompute), views/matviews, audit append-only + chain + Merkle ledger tamper detection, exposure maths and thresholds, RLS and column privileges for every DB role, index existence/use |
| `test_api.py` | 35 | `pytest app/tests/test_api.py` | authN/lockout/logout, RBAC (403 matrix + audited denials), validation (422), question lifecycle through the API with stage-scoped visibility, answer-key non-disclosure, version history & stale-update conflict, exam blueprint/generation/selection, second-factor, threshold authorisation, no double release, audit filters/verify/proofs, insider risk, canary reports, analytics, curated SQL panel |
| `test_concurrency.py` | 6 | `pytest app/tests/test_concurrency.py` | two officials authorising simultaneously (threshold transition happens once), same authority twice (one wins), parallel `execute_release` (exactly one), authorisation after release rejected, parallel review submission (no double approval), audit chain valid under 60 parallel writes |
| `test_e2e.py` | 1 | `pytest app/tests/test_e2e.py` | the 12-step scenario from an **empty database** through the API (users → questions → hashes → random assignment → reviews → approval → exposure → candidates → AI validation → t-of-n authorisation → release → audit lifecycle + ledger verification + randomisation replay) |
| Vitest | 10 | `cd frontend && npm test` | login validation/errors, protected routes, role-specific navigation, question creation (client validation then payload), review validation, error state rendering, candidate generation UI |
| Playwright | 4 | `npx playwright test` | real browser: login failure + route guards, dashboard from live DB, setter creates a question, DB-intelligence SQL panel; writes `docs/screenshots/*.png` |

Isolation: the Python suite builds `paperzero_test` (fully seeded, same seed as the demo) and `paperzero_e2e` itself and never touches `paperzero`. Pure-SQL tests run inside a transaction that is always rolled back.
Bugs found *by* these tests and fixed: a deadlock between the request transaction and a second system transaction on the audit lock; dual-role users receiving the setter view (creator id + answer key) of a question they only review; release authorities unable to read the selected paper's hash; unassociated form labels (accessibility).
Not covered: Docker Compose (not runnable here), load/performance testing beyond `perf_demo.sql`, multi-node PostgreSQL.
