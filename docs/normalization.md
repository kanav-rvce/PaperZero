# Normalization report

## 1. A deliberately bad starting design
One wide table, as a spreadsheet-minded designer might build it:

```
EXAM_PAPER_FLAT(exam_id, exam_name, exam_date, q_no, question_id, question_text, subject_code, subject_name,
                topic_name, difficulty, marks, option_a, option_b, option_c, option_d, correct_option,
                setter_id, setter_name, setter_institution, reviewer1_id, reviewer1_name, reviewer2_id, reviewer2_name,
                reviewer3_id, reviewer3_name, approval_status)
```
Candidate key: `(exam_id, q_no)`.

**Functional dependencies**
* FD1 `exam_id → exam_name, exam_date`
* FD2 `question_id → question_text, subject_code, topic_name, difficulty, marks, option_a..d, correct_option, setter_id, approval_status`
* FD3 `subject_code → subject_name`
* FD4 `setter_id → setter_name, setter_institution`
* FD5 `reviewerN_id → reviewerN_name`
* FD6 `(exam_id, q_no) → question_id`

### 1NF
Violations: repeating groups (`option_a..d`, `reviewer1..3_*`) — arity baked into column names (an exam with 5 options or 4 reviewers needs DDL). **Fix:** options become rows `question_options(version_id, label, option_text)`; reviewers become rows `review_assignments(cycle_id, stage, reviewer_id)`. All attributes atomic.

### 2NF
Candidate key is composite `(exam_id, q_no)`. Partial dependencies: FD1 (`exam_id → exam_name, exam_date`) and FD2 via `question_id` (depends only on part of the key chain). **Fix:** `examinations(exam_id…)`, `questions/question_versions(…)`, and the association `paper_questions(paper_id, question_version_id, position)`.

### 3NF
Transitive dependencies: `question_id → subject_code → subject_name` (FD3), `setter_id → setter_name, institution` (FD4), reviewer names (FD5). **Fix:** `subjects`, `topics`, `users`, `institutions`.

### BCNF
Every remaining determinant is a candidate key of its relation. The one place that needed care: *topic belongs to subject*. A plain `questions(subject_id, topic_id)` would permit a topic from another subject (the FD `topic_id → subject_id` has a non-key determinant). **Fix:** `topics UNIQUE (id, subject_id)` and the composite FK `questions(topic_id, subject_id) → topics(id, subject_id)`; this enforces `topic_id → subject_id` declaratively while keeping `subject_id` for fast filtering (documented, constraint-backed redundancy).

## 2. Anomalies removed
| Anomaly | In the flat table | In PaperZero |
|---|---|---|
| **Update** | rename subject "Physics" → must touch every question row; miss one ⇒ inconsistency | one row in `subjects` |
| **Update** | setter changes institution ⇒ hundreds of rows | one row in `users` |
| **Insertion** | cannot record a new subject/topic or reviewer until a paper uses it | `subjects`, `topics`, `users` stand alone |
| **Insertion** | cannot store an unreviewed question without NULL reviewer columns | assignments exist only when assigned |
| **Deletion** | deleting the last paper that used a question erases the question, its options and its history | questions/versions are independent of papers; `ON DELETE RESTRICT` |
| **Deletion** | dropping a rejected question's row loses *why* it was rejected | `review_records`, `workflow_events`, audit are append-only |

## 3. Resulting relational schema (core)
```
institutions(id PK, code UK, name UK, city)
roles(id PK, code UK)                    users(id PK, username UK, email UK, institution_id FK, status, …)
user_roles(user_id FK, role_id FK, PK(user_id, role_id))
subjects(id PK, code UK, name UK)        topics(id PK, subject_id FK, name, UK(subject_id,name), UK(id,subject_id))
questions(id PK, public_id UK, (topic_id,subject_id) FK, creator_id FK, status, current_version_no, exposure_*, quality_score, …)
question_versions(id PK, question_id FK, version_no, text, type, difficulty, marks, negative_marks, language, content_hash, signature, UK(question_id,version_no))
question_options(id PK, version_id FK, label, option_text, position, UK(version_id,label), UK(version_id,position))
question_answer_keys(version_id PK/FK, ciphertext)
review_cycles(id PK, question_id FK, version_id UK/FK, …)   review_assignments(id PK, cycle_id FK, stage, reviewer_id FK, UK(cycle_id,reviewer_id))
review_records(id PK, assignment_id UK/FK, decision, …)
examinations(id PK, …, selected_paper_id)   exam_blueprints(id PK, examination_id FK, rule_type, subject_id|topic_id|difficulty, required_count)
candidate_papers(id PK, examination_id FK, candidate_no, UK(examination_id,candidate_no), UK(id,examination_id), …)
paper_questions(id PK, paper_id FK, question_version_id FK, position, UK(paper_id,question_version_id), UK(paper_id,position))
release_authorizations(id PK, examination_id FK, authority_id FK, UK(examination_id,authority_id), …)
```
## 4. Intentional, documented denormalization (not anomalies)
| Column | Why it exists | How consistency is guaranteed |
|---|---|---|
| `questions.exposure_score/level`, `quality_score` | derived values read by every list/filter | written only by `update_question_exposure()` / `set_quality_score()`; full history in `exposure_history` |
| `questions.current_version_no`, `status` | O(1) current-state lookup | trigger-validated transitions; version rows immutable |
| `questions.subject_id` beside `topic_id` | filter/index without a join | composite FK (see BCNF note) |
| materialized views | expensive aggregates | `refresh_materialized_views()`, timings logged |

All other facts are stored once. `review_assignments` carries no `question_id`: it is reached through `review_cycles` (avoids a transitive dependency).
