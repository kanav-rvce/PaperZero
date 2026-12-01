# API documentation
Interactive OpenAPI: `http://localhost:8000/docs`. All routes except login need `Authorization: Bearer <jwt>`. Multi-role users may send `X-Acting-Role: SETTER|REVIEWER|…`. Errors: `{"detail": "...", "sqlstate": "..."}` — database rule violations map to **409** (`PZ:` rules, unique, FK, stale update), **403** (privilege), **422** (CHECK/validation). Lists accept `limit` (≤200) / `offset` and return `{items, total}`.

| Group | Endpoint | Roles | Notes |
|---|---|---|---|
| Auth | `POST /api/auth/login` · `POST /logout` · `GET /me` | any | lockout after 5 failures; sessions tracked |
| Users | `GET/POST /api/users` · `GET/PATCH /api/users/{id}` | ADMIN (GET also AUDITOR) | PATCH uses `expected_row_version` |
| Meta | `GET /api/meta/taxonomy` | any | subjects/topics/institutions |
| Questions | `GET/POST /api/questions` · `GET /{id}` · `POST /{id}/versions` · `POST /{id}/submit` · `GET /{id}/history` · `GET /{id}/exposure` | see below | lists never contain text/keys |
| Reviews | `GET /api/reviews/assigned|pending|history` · `POST /{assignment}/submit` · `POST /{assignment}/reveal-answer` · `POST /assign/{question}` · `GET /question/{id}` · `POST /{assignment}/reassign` · `POST /vault/{question}` | REVIEWER / ADMIN | reveal is audited, stage-limited |
| Examinations | `GET/POST /api/examinations` · `GET /{id}` · `PUT /{id}/blueprint` · `POST /{id}/generate-candidates` · `GET /{id}/candidates` · `GET /{id}/candidates/{pid}/questions` · `POST /{id}/select-final` | ADMIN, EXAM_AUTHORITY (read: AUDITOR) | generation is one transaction |
| Releases | `POST /api/releases/{id}/authorize` · `GET /{id}/status` · `POST /{id}/execute` · `GET /{id}/paper` | RELEASE_AUTHORITY (+ADMIN for status/execute) | second factor simulated |
| Security | `GET /api/security/alerts` · `PATCH /alerts/{id}` · `GET /access-logs` · `GET /insider-risk?persist=` · `POST /verify-ledger` · `POST /canary/report` · `GET /randomization[/{id}/verify]` | AUDITOR, ADMIN (verify: AUDITOR) | |
| Audit | `GET /api/audit/events` (filters: user_id, event_type, entity_type, entity_id, severity, date_from, date_to, search) · `GET /verify` · `GET /merkle-roots` · `GET /events/{id}/proof` · `POST /seal` | AUDITOR, ADMIN | |
| Analytics | `GET /api/analytics/dashboard|questions|reviewers|exposure|database|sql-demos|matview-comparison` · `POST /exposure/refresh` · `POST /matviews/refresh` · `POST /sql-demos/{id}/run` | ADMIN, EXAM_AUTHORITY, AUDITOR | only curated SQL, read-only role |

Question access: `GET /questions/{id}` returns (setter, creator) content + key + feedback; (reviewer, in scope) content + watermark, **no key, no creator**; (admin/auditor) metadata only. Out-of-scope → **404** and an audited, alerting access record.
