# DOXA – Database Schema (13 tables)

> Status: **IMPLEMENTED on 2026-12-21** – migrations `d3e5f7a9b1c2`, `e4f6a8b0c2d4`, `f7a9b1c3d5e6`, `b2d4f6a8c0e1` (steps 3-4 reshape) applied to Neon (head `b2d4f6a8c0e1`). §0 describes the repository as it was *before* implementation.
> Companion documents: [ERD](database-erd.md) · [Design decisions](database-design-decisions.md) ·
> [Implementation plan](database-implementation-plan.md) · [Testing plan](database-testing.md)

---

## 0. Repository inspection (state on 2026-12-21)

### What already exists

| Component | State |
|---|---|
| `users` table | ✅ Model + migration `606cc77e0408`, live in Neon, 7 seeded users |
| `userrole` enum | ✅ **7 values**: `MANAGER, RECRUITER, HR_DIRECTOR, OPERATIONAL_EVALUATOR, HR_EVALUATOR, CANDIDATE, INTERNAL_EVALUATOR` (last one added by migration `c21d769a4b11`) |
| `recruitment_requests` table | ✅ Model + migration `a4b82f91c6d3`, live in Neon |
| `recruitmentrequeststatus` enum | ✅ `PENDING, APPROVED, REJECTED, NEEDS_CLARIFICATION` |
| Role → permission map | ✅ `app/models/user.py` (`Permission`, `ROLE_PERMISSIONS`, `User.can()`) |
| JWT auth | ✅ `/auth/login`, `/auth/me`; token carries only the user id, role is re-read on every request |
| Recruitment request API | ✅ create / list / read / approve / reject / clarification, with server-side transition checks |
| Alembic | ✅ 3 linear migrations, head = `c21d769a4b11`; `env.py` imports `app.models` |

### What is incomplete

| Item | Problem |
|---|---|
| `app/models/application.py`, `interview.py`, `evaluation.py`, `notification.py` | Files exist but are **empty** |
| `app/api/v1/applications.py`, `interviews.py`, `evaluations.py`, `notifications.py`, `strategies.py` | Empty, not registered in the router |
| `recruitment_requests` workflow | `NEEDS_CLARIFICATION` is a dead end: nothing lets the manager edit and **resubmit** the request |
| `recruitment_requests` integrity | No DB check that an `APPROVED`/`REJECTED` request has `reviewed_by`/`reviewed_at` |
| `*_assigned` permissions | `user.py` says they need "an assignment model, which does not exist yet" |
| Timestamps | Defaults are Python-side only (`default_factory=utcnow`); raw SQL inserts get no value |
| `tests/` | Only `__init__.py` – no tests |

### What is missing

Tables: `candidate_profiles`, `candidate_documents`, `job_profiles`, `recruitment_strategies`, `job_postings`, `applications`, `screening_reviews`, `interviews`, `evaluations`, `application_status_history`, `notifications`.
Also missing: file storage configuration for uploads, candidate self-registration endpoint, permissions for profile/document management.

### What needs modification (non-destructive)

| Change | Why |
|---|---|
| Add a SQLAlchemy **naming convention** to `SQLModel.metadata` before the next autogenerate | Existing constraint names are inconsistent (`users_pkey` vs `pk_recruitment_requests`). Future names become predictable. Existing names are **not** renamed. |
| Add `server_default=now()` / `true` on timestamp and boolean columns of new tables (and, optionally, existing ones) | DB-level defaults work even outside the ORM |
| `recruitment_requests`: new transition `NEEDS_CLARIFICATION → PENDING` (resubmission) + review-consistency CHECK | Unblocks the clarification loop |
| `users`: CHECK `email = lower(email)` and CHECK "candidates have no department" | Prevents `A@x.com` / `a@x.com` duplicates; keeps staff-only data off candidates |

### Roles and enum storage

1. **Roles (decided).** Exactly the six spaces of the spec, keeping the names already used in the code: `MANAGER`, `HR_DIRECTOR`, `RECRUITER`, `INTERNAL_EVALUATOR`, `OPERATIONAL_EVALUATOR` (the spec's "external evaluator / operational assessor"), `CANDIDATE`. **`HR_EVALUATOR` is removed** because the spec does not have it. Its removal needs a migration and the deletion of the seeded `hr.evaluator@doxa.local` user (see implementation plan M0).
2. **Enum storage:** SQLAlchemy stores enum **member names** (`PENDING`), not the Python values (`"pending"`). All new enums follow the same convention, so labels below are UPPERCASE.

### Changes made after reading the specification (Training Camp XIII – Specifications)

| Spec says | Schema change |
|---|---|
| Step 1: the manager specifies responsibilities, required skills and positions; need follows a departure, a new position or increased activity | `recruitment_requests` gets `reason`, `responsibilities`, `required_skills` (with an `essential` flag – innovation scenario "essential vs acquirable skills") |
| Manager "prepares the evaluation rubric" | `job_postings.evaluation_rubric` (+ who/when) |
| Step 5: each application includes a resume **and the documents requested in the posting** | `job_postings.required_document_types`; `candidate_documents.application_id` for documents submitted with an application |
| Step 7: interviews, tests or role-playing exercises; evaluators assigned based on skills to assess | `interviewtype` = `INTERVIEW, TEST, ROLE_PLAY`; `interviews.skills_to_assess` |
| Step 8: recruiter compiles results and forwards to HR | new status `PENDING_DECISION`; `applications.recruiter_summary` |
| Step 9: HR **and the manager** must both approve; HR records the decision | `applications.manager_decision` (+ who/when/comment) and CHECKs that refuse a final decision without the manager's agreement |
| Manager does not fill evaluation forms; only operational assessors evaluate | No `evaluator_type` column: every evaluator is an `OPERATIONAL_EVALUATOR` |
| Backend: "storage, search and retrieval of documents"; AI team needs RAG over resumes | `candidate_documents.extracted_text` + full-text index |
| Spec is silent on employment type / work location | `employment_type`, `work_location` removed (not invented) |

**Scope (decided):** the candidate flow is **in scope**. The candidate registers, fills in their profile information, uploads a CV (size-limited) and applies. This goes beyond the spec's minimum ("collection of applications is outside the scope") and is a deliberate team choice.

---

## 1. Conventions used by every table

| Rule | Detail |
|---|---|
| Primary keys | `id UUID` generated by the application (`uuid4`), like the existing tables |
| Timestamps | `TIMESTAMPTZ` (timezone-aware), `DEFAULT now()` on the server side as well |
| Deletes | **No hard deletes of business data.** Every foreign key is `ON DELETE RESTRICT`. Users are deactivated (`is_active = false`), documents are archived, postings are closed/cancelled |
| Text | `VARCHAR(n)` for short bounded fields, `TEXT` + length CHECK for long free text |
| JSONB | Only for genuinely variable structures (skills list, sourcing channels, search criteria, evaluation grid). Each JSONB column has a CHECK on its top-level shape (`array` / `object`) |
| Enums | Native PostgreSQL enum types, lowercase type name without underscores (same convention as `userrole`) |
| Constraint names | `pk_<table>`, `fk_<table>_<column>_<ref>`, `uq_<table>_<cols>`, `ck_<table>_<name>`, `ix_<table>_<cols>` |

Notation in the tables below: **NN** = `NOT NULL`, **NULL** = nullable.

---

## 2. Enums

| PG type | Labels | Used by |
|---|---|---|
| `userrole` *(exists – `HR_EVALUATOR` to be removed)* | `MANAGER, RECRUITER, HR_DIRECTOR, INTERNAL_EVALUATOR, OPERATIONAL_EVALUATOR, CANDIDATE` | users.role |
| `recruitmentrequeststatus` *(exists)* | `PENDING, APPROVED, REJECTED, NEEDS_CLARIFICATION` | recruitment_requests.status |
| `requestreason` | `REPLACEMENT, NEW_POSITION, ACTIVITY_INCREASE` | recruitment_requests.reason |
| `educationlevel` | `NONE, SECONDARY, VOCATIONAL, BACHELOR, MASTER, DOCTORATE` | candidate_profiles |
| `jobpostingstatus` | `DRAFT, PENDING_HR, HR_APPROVED, HR_REFUSED, PUBLISHED, CLOSED, CANCELLED` | job_postings.status |
| `postingversionsource` | `AI_DRAFT, AI_REGENERATE, MANUAL_EDIT` | job_posting_versions.source |
| `reviewdecision` | `PENDING, APPROVED, REFUSED` | job_posting_versions.decision, channel_plans.decision |
| `documenttype` | `CV, COVER_LETTER, DIPLOMA, TRANSCRIPT, CERTIFICATE, RECOMMENDATION_LETTER, OTHER` | candidate_documents |
| `applicationstatus` | `SUBMITTED, UNDER_REVIEW, NEEDS_INFORMATION, SHORTLISTED, INTERVIEW_SCHEDULED, INTERVIEW_COMPLETED, PENDING_DECISION, ACCEPTED, REJECTED, WITHDRAWN` | applications, application_status_history |
| `hiringdecision` | `SELECT, REJECT` | applications.manager_decision |
| `screeningresult` | `SHORTLIST, REJECT, NEEDS_INFORMATION` | screening_reviews |
| `interviewtype` | `INTERVIEW, TEST, ROLE_PLAY` | interviews (spec step 7) |
| `interviewmode` | `IN_PERSON, VIDEO, PHONE` | interviews (how it happens) |
| `interviewstatus` | `SCHEDULED, CONFIRMED, RESCHEDULE_REQUESTED, COMPLETED, CANCELLED, NO_SHOW` | interviews |
| `evaluationstatus` | `PENDING, SUBMITTED, CANCELLED` | evaluations |
| `evaluationrecommendation` | `STRONG_HIRE, HIRE, NO_HIRE, STRONG_NO_HIRE` | evaluations |
| `notificationtype` | see §15 | notifications |

**Final decision:** the HR Director's recorded decision is the application's terminal status (`ACCEPTED` / `REJECTED`) plus `decided_by/decided_at/decision_comment`; the manager's required agreement is `manager_decision` (`hiringdecision`). See design decision D7.

Status workflows and who may trigger each transition are in [database-design-decisions.md §2](database-design-decisions.md#2-status-workflows).

---

## 3. `users` *(exists – small additions)*

**Purpose:** every person who can log in: staff of all roles and candidates. Holds identity and contact data **once** (email, names, phone).

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| id | UUID | NN | uuid4 | **PK** |
| email | VARCHAR(255) | NN | | **UNIQUE** (`ix_users_email`) |
| first_name | VARCHAR(100) | NN | | |
| last_name | VARCHAR(100) | NN | | |
| phone | VARCHAR(30) | NULL | | Required for candidates *at application time* (service rule) |
| role | userrole | NN | | indexed |
| department | VARCHAR(100) | NULL | | Staff only |
| hashed_password | VARCHAR(255) | NN | | Argon2 |
| is_active | BOOLEAN | NN | `true` | indexed; deactivate instead of delete |
| created_at | TIMESTAMPTZ | NN | now() | |
| updated_at | TIMESTAMPTZ | NN | now() | |

**Existing indexes:** `ix_users_email` (unique), `ix_users_role`, `ix_users_is_active`.
**Proposed new CHECKs:**
- `ck_users_email_lowercase`: `email = lower(email)` (application lower-cases before insert)
- `ck_users_candidate_no_department`: `role <> 'CANDIDATE' OR department IS NULL`

**Relationships:** referenced by almost every table (author, reviewer, evaluator, recipient…). 1 user → 0..1 candidate profile.

---

## 4. `candidate_profiles`

**Purpose:** candidate-only information that does not belong on `users`. Created when the candidate first saves their profile; **having a profile row is the precondition to apply**.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| id | UUID | NN | uuid4 | **PK** |
| user_id | UUID | NN | | **FK → users.id**, **UNIQUE** (one profile per user) |
| location | VARCHAR(150) | NN | | City / region |
| linkedin_url | VARCHAR(500) | NULL | | |
| portfolio_url | VARCHAR(500) | NULL | | |
| headline | VARCHAR(200) | NULL | | e.g. "Junior data analyst" |
| summary | TEXT | NULL | | ≤ 5000 chars |
| years_of_experience | SMALLINT | NULL | | |
| highest_education_level | educationlevel | NULL | | |
| skills | JSONB | NN | `'[]'` | `["Python", "SQL"]` |
| created_at | TIMESTAMPTZ | NN | now() | |
| updated_at | TIMESTAMPTZ | NN | now() | |

**CHECKs**
- `ck_candidate_profiles_linkedin_url`: `linkedin_url IS NULL OR linkedin_url ~* '^https://([a-z0-9-]+\.)*linkedin\.com/'`
- `ck_candidate_profiles_portfolio_url`: `portfolio_url IS NULL OR portfolio_url ~* '^https?://'`
- `ck_candidate_profiles_experience`: `years_of_experience IS NULL OR years_of_experience BETWEEN 0 AND 60`
- `ck_candidate_profiles_summary_len`: `summary IS NULL OR char_length(summary) <= 5000`
- `ck_candidate_profiles_skills_array`: `jsonb_typeof(skills) = 'array'`

**Indexes:** `uq_candidate_profiles_user_id` (unique). 
**Service rule (cannot be a FK):** `users.role` of `user_id` must be `CANDIDATE`.

---

## 5. `candidate_documents`

**Purpose:** metadata of every file a candidate uploads. **The file itself lives in file storage** (local disk or S3-compatible bucket); the DB stores the storage key. Rows are **immutable**: uploading a new CV creates a new row (a new "version"); nothing is overwritten.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| id | UUID | NN | uuid4 | **PK** |
| candidate_id | UUID | NN | | **FK → candidate_profiles.id** |
| document_type | documenttype | NN | | |
| application_id | UUID | NULL | | NULL = document in the candidate's library. Set = supporting document (cover letter, diploma…) **submitted with that application**. Composite **FK (application_id, candidate_id) → applications(id, candidate_id)** |
| original_filename | VARCHAR(255) | NN | | As uploaded, for display only |
| storage_key | VARCHAR(500) | NN | | **UNIQUE**; e.g. `candidates/<candidate_id>/<uuid>.pdf`. Never built from the user's filename |
| mime_type | VARCHAR(100) | NN | | |
| size_bytes | BIGINT | NN | | |
| checksum_sha256 | CHAR(64) | NN | | Integrity + duplicate detection |
| extracted_text | TEXT | NULL | | Plain text extracted from the file, for search and the AI team's RAG pipeline |
| is_archived | BOOLEAN | NN | `false` | "Deleted" by the candidate → hidden from their list, kept for applications |
| uploaded_at | TIMESTAMPTZ | NN | now() | Orders CV versions |

**Constraints**
- `uq_candidate_documents_storage_key`: UNIQUE(`storage_key`)
- `uq_candidate_documents_id_candidate`: UNIQUE(`id`, `candidate_id`) – target of the composite FK from `applications` (guarantees the CV belongs to the applicant)
- `fk_candidate_documents_application_owned`: (`application_id`, `candidate_id`) → `applications(id, candidate_id)` – a supporting document can only be attached to the uploader's own application. Created with `use_alter` because `applications` also references this table (see implementation plan)
- `ck_candidate_documents_supporting_not_cv`: `application_id IS NULL OR document_type <> 'CV'` – the application's CV is always the one in `applications.cv_document_id`
- `ck_candidate_documents_size`: `size_bytes > 0 AND size_bytes <= 10485760` – hard ceiling of 10 MiB in the database. The API applies the real limit before saving the file (`MAX_UPLOAD_BYTES`, default **5 MiB**) and answers `413 Payload Too Large`; the DB ceiling only catches a misconfiguration
- `ck_candidate_documents_mime`: `mime_type IN ('application/pdf', 'application/msword', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'image/png', 'image/jpeg')`
- `ck_candidate_documents_checksum`: `checksum_sha256 ~ '^[0-9a-f]{64}$'`

**Indexes:** `ix_candidate_documents_candidate_type_uploaded` on (`candidate_id`, `document_type`, `uploaded_at DESC`); `ix_candidate_documents_application_id`; `ix_candidate_documents_fulltext` GIN on `to_tsvector('simple', coalesce(extracted_text, ''))` (`simple` config because CVs mix French and English).

---

## 6. `recruitment_requests` *(exists – small additions)*

**Purpose:** a manager's request to hire; HR Director approves / rejects / asks for clarification.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| id | UUID | NN | uuid4 | **PK** |
| title | VARCHAR(200) | NN | | |
| description | VARCHAR(5000) | NN | | Hiring need and justification |
| reason | requestreason | NN | | **new** – departure / new position / increased activity (spec step 1) |
| responsibilities | TEXT | NN | | **new** – job responsibilities (spec step 1) |
| required_skills | JSONB | NN | | **new** – `[{"name": "SQL", "essential": true}, {"name": "Power BI", "essential": false}]` – `essential = false` means "can be acquired after hiring" |
| job_request | JSONB | NULL | | **added 2026-12-21** – the structured request in the AI service's `JobRequest` format (requirements with level MUST_HAVE / TEACHABLE / NICE_TO_HAVE and reason, positions per city, deadline). Required to start a job posting. CHECK: an object |
| evaluation_conditions | TEXT | NULL | | **added 2026-12-22** – the manager's instructions to the evaluators. Returned only to the author of the request and, through interviews, to the coordinator and evaluators; hidden from the recruiter, HR and the candidate |
| department | VARCHAR(100) | NN | | |
| number_of_positions | INTEGER | NN | | CHECK `> 0` *(exists)* |
| requested_by | UUID | NN | | **FK → users.id** (manager), indexed |
| status | recruitmentrequeststatus | NN | `PENDING` | indexed |
| hr_comment | VARCHAR(4000) | NULL | | Last HR Director comment |
| reviewed_by | UUID | NULL | | **FK → users.id** (HR Director) |
| reviewed_at | TIMESTAMPTZ | NULL | | |
| created_at | TIMESTAMPTZ | NN | now() | |
| updated_at | TIMESTAMPTZ | NN | now() | |

**Proposed new CHECKs**
- `ck_recruitment_requests_reviewed`: `status = 'PENDING' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)`
- `ck_recruitment_requests_comment_required`: `status NOT IN ('REJECTED', 'NEEDS_CLARIFICATION') OR hr_comment IS NOT NULL`
- `ck_recruitment_requests_skills`: `jsonb_typeof(required_skills) = 'array' AND jsonb_array_length(required_skills) > 0`
- `ck_recruitment_requests_responsibilities_len`: `char_length(responsibilities) <= 5000`

**Migrating the 3 new NOT NULL columns:** the live table is empty today, but the migration still adds them with a temporary server default and then drops it, so it also works if rows exist.

**Proposed new transition:** `NEEDS_CLARIFICATION → PENDING` (requester edits and resubmits). See decisions §2.1.
**Known limitation:** only the *latest* HR comment is kept (no request history table within the 13-table budget). Notifications keep a trace of each decision.

---

## 7. `job_postings`

> Reshaped on 2026-12-21 by migration `b2d4f6a8c0e1` (steps 3-4 with the AI service). Before that, steps 3-4 used `job_profiles` + `recruitment_strategies` + a public `job_postings`; the three tables were empty and were replaced by the three below, keeping the total at 13.

**Purpose:** the header of a job posting: its workflow status, which version is current, which channel plan was submitted to HR, HR's decision, the publication on DOXA, and the manager's evaluation rubric. Candidates apply to it once it is `PUBLISHED`.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| id | UUID | NN | uuid4 | **PK** |
| recruitment_request_id | UUID | NN | | **FK → recruitment_requests.id**; cannot change |
| status | jobpostingstatus | NN | `DRAFT` | see workflow below |
| current_version_id | UUID | NULL | | Composite **FK (current_version_id, id) → job_posting_versions(id, posting_id)**: a version *of this posting* |
| channel_plan_id | UUID | NULL | | Composite **FK (channel_plan_id, current_version_id) → channel_plans(id, posting_version_id)**: the plan submitted to HR, *of the current version* |
| submitted_at | TIMESTAMPTZ | NULL | | Last submission to HR |
| hr_comment | TEXT | NULL | | Comment of HR's latest decision (required when refused) |
| hr_decided_by / hr_decided_at | UUID / TIMESTAMPTZ | NULL | | **FK → users.id** (HR Director) |
| required_document_types | JSONB | NN | `'["CV"]'` | `documenttype` names the application must include; always contains `CV` |
| application_deadline | TIMESTAMPTZ | NULL | | Set at publication |
| published_at / published_by | TIMESTAMPTZ / UUID | NULL | | **FK → users.id** (recruiter) |
| closed_at | TIMESTAMPTZ | NULL | | CLOSED or CANCELLED |
| evaluation_rubric | JSONB | NULL | | Prepared by the manager: `[{"criterion": "SQL", "description": "...", "weight": 30}]` |
| rubric_prepared_by / rubric_prepared_at | UUID / TIMESTAMPTZ | NULL | | **FK → users.id** (manager) |
| created_by | UUID | NN | | **FK → users.id** (recruiter) |
| created_at / updated_at | TIMESTAMPTZ | NN | now() | |

**Workflow (trigger `trg_job_postings_guard`)**

```
DRAFT ──submit──> PENDING_HR ──HR approves──> HR_APPROVED ──publish──> PUBLISHED ──close──> CLOSED
  ^                    │
  │ new version        └──HR refuses (comment)──> HR_REFUSED ──new plan, resubmit──> PENDING_HR
  └──────────────────────────────────────────────────┘
DRAFT, PENDING_HR, HR_REFUSED, HR_APPROVED ──cancel──> CANCELLED
```

- A posting is inserted as `DRAFT`, for an `APPROVED` request.
- Going to `PENDING_HR`, `HR_APPROVED` or `PUBLISHED` requires the current version **and** the submitted plan to be `APPROVED` by the recruiter.
- `PUBLISHED` also requires the request still `APPROVED` and `application_deadline > now()`.
- `current_version_id` and `channel_plan_id` are frozen outside `DRAFT` / `HR_REFUSED`.

**CHECKs:** `ck_job_postings_plan_needs_version`, `_submitted` (submitted statuses need version, plan, submitted_at), `_hr_decided`, `_hr_refusal_comment`, `_published` (published_at, published_by, deadline), `_closed`, `_deadline` (deadline after publication), `_required_docs`, `_rubric_author`, `_rubric_array`.
**Indexes:** `ux_job_postings_one_active` UNIQUE(`recruitment_request_id`) WHERE status NOT IN (`CLOSED`,`CANCELLED`) – one active posting per request; `ix_job_postings_status_deadline` – candidate job board.

---

## 8. `job_posting_versions`

**Purpose:** every text of the posting ever produced: the AI's first draft, each AI regeneration (with the recruiter's instruction) and each manual edit. A version is **never modified**; a change is a new version. Only the recruiter's decision is written later, once.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| id | UUID | NN | uuid4 | **PK** |
| posting_id | UUID | NN | | **FK → job_postings.id** |
| version_no | SMALLINT | NN | | 1, 2, 3… per posting (numbered under a row lock) |
| source | postingversionsource | NN | | `AI_DRAFT`, `AI_REGENERATE`, `MANUAL_EDIT` |
| base_version_id | UUID | NULL | | Version it was made from; composite **FK (base_version_id, posting_id)** → same posting |
| instruction | TEXT | NULL | | Recruiter's instruction (required for `AI_REGENERATE`) |
| content | JSONB | NN | | The AI service's `JobPosting` object as returned / edited (title, summary, responsibilities, required / trainable / bonus lines, locations, terms, how_to_apply, full_text) |
| title | VARCHAR(200) | NN | | Copy of `content.title` for lists |
| language | VARCHAR(2) | NN | | `fr` or `en` |
| terms | JSONB | NN | `'{}'` | contract_type, salary_range, work_mode, start_date given by the recruiter |
| missing | JSONB | NN | `'[]'` | What the AI completeness check says is missing |
| ready | BOOLEAN | NN | | `= (missing is empty)` (CHECK) |
| decision | reviewdecision | NN | `PENDING` | Recruiter: `APPROVED` (only if ready) / `REFUSED` |
| decision_comment | TEXT | NULL | | |
| decided_by / decided_at | UUID / TIMESTAMPTZ | NULL | | **FK → users.id** (recruiter); set iff decided |
| tokens | INTEGER | NN | 0 | LLM tokens used (0 for manual edits) |
| created_by | UUID | NN | | **FK → users.id** |
| created_at | TIMESTAMPTZ | NN | now() | |

**Constraints:** UNIQUE(`posting_id`, `version_no`), UNIQUE(`id`, `posting_id`); CHECKs `ck_job_posting_versions_version_no`, `_title`, `_language`, `_content`, `_terms`, `_ready_matches_missing`, `_approve_only_ready`, `_decided`, `_regenerate`, `_tokens`.
**Trigger `trg_job_posting_versions_guard`:** inserts only while the posting is `DRAFT`/`HR_REFUSED`, starting `PENDING`; every column except the decision is immutable; a decision is taken once, on the current version of an editable posting.

---

## 9. `channel_plans`

**Purpose:** the AI's recommendation of distribution channels and captions for one **approved** version (spec step 4), plus the recruiter's choices. Asking again creates a new plan; all plans are kept.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| id | UUID | NN | uuid4 | **PK** |
| posting_version_id | UUID | NN | | **FK → job_posting_versions.id**, indexed |
| strategy_note | TEXT | NN | `''` | From the AI |
| warnings | JSONB | NN | `'[]'` | From the AI (e.g. caption too long) |
| channels | JSONB | NN | | One object per catalog channel (below) |
| decision | reviewdecision | NN | `PENDING` | Recruiter |
| decision_comment | TEXT | NULL | | |
| decided_by / decided_at | UUID / TIMESTAMPTZ | NULL | | **FK → users.id** |
| tokens | INTEGER | NN | 0 | |
| created_by | UUID | NN | | **FK → users.id** |
| created_at / updated_at | TIMESTAMPTZ | NN | now() | |

`channels` element:

```json
{"channel_id": "linkedin", "name": "LinkedIn", "type": "professional_network", "fit": "high",
 "reason": "...", "recommended": true, "ai_caption": "...",          <- from the AI, never changed
 "selected": true, "final_caption": "...",                            <- recruiter, while PENDING
 "published_at": "2027-01-10T09:00:00+00:00", "external_url": "https://..."}  <- after publication
```

**Constraints:** UNIQUE(`id`, `posting_version_id`); CHECKs `ck_channel_plans_channels` (non-empty array), `_warnings`, `_approved_has_selection` (`channels @> '[{"selected": true}]'`), `_decided`, `_tokens`.
**Trigger `trg_channel_plans_guard`:** inserts only for an `APPROVED` version of an editable posting; AI fields of every channel (and the channel list itself) can never change; `selected` / `final_caption` only while `PENDING`, on the current version; after the decision only `published_at` / `external_url` may change.

---

## 10. `applications`

**Purpose:** one candidate's application to one posting, with the exact CV submitted, its current status, the recruiter's summary (step 8), the manager's agreement and the HR Director's final decision (step 9).

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| id | UUID | NN | uuid4 | **PK** |
| job_posting_id | UUID | NN | | **FK → job_postings.id** |
| candidate_id | UUID | NN | | **FK → candidate_profiles.id** |
| cv_document_id | UUID | NN | | Composite **FK (cv_document_id, candidate_id) → candidate_documents(id, candidate_id)** |
| status | applicationstatus | NN | `SUBMITTED` | Current status (history in `application_status_history`) |
| submitted_at | TIMESTAMPTZ | NN | now() | |
| sent_to_evaluator_at | TIMESTAMPTZ | NULL | | When the recruiter sent the shortlisted candidate to the internal evaluator, who does not see the application before |
| recruiter_summary | TEXT | NULL | | Step 8: recruiter's synthesis of reports, tests and evaluations against the job criteria. Required to forward to HR |
| manager_decision | hiringdecision | NULL | | Step 9: the manager's position (SELECT / REJECT) |
| manager_decision_by | UUID | NULL | | **FK → users.id** (manager) |
| manager_decision_at | TIMESTAMPTZ | NULL | | |
| manager_comment | TEXT | NULL | | |
| decided_by | UUID | NULL | | **FK → users.id** (HR Director) – records the final decision |
| decided_at | TIMESTAMPTZ | NULL | | |
| decision_comment | TEXT | NULL | | |
| updated_at | TIMESTAMPTZ | NN | now() | |

Supporting documents (cover letter, diplomas…) are rows of `candidate_documents` with `application_id = applications.id`.

**Constraints**
- `uq_applications_posting_candidate`: UNIQUE(`job_posting_id`, `candidate_id`) – **no double application**
- `uq_applications_id_candidate`: UNIQUE(`id`, `candidate_id`) – target of the composite FK from `candidate_documents.application_id`
- `fk_applications_cv_owned`: (`cv_document_id`, `candidate_id`) → `candidate_documents(id, candidate_id)` – **the CV must belong to the applicant**
- `ck_applications_decision_pair`: `(decided_by IS NULL) = (decided_at IS NULL)`
- `ck_applications_manager_pair`: `(manager_decision IS NULL) = (manager_decision_by IS NULL) AND (manager_decision_by IS NULL) = (manager_decision_at IS NULL)`
- `ck_applications_summary_before_hr`: `status NOT IN ('PENDING_DECISION', 'ACCEPTED') OR recruiter_summary IS NOT NULL`
- `ck_applications_final_needs_manager`: `decided_by IS NULL OR manager_decision IS NOT NULL` – **HR cannot record a final decision without the manager's position**
- `ck_applications_accepted_agreed`: `status <> 'ACCEPTED' OR (decided_by IS NOT NULL AND manager_decision = 'SELECT')` – **both must approve the selection**
- `ck_applications_final_reject_agreed`: `NOT (status = 'REJECTED' AND decided_by IS NOT NULL) OR manager_decision = 'REJECT'` – **both must approve a final rejection**

**Indexes:** `ix_applications_candidate_submitted` (`candidate_id`, `submitted_at DESC`) – "my applications"; `ix_applications_posting_status` (`job_posting_id`, `status`) – recruiter pipeline; `ix_applications_cv_document_id`.
**Service rules:** `cv_document_id` must have `document_type = 'CV'` and `is_archived = false`; all `required_document_types` of the posting must be present (CV + supporting documents). **Trigger:** posting must be `PUBLISHED` and `now() <= application_deadline`.

---

## 11. `screening_reviews`

**Purpose:** the recruiter's screening of an application: comments, result (the score is optional and no longer asked). **Append-only**: a re-screening (e.g. after the candidate supplied missing information) adds a new row; the latest row is the current one.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| id | UUID | NN | uuid4 | **PK** |
| application_id | UUID | NN | | **FK → applications.id** |
| reviewer_id | UUID | NN | | **FK → users.id** (recruiter) |
| result | screeningresult | NN | | |
| score | SMALLINT | NULL | | 0–100 |
| comments | TEXT | NULL | | |
| created_at | TIMESTAMPTZ | NN | now() | |

**CHECKs**
- `ck_screening_reviews_score_range`: `score IS NULL OR score BETWEEN 0 AND 100`
- `ck_screening_reviews_reason_required`: `result = 'SHORTLIST' OR (comments IS NOT NULL AND btrim(comments) <> '')` – rejecting or asking for information requires a reason

**Indexes:** `ix_screening_reviews_application_created` (`application_id`, `created_at DESC`); `ix_screening_reviews_reviewer_id`.
**Manager input (spec step 6: "they may seek the manager's input"):** the manager of the request may add a screening review too. It is **advisory**: only a review written by a recruiter changes the application status (service rule; the author's role tells them apart).

---

## 12. `interviews`

**Purpose:** a scheduled evaluation session for an application: an interview, a test or a role-playing exercise (spec step 7). Scheduled by the **internal evaluator**. An application can have several rounds (additional evaluations requested at step 9).

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| id | UUID | NN | uuid4 | **PK** |
| application_id | UUID | NN | | **FK → applications.id** |
| round_number | SMALLINT | NN | 1 | 1, 2, 3… |
| interview_type | interviewtype | NN | | INTERVIEW / TEST / ROLE_PLAY |
| skills_to_assess | JSONB | NN | `'[]'` | Criteria of the rubric covered by this session; drives evaluator assignment ("based on the skills to be assessed") |
| interview_mode | interviewmode | NN | | IN_PERSON / VIDEO / PHONE |
| scheduled_start | TIMESTAMPTZ | NN | | |
| scheduled_end | TIMESTAMPTZ | NN | | |
| location | VARCHAR(255) | NULL | | Required for IN_PERSON |
| meeting_link | VARCHAR(500) | NULL | | Required for VIDEO |
| status | interviewstatus | NN | `SCHEDULED` | |
| candidate_instructions | TEXT | NULL | | Shown to the candidate |
| cancellation_reason | TEXT | NULL | | Required when CANCELLED |
| scheduled_by | UUID | NN | | **FK → users.id** (internal evaluator) |
| created_at | TIMESTAMPTZ | NN | now() | |
| updated_at | TIMESTAMPTZ | NN | now() | |

**Constraints**
- `uq_interviews_application_round`: UNIQUE(`application_id`, `round_number`)
- `ck_interviews_skills_array`: `jsonb_typeof(skills_to_assess) = 'array'`
- `ck_interviews_round`: `round_number >= 1`
- `ck_interviews_time_order`: `scheduled_end > scheduled_start`
- `ck_interviews_in_person_location`: `interview_mode <> 'IN_PERSON' OR location IS NOT NULL`
- `ck_interviews_video_link`: `interview_mode <> 'VIDEO' OR meeting_link ~* '^https://'`
- `ck_interviews_cancel_reason`: `status <> 'CANCELLED' OR cancellation_reason IS NOT NULL`

**Indexes:** `ix_interviews_application_id`; `ix_interviews_scheduled_start` (calendars); `ix_interviews_status`.
**Evaluators:** assigned through `evaluations` rows (one per evaluator) – see decision D5.

---

## 13. `evaluations`

**Purpose:** **(a)** assigns an evaluator to an interview and **(b)** holds that evaluator's independent assessment. One row per (interview, evaluator). Created as `PENDING` when assigned, becomes `SUBMITTED` when filled in, then read-only.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| id | UUID | NN | uuid4 | **PK** |
| interview_id | UUID | NN | | **FK → interviews.id** |
| evaluator_id | UUID | NN | | **FK → users.id** |
| status | evaluationstatus | NN | `PENDING` | |
| overall_score | SMALLINT | NULL | | 0–100, required when submitted |
| criteria_scores | JSONB | NULL | | Scores against the manager's rubric: `[{"criterion": "SQL", "score": 4, "comment": "..."}]` (1–5 per criterion); test results go here too |
| recommendation | evaluationrecommendation | NULL | | Required when submitted |
| comments | TEXT | NULL | | |
| assigned_by | UUID | NN | | **FK → users.id** (internal evaluator) |
| assigned_at | TIMESTAMPTZ | NN | now() | |
| submitted_at | TIMESTAMPTZ | NULL | | |
| updated_at | TIMESTAMPTZ | NN | now() | |

**Constraints**
- `uq_evaluations_interview_evaluator`: UNIQUE(`interview_id`, `evaluator_id`) – an evaluator is assigned/evaluates once per interview
- `ck_evaluations_score_range`: `overall_score IS NULL OR overall_score BETWEEN 0 AND 100`
- `ck_evaluations_submitted_complete`: `status <> 'SUBMITTED' OR (submitted_at IS NOT NULL AND overall_score IS NOT NULL AND recommendation IS NOT NULL)`
- `ck_evaluations_pending_empty`: `status = 'SUBMITTED' OR (submitted_at IS NULL AND overall_score IS NULL AND recommendation IS NULL)`
- `ck_evaluations_criteria_array`: `criteria_scores IS NULL OR jsonb_typeof(criteria_scores) = 'array'`

**Indexes:** `ix_evaluations_evaluator_status` (`evaluator_id`, `status`) – "my pending evaluations"; `ix_evaluations_interview_id`.
**Service rule:** `evaluator_id` must be an active user with role `OPERATIONAL_EVALUATOR`; `criteria_scores` criteria must come from the profile's `evaluation_rubric`.

---

## 14. `application_status_history`

**Purpose:** append-only log of **every** status change of an application: who, when, from what, to what, why.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| id | UUID | NN | uuid4 | **PK** |
| application_id | UUID | NN | | **FK → applications.id** |
| from_status | applicationstatus | NULL | | NULL only for the initial `SUBMITTED` row |
| to_status | applicationstatus | NN | | |
| changed_by | UUID | NULL | | **FK → users.id**; NULL = automatic system change (e.g. posting cancelled) |
| comment | TEXT | NULL | | |
| changed_at | TIMESTAMPTZ | NN | now() | |

**CHECKs**
- `ck_application_status_history_changed`: `from_status IS DISTINCT FROM to_status`
- `ck_application_status_history_initial`: `from_status IS NOT NULL OR to_status = 'SUBMITTED'`

**Indexes:** `ix_application_status_history_application_changed` (`application_id`, `changed_at`).
**Write path:** only through the service function `change_application_status()` – see decision D11.

---

## 15. `notifications`

**Purpose:** in-app messages to any user (candidate status updates, HR approvals, evaluation assignments…).

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| id | UUID | NN | uuid4 | **PK** |
| recipient_id | UUID | NN | | **FK → users.id** |
| notification_type | notificationtype | NN | | |
| title | VARCHAR(200) | NN | | |
| message | TEXT | NN | | |
| recruitment_request_id | UUID | NULL | | **FK → recruitment_requests.id** |
| application_id | UUID | NULL | | **FK → applications.id** |
| interview_id | UUID | NULL | | **FK → interviews.id** |
| read_at | TIMESTAMPTZ | NULL | | NULL = unread |
| created_at | TIMESTAMPTZ | NN | now() | |

**CHECKs**
- `ck_notifications_single_target`: `num_nonnulls(recruitment_request_id, application_id, interview_id) <= 1`

**Indexes:** `ix_notifications_recipient_created` (`recipient_id`, `created_at DESC`); partial `ix_notifications_recipient_unread` (`recipient_id`) WHERE `read_at IS NULL`.

**`notificationtype` labels:**
`REQUEST_SUBMITTED, REQUEST_APPROVED, REQUEST_REJECTED, REQUEST_CLARIFICATION_NEEDED, JOB_PROFILE_SUBMITTED, JOB_PROFILE_REVIEWED, RUBRIC_REQUESTED, STRATEGY_SUBMITTED, STRATEGY_REVIEWED, APPLICATION_RECEIVED, APPLICATION_STATUS_CHANGED, MANAGER_INPUT_REQUESTED, INTERVIEW_SCHEDULED, INTERVIEW_UPDATED, EVALUATION_ASSIGNED, EVALUATION_SUBMITTED, APPLICATIONS_FORWARDED_TO_HR, MANAGER_DECISION_RECORDED, FINAL_DECISION`

(Profile/strategy notifications point to their `recruitment_request_id`.)

---

## 16. Relationships and cardinalities

| # | Relationship | Cardinality | FK lives in | Why there |
|---|---|---|---|---|
| R1 | users – candidate_profiles | 1 : 0..1 | `candidate_profiles.user_id` (UNIQUE) | The profile depends on the user; UNIQUE turns 1:N into 1:1. Staff have no profile |
| R2 | candidate_profiles – candidate_documents | 1 : 0..N | `candidate_documents.candidate_id` | Many files per candidate |
| R2b | applications – candidate_documents (supporting) | 0..1 : 0..N | `candidate_documents.application_id` (+ candidate_id, composite) | Cover letter, diplomas submitted with one application |
| R3 | candidate_profiles – applications | 1 : 0..N | `applications.candidate_id` | Many applications per candidate |
| R4 | candidate_documents – applications | 1 : 0..N | `applications.cv_document_id` (+ candidate_id, composite) | The same CV version can be reused for several applications; each application points to exactly one |
| R5 | users – recruitment_requests | 1 : 0..N (requested_by), 0..1 : 0..N (reviewed_by) | `recruitment_requests` | Author / reviewer |
| R6 | recruitment_requests – job_postings | 1 : 0..N, at most 1 active | `job_postings.recruitment_request_id` | A new posting only after the previous one is closed / cancelled |
| R7 | job_postings – job_posting_versions | 1 : 0..N | `job_posting_versions.posting_id` | Full version history |
| R8 | job_postings → job_posting_versions (current) | 0..1 : 1 | `job_postings.current_version_id` (composite with id) | The version shown and submitted; FK cycle added after both tables |
| R9 | job_posting_versions – channel_plans | 1 : 0..N | `channel_plans.posting_version_id` | Plans for an approved version; `job_postings.channel_plan_id` points at the one submitted to HR |
| R10 | job_postings – applications | 1 : 0..N | `applications.job_posting_id` | Candidates apply to ads |
| R11 | applications – screening_reviews | 1 : 0..N | `screening_reviews.application_id` | Re-screening keeps history (D4) |
| R12 | applications – interviews | 1 : 0..N | `interviews.application_id` | Several rounds |
| R13 | interviews – evaluations | 1 : 0..N | `evaluations.interview_id` | One per evaluator |
| R14 | users – evaluations | 1 : 0..N | `evaluations.evaluator_id` | **interviews ↔ users is many-to-many, resolved through `evaluations`** |
| R15 | applications – application_status_history | 1 : 1..N | `application_status_history.application_id` | Every application has at least its SUBMITTED row |
| R16 | users – notifications | 1 : 0..N | `notifications.recipient_id` | |
| R17 | applications / interviews / recruitment_requests – notifications | 0..1 : 0..N each | `notifications.*_id` (nullable, at most one set) | Optional context link |
| R18 | users – (job_postings incl. rubric_prepared_by / hr_decided_by, job_posting_versions, channel_plans, screening_reviews, interviews, evaluations.assigned_by, applications.manager_decision_by / decided_by, status_history.changed_by) | 1 or 0..1 : 0..N | the child table | Actor / accountability columns ("record decisions, their authors, and their dates" – spec) |

The only many-to-many in the model is **interviews ↔ users (evaluators)**, implemented by `evaluations`.
