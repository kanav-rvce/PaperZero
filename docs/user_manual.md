# User manual
Start the stack (README), open http://localhost:5173, sign in. Screenshots: `docs/screenshots/`.

![login](screenshots/01-login.png) ![dashboard](screenshots/02-dashboard.png)

**Common**: the top bar shows who you are; multi-role users (e.g. `setter4`) get an *Acting role* switcher — the choice is sent as `X-Acting-Role` and selects the PostgreSQL role used for every query.

## Setter
*Questions → New question*: choose subject/topic, difficulty, marks, options (2–8), tick the correct answer, optional tags. *Upload JSON metadata* pre-fills the form (still validated server-side). Save → draft with a SHA-256 content hash. *Revise* never edits: it creates version *n+1* (shown in *Version history*). *Submit for review* triggers identity verification. Reviewer feedback appears anonymously on the question page.
![question](screenshots/04-question-detail.png)

## Administrator / Examination authority
*Questions* (metadata only) → open an IDENTITY_VERIFIED question → **Assign reviewers** (randomised; the randomisation record id is shown). After the three stages approve, **Release to vault** (exposure gate: CRITICAL → quarantined, HIGH → held for security review). *Examinations → New*: set size, marks, threshold t and pool n; on the detail page save the **blueprint** (subject and difficulty counts must sum to the question count; topic minimums), **Generate** candidates (all-or-nothing transaction; validator badges SUBJ… show DB + AI checks), compare two candidates, then **Random final selection**.
![exams](screenshots/08-examinations.png)

## Reviewer
*My Reviews* lists assignments; only the stage that is currently active is *Open*. The review page shows the question (watermarked), optional **Reveal key (audited)** for technical/subject stages, and Approve / Request changes / Reject (reason mandatory).

## Release authority
*Release console → exam*: after final selection tick *Simulate palm-vein scan* (dev adapter) and **Authorise** — your Ed25519 signature is stored. When t approvals exist, **Execute controlled release** reconstructs the key from the approving shares, decrypts and verifies every centre package; the paper becomes viewable.

## Auditor
*Security Ops*: alerts (acknowledge), insider-risk scores with explanations, reviewer graph, access logs (out-of-scope filter), integrity panel (verify chain + Merkle ledger, replay randomness). *Audit Explorer*: filters, expandable rows with hashes, Merkle inclusion proof, timeline, ledger blocks.
![security](screenshots/05-security.png) ![graph](screenshots/06-reviewer-graph.png) ![audit](screenshots/07-audit.png)

## Database Intelligence & Analytics
Overview (records, objects, cache hit, growth, scans), tables & indexes, materialized views (refresh, benchmark with EXPLAIN ANALYZE), and the **SQL demonstration panel** (39 curated read-only queries by concept).
![db](screenshots/09-database-intelligence.png) ![sql](screenshots/10-sql-demo.png)
