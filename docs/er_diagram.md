# ER diagram (40 relations)

```mermaid
erDiagram
  institutions ||--o{ users : employs
  users ||--o{ user_roles : has
  roles ||--o{ user_roles : grants
  users ||--o{ authentication_sessions : opens
  users ||--o{ security_credentials : "public keys"
  subjects ||--o{ topics : contains
  subjects ||--o{ questions : classifies
  topics ||--o{ questions : "(topic,subject) composite FK"
  users ||--o{ questions : creates
  questions ||--|{ question_versions : "immutable history"
  question_versions ||--|{ question_options : has
  question_versions ||--|| question_answer_keys : "sealed key"
  questions ||--o{ question_tags : tagged
  question_versions ||--o{ question_approvals : "stage approvals"
  question_versions ||--o{ question_ai_findings : "advisory"
  question_versions ||--|| review_cycles : "one cycle per version"
  review_cycles ||--|{ review_assignments : assigns
  users ||--o{ review_assignments : reviews
  randomization_records ||--o{ review_assignments : "proof"
  review_assignments ||--o| review_records : "decision"
  users ||--o{ reviewer_relationships : "declared conflicts"
  questions ||--o{ workflow_events : transitions
  users ||--o{ audit_logs : acts
  merkle_roots ||--|| ledger_blocks : sealed
  questions ||--o{ question_access_logs : "viewed"
  users ||--o{ question_access_logs : views
  users ||--o{ security_alerts : "subject of"
  questions ||--o{ security_alerts : about
  questions ||--o{ canary_tokens : "honeypot/watermark"
  questions ||--o{ exposure_history : scored
  users ||--o{ insider_risk_scores : scored
  users ||--o{ examinations : creates
  examinations ||--o{ exam_blueprints : "rules"
  examinations ||--o{ candidate_papers : generates
  candidate_papers ||--|{ paper_questions : contains
  question_versions ||--o{ paper_questions : "used in"
  candidate_papers ||--o{ paper_validations : validated
  examinations ||--o{ release_authorizations : "t-of-n votes"
  users ||--o{ release_authorizations : casts
  examinations ||--o{ release_packages : seals
  exam_centres ||--o{ release_packages : "per centre"
```
Remaining tables: `system_settings`, `question_state_transitions`, `matview_refresh_log`.

## Cardinality notes
* users ↔ roles **M:N** via `user_roles`; question ↔ versions **1:N** (`UNIQUE(question_id, version_no)`); version ↔ answer key **1:1**.
* review_cycle ↔ version **1:1** (`UNIQUE(version_id)`); cycle ↔ assignments **1:N**, `UNIQUE(cycle_id, reviewer_id)` ⇒ a reviewer sees a version once.
* assignment ↔ record **1:0..1**. paper ↔ paper_questions **1:N** (`UNIQUE(paper_id, position)`, `UNIQUE(paper_id, version)`).
* examination ↔ release_authorizations **1:N**, `UNIQUE(examination_id, authority_id)` ⇒ one vote per authority.
* examination ↔ selected paper is a *circular* reference resolved with a composite, deferrable FK `(selected_paper_id, id) → candidate_papers(id, examination_id)` so a paper of another exam can never be selected.
