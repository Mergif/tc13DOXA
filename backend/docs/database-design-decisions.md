# DOXA – Database Design Decisions

> Status: **IMPLEMENTED on 2026-12-21** – migrations `d3e5f7a9b1c2`, `e4f6a8b0c2d4`, `f7a9b1c3d5e6`, `b2d4f6a8c0e1` (steps 3-4 reshape) applied to Neon (head `b2d4f6a8c0e1`).
> This document explains *why* the schema in [database-schema.md](database-schema.md) looks the way it does, in plain language.

---

## 1. Answers to the 12 design questions

### D1. Should `applications` reference `job_postings`, `job_profiles`, or both?

> **Superseded by D13** (steps 3-4 reshape): `job_profiles` and `recruitment_strategies` no longer exist. Kept for the record.

**Only `job_postings`.**

- The candidate applies to an **ad** (the posting), so that is the true parent.
- The posting already points to exactly one job-profile version (`job_postings.job_profile_id`). The profile is therefore **one join away**: `applications → job_postings → job_profiles`.
- Storing `job_profile_id` on `applications` as well would put the same fact in two places. If they ever disagreed (a bug, a manual fix), which one is right? This is the classic update anomaly that 3NF avoids.
- Because a validated profile is **never edited** (changes create a new version, see D3), the application keeps pointing to the exact description that was advertised when the candidate applied. That is the "job description version in force" mentioned in `user.py`.

### D2. Should `recruitment_strategies` belong to `recruitment_requests` or `job_profiles`?

> **Superseded by D13** (steps 3-4 reshape): `job_profiles` and `recruitment_strategies` no longer exist. Kept for the record.

**To `job_profiles`.**

- The workflow orders the phases: request → **profile validated** → strategy. A strategy cannot exist before the profile it searches for.
- The strategy's *search criteria* (keywords, seniority, regions) are derived from the profile's skills and experience. If the profile changes (new version), the old strategy may no longer fit, and it is right to ask for a new one.
- It gives one clean chain: `request → profile → strategy → posting`. The request is still reachable (`strategy.job_profile_id → profile.recruitment_request_id`).
- Alternative considered: strategy → request. Then a posting would need to check "my strategy and my profile belong to the same request", which needs an extra redundant column. Rejected.

### D3. How is job-profile validation represented?

> **Superseded by D13** (steps 3-4 reshape): `job_profiles` and `recruitment_strategies` no longer exist. Kept for the record.

With **a status column plus "who and when" columns on the same row**, and **versions**:

- `status`: `DRAFT → SUBMITTED → VALIDATED`, or `SUBMITTED → CHANGES_REQUESTED → SUBMITTED…`
- `validated_by`, `validated_at`, `review_comment` record the HR Director's act.
- CHECK constraints make it impossible to have `status = VALIDATED` without a validator and a date, or `CHANGES_REQUESTED` without a comment.
- After validation the row is frozen. A change means creating **version 2** (`UNIQUE(recruitment_request_id, version)`), validating it, and archiving version 1.
- Partial unique indexes guarantee *at most one* validated version and *at most one* version in progress per request.

No separate "approvals" table is needed: each object has at most one active review at a time.

### D4. How are multiple screening reviews handled?

`applications 1 → N screening_reviews`, **append-only**.

- A review is a fact that happened ("Inès scored 72 on 3 March and asked for a diploma"). Overwriting it would lose information.
- The typical second review happens after `NEEDS_INFORMATION`: the candidate supplies a document, the recruiter screens again.
- The **current** screening = the most recent row (`ORDER BY created_at DESC LIMIT 1`, served by an index).
- A 1:1 design (UNIQUE `application_id`) was rejected because it forces updates and loses the first assessment.

### D5. How are multiple evaluators assigned to one interview without exceeding 13 tables?

**The `evaluations` table *is* the assignment table.**

- Interviews ↔ evaluators is many-to-many. Normally that needs a join table (`interview_evaluators`), which would make 14 tables.
- But every assigned evaluator must produce exactly one evaluation. So the evaluation row is created **at assignment time** with `status = PENDING` and empty scores, and is filled in later (`status = SUBMITTED`).
- `UNIQUE(interview_id, evaluator_id)` prevents assigning the same person twice.
- Bonus: "which evaluators haven't submitted yet?" is just `WHERE status = 'PENDING'`.
- Rejected alternatives: an `evaluator_ids UUID[]` or JSONB array on `interviews` – PostgreSQL cannot put foreign keys on array elements, so a deleted/invalid user id would go unnoticed.

This also gives the `*_assigned` permissions their missing "assignment model" for evaluators: an evaluator may see an application if they have an evaluation row on one of its interviews.

### D6. How are multiple evaluation submissions distinguished?

By **(`interview_id`, `evaluator_id`)**, which is unique.

- The spec has a single kind of evaluator (operational assessors). The manager *prepares the evaluation rubric* but does not evaluate. So no "evaluator type" column is needed: every evaluator scores against the manager's rubric (`job_profiles.evaluation_rubric`), restricted to the interview's `skills_to_assess`.
- Each evaluator writes only their own row, so submissions are **independent** by construction. The API must not show other evaluators' scores to an evaluator before they submit (to avoid anchoring).

### D7. Where is the final hiring decision stored?

**On `applications`, in two parts, because the spec requires two approvals** ("The HR department and the manager review the applications. Both must approve the final decision… The process ends when the HR department records the decision approved by both parties."):

1. **Manager's position:** `manager_decision` (`SELECT` / `REJECT`), `manager_decision_by`, `manager_decision_at`, `manager_comment`.
2. **HR Director records the decision:** terminal `status` (`ACCEPTED` / `REJECTED`) + `decided_by`, `decided_at`, `decision_comment`.

CHECK constraints make it **impossible** to record a final decision the manager has not approved: `ACCEPTED` requires `manager_decision = 'SELECT'`; a final `REJECTED` requires `manager_decision = 'REJECT'`. If they disagree, nothing is recorded: the HR Director discusses with the manager, or requests an additional evaluation (application goes back to `INTERVIEW_SCHEDULED`, spec step 9). "Select no one" = every application of the posting is finally rejected, then the posting is closed.

- The decision is a property of the application, there is exactly one, and it never needs its own relationships – so a separate table would add nothing.
- The manager's part uses a small enum `hiringdecision`. The HR part reuses `status` instead of a second enum, which would repeat what `status` already says.
- `decided_by` is only set by the HR Director's decision, so a screening rejection (by the recruiter, no `decided_by`) is distinguishable from a final rejection.
- The change is *also* written to `application_status_history` (who/when/comment), so the trail is complete. Keeping `decided_by/decided_at` on the row is a **deliberate small denormalization** so that "who decided?" does not require scanning the history.

### D8. How are a candidate's multiple CV versions handled?

**Every upload is a new `candidate_documents` row; rows are never modified** (except the `is_archived` flag).

- "Version" = the order of `uploaded_at` among the candidate's `CV` rows. No explicit version number is needed.
- "Delete my CV" in the UI sets `is_archived = true`. The file and the row stay because applications may reference them.
- The newest non-archived CV is suggested by default in the apply form.
- Storage keys are generated (`candidates/<candidate_id>/<uuid>.<ext>`), never derived from the user's filename (avoids path traversal and collisions). A new upload never overwrites an old file.

### D9. How is the exact CV used in an application preserved?

- `applications.cv_document_id` is **NOT NULL** and points to one immutable document row → one immutable file.
- A **composite foreign key** `(cv_document_id, candidate_id) → candidate_documents(id, candidate_id)` guarantees at the database level that the CV belongs to the candidate who applied. (A normal FK would only check that the document exists – a buggy endpoint could attach someone else's CV.)
- `ON DELETE RESTRICT` makes it impossible to delete a document that an application uses.
- "Is it a CV and not archived?" is checked by the service at submission time (it cannot be expressed as an FK without adding a constant column).

**Other documents of the application** (spec step 5: "a resume and the documents requested in the job posting, such as a cover letter or copies of diplomas"):

- The posting lists what it requires in `job_postings.required_document_types` (always includes `CV`).
- Supporting documents are `candidate_documents` rows with `application_id` set, uploaded for that application. A composite FK `(application_id, candidate_id) → applications(id, candidate_id)` ensures they are attached only to the uploader's own application.
- Why not a join table `application_documents`? It would be table 14. The cost of this design: a diploma used for two applications is stored as two rows (two uploads). Acceptable for this project.
- `applications.cv_document_id` and `candidate_documents.application_id` reference each other's tables (a cycle). PostgreSQL handles it fine; the second FK is added with `ALTER TABLE` after both tables exist (`use_alter=True` in SQLModel).

### D10. How are notifications linked to applications?

With **real, nullable foreign keys**: `application_id`, `interview_id`, `recruitment_request_id`, and a CHECK that **at most one** is set.

- Alternative rejected: a generic `entity_type` + `entity_id` pair ("polymorphic association"). It is flexible but the database cannot check that the id exists. With three real FKs we keep integrity.
- Profile and strategy notifications point to their `recruitment_request_id` (the frontend opens the request page, which shows its profile/strategy).
- Some notifications need no link (e.g. "welcome").

### D11. How is application status history maintained?

**One service function is the only way to change an application's status**, and it does two writes in **one transaction**:

```text
change_application_status(application, new_status, actor, comment):
    1. lock the application row             SELECT ... FOR UPDATE
    2. check the transition is allowed       (table in §2.4) and the actor's role
    3. UPDATE applications SET status = new_status, updated_at = now()
    4. INSERT application_status_history(from_status, to_status, changed_by, comment)
    5. INSERT notifications for the candidate (and staff if relevant)
    COMMIT   – all or nothing
```

- `applications.status` is a **deliberate denormalization**: it always equals the `to_status` of the latest history row. We keep it because almost every screen filters by current status, and computing it from history every time would be slow and complex. The single write path keeps both in sync.
- Locking the row (step 1) prevents two people changing the status at the same moment from creating a broken history.
- Optional hardening (later): a PostgreSQL trigger that refuses `UPDATE applications SET status` unless a matching history row is inserted in the same transaction.

### D12. How do we enforce "candidates can only apply to approved recruitment opportunities"?

Foreign keys can say "this posting exists", but not "this posting **is published** and its request **is approved**". We enforce it in three layers:

1. **Structure (FKs):** `applications → job_postings → job_profiles → recruitment_requests`, plus the composite FK posting → strategy-of-the-same-profile. An application can never point to an orphan.
2. **Gate at publication (service + trigger on `job_postings`):** a posting can move to `PUBLISHED` only if its profile is `VALIDATED`, its strategy is `APPROVED`, and its request is `APPROVED`. Since these states are final (a validated profile is frozen, an approved request has no way back), once a posting is published its chain stays valid.
3. **Gate at application (service + trigger on `applications`):** `BEFORE INSERT` checks the posting is `PUBLISHED` and `now() <= application_deadline`. The service does the same check first to give a clear error message; the trigger is the safety net if someone bypasses the service.

Why triggers in addition to the service? Your brief says "do not rely only on frontend validation". The service layer already covers that; triggers go one step further so that even a script or future endpoint that forgets the rule cannot create an invalid application. They are small, and live in an Alembic migration (`op.execute`).

---

### D13. Steps 3-4 with the AI service: why job_profiles and recruitment_strategies became versions and channel plans (2026-12-21)

The AI service writes the posting and recommends channels; the backend stores, versions and validates. The first design (recruiter writes a profile, then a strategy, then an ad) did not fit: the AI produces a whole posting at once, every regeneration must be kept, and channel captions come from the AI. Adding `job_posting_versions` and `channel_plans` would have made 15 tables, so the three empty step 3-4 tables were reshaped (migration `b2d4f6a8c0e1`):

- `job_profiles` → **`job_posting_versions`**: immutable snapshots (AI draft / AI regeneration / manual edit), `ready` from the AI completeness check;
- `recruitment_strategies` → **`channel_plans`**: AI recommendations stored as returned (`ai_caption`), recruiter's `selected` / `final_caption` beside them;
- `job_postings` → header with `current_version_id` and `channel_plan_id` (the plan submitted to HR), HR decision and publication. The manager's rubric moved here.

The request needed by the AI (requirements with level and reason, positions per city) is stored in `recruitment_requests.job_request`. Applications still reference `job_postings` (D1, D12 unchanged in spirit: a candidate can only apply to a PUBLISHED posting before its deadline).

## 2. Status workflows

Roles: **MGR** Manager · **REC** Recruiter · **HRD** HR Director · **IEV** Internal evaluator (coordinator) · **OEV** Operational evaluator · **CAN** Candidate · **SYS** automatic.

### 2.1 Recruitment request

```text
PENDING ──approve (HRD)──────────────▶ APPROVED
   │  ──reject (HRD, comment)────────▶ REJECTED
   └──clarify (HRD, comment)──▶ NEEDS_CLARIFICATION ──resubmit (MGR owner)──▶ PENDING   (new)
                                     │ ──approve / reject (HRD)  (exists today)
```

`APPROVED` and `REJECTED` are final. The resubmit transition is **new** (today the request gets stuck in `NEEDS_CLARIFICATION`).

### 2.2 Job posting, versions and channel plans (steps 3-4)

> Replaces the job-profile / strategy workflows of the first design (see D13). Enforced by the services and by the triggers of migration `b2d4f6a8c0e1`.

Posting:

| From | To | Who | Condition |
|---|---|---|---|
| (new) | DRAFT | REC | request APPROVED, has `job_request`, no other active posting |
| DRAFT / HR_REFUSED | PENDING_HR | REC (submit) | current version APPROVED and a channel plan of it APPROVED |
| HR_REFUSED | DRAFT | SYS | when the recruiter saves a new version (old plan link cleared, HR comment kept) |
| PENDING_HR | HR_APPROVED | HRD | |
| PENDING_HR | HR_REFUSED | HRD | comment required |
| HR_APPROVED | PUBLISHED | REC | deadline in the future |
| PUBLISHED | CLOSED | REC | |
| DRAFT / PENDING_HR / HR_REFUSED / HR_APPROVED | CANCELLED | REC | |

Version: created `PENDING` by an AI draft, an AI regeneration or a manual edit (only while the posting is DRAFT / HR_REFUSED). REC decides once: `APPROVED` (only if `ready`) or `REFUSED`, only on the current version.

Channel plan: created `PENDING` by the AI for an APPROVED current version. REC changes `selected` / `final_caption` while PENDING, then decides once: `APPROVED` (at least one selected channel, each with a final caption) or `REFUSED`. After publication REC records `published_at` / `external_url` per channel.

### 2.4 Application (the important one)

Mapped to the spec's steps: 5 receive → 6 screen → 7 evaluate → 8 summarize & forward → 9 decide.

```text
                 ┌──────────── NEEDS_INFORMATION ◀─┐
                 ▼                                  │
SUBMITTED ──▶ UNDER_REVIEW ──▶ SHORTLISTED ──▶ INTERVIEW_SCHEDULED ──▶ INTERVIEW_COMPLETED ──▶ PENDING_DECISION ──▶ ACCEPTED
                  │                                    ▲                      │                  │    │
                  └──▶ REJECTED (REC)                  └──── additional evaluation (step 9) ─────┘    └──▶ REJECTED (HRD + MGR)
any non-final status ──▶ WITHDRAWN (CAN)
```

| # | From | To | Who | Condition / side effect |
|---|---|---|---|---|
| 1 | — | SUBMITTED | CAN (or REC when importing existing resumes) | Posting published & before deadline, CV owned & type CV, required documents present; history row `NULL → SUBMITTED` |
| 2 | SUBMITTED | UNDER_REVIEW | REC (SYS when a recruiter opens it) | |
| 3 | SUBMITTED, UNDER_REVIEW | NEEDS_INFORMATION | REC | screening review with result `NEEDS_INFORMATION` + comment |
| 4 | NEEDS_INFORMATION | UNDER_REVIEW | CAN (provides info) or REC | |
| 5 | UNDER_REVIEW | SHORTLISTED | REC | screening review `SHORTLIST` with score + reasons ("document the reasons for their selection") |
| 6 | UNDER_REVIEW | REJECTED | REC | screening review `REJECT` with score + reason |
| 7 | SHORTLISTED | INTERVIEW_SCHEDULED | **IEV** (SYS when the first interview is created) | rubric exists on the job profile |
| 8 | INTERVIEW_SCHEDULED | SHORTLISTED | IEV, SYS | all its interviews cancelled |
| 9 | INTERVIEW_SCHEDULED | INTERVIEW_COMPLETED | IEV, SYS | interviews `COMPLETED` and all evaluations `SUBMITTED` / `CANCELLED` |
| 10 | INTERVIEW_COMPLETED | PENDING_DECISION | **REC** (step 8: forward to HR) | `recruiter_summary` filled in |
| 11 | PENDING_DECISION | INTERVIEW_SCHEDULED | HRD or MGR asks, IEV schedules | additional evaluation (step 9); `manager_decision` is cleared |
| 12 | PENDING_DECISION | ACCEPTED | **HRD records** | `manager_decision = SELECT` already given by MGR; sets `decided_by/decided_at` |
| 13 | PENDING_DECISION | REJECTED | **HRD records** | `manager_decision = REJECT` already given by MGR; sets `decided_by/decided_at` |
| 14 | any non-final | WITHDRAWN | CAN (own application) | pending interviews → CANCELLED |
| 15 | any non-final | REJECTED | SYS | posting cancelled (comment explains) |

Recording the manager's position (`manager_decision`) while in `PENDING_DECISION` is **not** a status change; it is logged by a `MANAGER_DECISION_RECORDED` notification to the HR Director.

Final statuses: `ACCEPTED`, `REJECTED`, `WITHDRAWN`. Every transition goes through `change_application_status()` (D11), so each one is checked on the server and logged.

### 2.5 Interview and evaluation

Interview: `SCHEDULED → CONFIRMED` (CAN) · `SCHEDULED/CONFIRMED → RESCHEDULE_REQUESTED` (CAN) · `RESCHEDULE_REQUESTED → SCHEDULED` (scheduler sets a new time) · `→ CANCELLED` (scheduler or CAN, reason required) · `CONFIRMED → COMPLETED | NO_SHOW` (scheduler).

Evaluation: `PENDING → SUBMITTED` (the evaluator themself, only once the interview is `COMPLETED`; then read-only) · `PENDING → CANCELLED` (scheduler, e.g. evaluator unavailable).

---

## 3. Normalization and integrity summary

- **3NF:** every non-key column depends on the whole key and nothing else. Contact data exists only in `users`; the job profile is reached through the posting instead of being copied; evaluator data comes from `users`.
- **Deliberate denormalizations (2):**
  1. `applications.status` = latest history row (D11) – for fast filtering.
  2. `applications.decided_by/decided_at` also visible in history (D7) – for simple queries.
- **JSONB is used only for lists whose shape varies and which are always read as a whole:** `candidate_profiles.skills`, `recruitment_requests.required_skills`, `job_profiles.required_skills`, `job_profiles.evaluation_rubric`, `recruitment_strategies.sourcing_channels`, `recruitment_strategies.search_criteria`, `job_postings.required_document_types`, `interviews.skills_to_assess`, `evaluations.criteria_scores`. Anything that needs a foreign key, a filter or a join is a real column.
- **Not a duplication:** `recruitment_requests.required_skills` (what the manager asked for) and `job_profiles.required_skills` (what the recruiter wrote and HR validated) are two different documents by two different authors. The profile starts as a copy of the request's skills but may legitimately differ.
- **No hard deletes:** all FKs are `RESTRICT`. History stays reconstructable (a requirement already stated in `user.py`).
- **Transactions:** application submission (insert application + first history row + notifications) and every status change are single transactions.
- **Concurrency:** the `UNIQUE(job_posting_id, candidate_id)` constraint stops a double-click from creating two applications even if both requests pass the service check at the same time. The API turns the `IntegrityError` into a 409.

---

## 4. Trade-offs accepted because of the 13-table limit

| Not modelled as a table | Consequence | Mitigation |
|---|---|---|
| Request / posting review history | Only the latest HR comment is stored on each row | Every posting version and channel plan is kept; notifications keep each decision message |
| Departments | Department is free text on `users` and `recruitment_requests` | Use a fixed list in the frontend; easy to migrate to a table later |
| Application ↔ document join table | A supporting document belongs to one application; reusing it elsewhere means uploading it again | `candidate_documents.application_id` (see D9) |
| Evaluator availability / calendar | The AI scheduling scenario ("find new time slots") has no availability table | Derive busy slots from `interviews` of each evaluator; free/busy from an external calendar if needed |
| Embeddings for RAG | Not stored in PostgreSQL | `extracted_text` is the source; the AI team's vector store holds embeddings keyed by `candidate_documents.id` |
| Interview ↔ evaluator join table | Folded into `evaluations` | See D5 |
| Assignment of recruiters / coordinators to a request | No "assigned recruiter" concept | Recruiters see all requests (current permission `JOB_REQUEST_VIEW_ALL`) |

---

## 5. Open questions – answered from the specification

Source: *Training Camp XIII – Specifications (EN)*, sections 01 (process flow), 02 (key players), 03 (diagram), 04 (system to implement), 06 (backend outcomes).

| # | Question | Answer | Source in the spec |
|---|---|---|---|
| Q1 | Keep `INTERNAL_EVALUATOR`? | **Yes – required.** It organizes evaluations, assigns evaluators by skill, and sets the interview schedule | §02 "Internal Evaluator (Evaluation Coordinator)"; §04 "six distinct spaces… the internal evaluator" |
| Q2 | Who creates the job profile? | **The recruiter**, from the approved request; the HR Director approves it | §01 step 3 "The internal recruiter drafts the job posting based on the manager's request"; §02 HRD "approves the profile" |
| Q3 | Does the manager score candidates? | **No.** The manager prepares the **evaluation rubric**, may give input at screening, and **co-approves the final decision** | §02 Manager "participates in the review of selected candidates, and prepares the evaluation rubric"; §01 steps 6 and 9 |
| Q4 | Re-apply after withdrawing? | **Not covered by the spec** → keep **No** (strict UNIQUE) | – |
| Q5 | Is "forward to HR" a status? | **Yes → `PENDING_DECISION`** with a required `recruiter_summary` | §01 step 8 "compiles… compare the candidates… forward the information to the HR department"; §03 "Send approved applications to HR" |
| Q6 | Score scales | **Not covered** → keep 0–100 overall, 1–5 per rubric criterion | – |
| Q7 | File storage | Spec requires "storage, search, and retrieval of documents" but no technology → local disk in dev, S3-compatible in prod; **`extracted_text` + full-text index added for search** | §06 Backend |
| Q8 | `employment_type`, `work_location` | **Not in the spec → removed** | – |
| Q9 | Education level labels | **Not covered** → generic labels | – |
| Q10 | Can a manager cancel a request? | **Not covered** → no `CANCELLED` | – |

### New points found in the specification

| # | Finding | Effect on the schema |
|---|---|---|
| S1 | Request states responsibilities, skills, positions, and its reason (departure, new position, increased activity) | `recruitment_requests.reason`, `responsibilities`, `required_skills` |
| S2 | Final decision must be approved by **both** HR and the manager; HR records it | `applications.manager_decision*` + CHECKs (D7) |
| S3 | Applications include the documents requested in the posting | `job_postings.required_document_types`, `candidate_documents.application_id` (D9) |
| S4 | Evaluations can be interviews, tests or role-play | `interviewtype` = `INTERVIEW, TEST, ROLE_PLAY` |
| S5 | Evaluators assigned "based on the skills to be assessed" | `interviews.skills_to_assess` |
| S6 | Strategy channels: internal, job boards, professional networks, recruitment firm | allowed `channel` values in `sourcing_channels` |
| S7 | AI assistant needs RAG over resumes; backend must support document search | `candidate_documents.extracted_text` + GIN full-text index |
| S8 | `HR_EVALUATOR` is **not** in the spec (only "operational assessors") | Role removed (R2) |

### Decided by you (2026-12-21)

| # | Question | Decision |
|---|---|---|
| R1 | Is the candidate flow in scope? | **Yes.** The candidate registers, fills in their information, uploads a size-limited CV and applies. |
| R2 | Keep `HR_EVALUATOR`? | **No.** Roles = the spec's six, with the names already in the code: `MANAGER`, `HR_DIRECTOR`, `RECRUITER`, `INTERNAL_EVALUATOR`, `OPERATIONAL_EVALUATOR`, `CANDIDATE`. |
