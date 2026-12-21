# DOXA – SQLModel Implementation Plan

> Status: **IMPLEMENTED on 2026-12-21** – migrations `d3e5f7a9b1c2`, `e4f6a8b0c2d4`, `f7a9b1c3d5e6`, `b2d4f6a8c0e1` (steps 3-4 reshape) applied to Neon (head `b2d4f6a8c0e1`).

## 0. What was actually done (differences from the plan below)

| Plan | Implemented |
|---|---|
| Seven migrations M0–M7 | **Three**: `d3e5f7a9b1c2` = M0 (remove `HR_EVALUATOR`), `e4f6a8b0c2d4` = M1–M6 (all tables, enums, CHECKs, server defaults; the FK cycle added with `op.create_foreign_key` after `applications`), `f7a9b1c3d5e6` = M7 (the four triggers). Fewer, larger migrations were simpler to review and test as one unit. |
| Neon test branch | `neonctl` is not installed, so the migrations were tested on a throwaway **local PostgreSQL 16** first: upgrade, `alembic check` (no drift), full downgrade, re-upgrade, and the M0 refusal path. Then applied to Neon (PostgreSQL 18) and `alembic check` run there too. |
| `Relationship(...)` attributes on models | **Not declared yet.** Models have the FK columns and constraints only. Several tables have composite FKs that share columns (e.g. `candidate_id`), which makes ORM relationships need `overlaps=`/`viewonly`; they will be added with the API endpoints that navigate them. |
| Pydantic shapes for JSONB | Only for `recruitment_requests.required_skills` (`RequiredSkill`), because that endpoint exists. Others come with their endpoints. |
| — | Found by the tests: nullable JSONB columns stored Python `None` as JSON `null` instead of SQL `NULL`. Fixed with `JSONB(none_as_null=True)` in `app/models/base.py`. |
| — | `POST /recruitment/requests` now requires `reason`, `responsibilities`, `required_skills`. |
| — | Seed (`init_db.py`) creates 6 users; `hr.evaluator@doxa.local` was deleted from Neon by `d3e5f7a9b1c2`. |


---

## 1. Principles

1. **Preserve existing work.** `User`, `RecruitmentRequest`, the three migrations and the seed are kept. Changes to existing tables are **additive** (new CHECKs, new server defaults) in new migrations. No existing migration is edited.
2. **Commit first.** Two migrations (`a4b82f91c6d3`, `c21d769a4b11`) and several modified files are currently uncommitted. Commit them before adding new migrations so the history stays reviewable.
3. **Small migrations, reviewed by hand.** Autogenerate is a draft. Every migration is read before it runs, especially for enums, partial indexes, composite FKs and triggers (autogenerate gets these wrong or misses them).
4. **Test on a Neon branch first.** Create a Neon *branch* of the database (a free copy-on-write clone), run `alembic upgrade head` and `alembic downgrade -1` there, then on the main branch.

---

## 2. Preparation (before any new model)

| Step | File | What |
|---|---|---|
| P1 | `app/models/base.py` *(new)* | Set a naming convention on `SQLModel.metadata`: `pk_%(table_name)s`, `fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s`, `uq_%(table_name)s_%(column_0_N_name)s`, `ix_%(table_name)s_%(column_0_N_name)s`. **Do not** add a `ck` template – the existing CHECK `check_positive_number_of_positions` would be renamed in the model and diverge from the database. Name every new CHECK explicitly instead. |
| P2 | `app/models/base.py` | Helpers to avoid repetition: `uuid_pk()`, `created_at_field()`, `updated_at_field()` (with `server_default=func.now()`), `pg_enum(EnumCls, name)` returning `sa.Enum(EnumCls, name=..., create_type=False)` so that migrations control enum creation. |
| P3 | `app/models/enums.py` *(new)* | All new enums in one module (no import cycles): `RequestReason`, `EducationLevel`, `HiringDecision`, `JobProfileStatus`, `RecruitmentStrategyStatus`, `JobPostingStatus`, `DocumentType`, `ApplicationStatus`, `ScreeningResult`, `InterviewType`, `InterviewMode`, `InterviewStatus`, `EvaluationStatus`, `EvaluationRecommendation`, `NotificationType`. Existing `UserRole` and `RecruitmentRequestStatus` stay where they are. |
| P4 | `app/core/config.py` | Add `UPLOAD_DIR` / storage settings and `MAX_UPLOAD_BYTES` (default 5 MiB, must stay ≤ the 10 MiB DB ceiling) – no DB change. |

Enum style: `class X(str, Enum)` with lowercase **values** (like the existing code). PostgreSQL stores the **names** (UPPERCASE), consistent with `userrole`.

---

## 3. Model by model

All classes inherit `SQLModel, table=True`. Relationship lists use string annotations under `TYPE_CHECKING` to avoid circular imports. Only relationships that the API actually navigates are declared; the others are plain FK columns (fewer surprises with lazy loading).

| # | Class | Table | Module | Foreign keys | Relationships (`Relationship(...)`) | Special constraints |
|---|---|---|---|---|---|---|
| 1 | `User` *(exists)* | users | `models/user.py` | – | `candidate_profile: CandidateProfile \| None` (`uselist=False`) | add CHECKs `ck_users_email_lowercase`, `ck_users_candidate_no_department` |
| 2 | `RecruitmentRequest` *(exists)* | recruitment_requests | `models/recruitment.py` | requested_by, reviewed_by → users | `job_profiles: list[JobProfile]` | add fields `reason`, `responsibilities`, `required_skills`; CHECKs `ck_recruitment_requests_reviewed`, `..._comment_required`, `..._skills`. Update `RecruitmentRequestCreate` schema accordingly |
| 3 | `CandidateProfile` | candidate_profiles | `models/candidate.py` *(new)* | user_id → users (unique) | `user`, `documents`, `applications` | URL / range CHECKs; `skills` = `sa_column=Column(JSONB, nullable=False, server_default='[]')` |
| 4 | `CandidateDocument` | candidate_documents | `models/candidate.py` | candidate_id → candidate_profiles; composite `ForeignKeyConstraint(["application_id","candidate_id"], ["applications.id","applications.candidate_id"], use_alter=True)` | `candidate` | `UniqueConstraint("id","candidate_id")`, size/mime/checksum CHECKs; GIN `Index(..., text("to_tsvector('simple', coalesce(extracted_text, ''))"), postgresql_using="gin")` |
| 5 | `JobProfile` | job_profiles | `models/job.py` *(new)* | recruitment_request_id, created_by, validated_by, rubric_prepared_by | `recruitment_request`, `strategies`, `postings` | `UniqueConstraint(request, version)`; partial unique `Index(..., unique=True, postgresql_where=text("status = 'VALIDATED'"))`; rubric CHECKs |
| 6 | `RecruitmentStrategy` | recruitment_strategies | `models/job.py` | job_profile_id, created_by, reviewed_by | `job_profile`, `postings` | `UniqueConstraint("id","job_profile_id")`; partial uniques; JSONB CHECKs |
| 7 | `JobPosting` | job_postings | `models/job.py` | job_profile_id; composite `ForeignKeyConstraint(["recruitment_strategy_id","job_profile_id"], ["recruitment_strategies.id","recruitment_strategies.job_profile_id"])`; created_by, published_by | `job_profile`, `strategy`, `applications` | publish/close CHECKs |
| 8 | `Application` | applications | `models/application.py` *(empty today)* | job_posting_id; candidate_id; composite `ForeignKeyConstraint(["cv_document_id","candidate_id"], ["candidate_documents.id","candidate_documents.candidate_id"])`; manager_decision_by; decided_by | `posting`, `candidate`, `cv_document`, `supporting_documents`, `screening_reviews`, `interviews`, `status_history` | `UniqueConstraint("job_posting_id","candidate_id")`, `UniqueConstraint("id","candidate_id")`; dual-approval CHECKs |
| 9 | `ApplicationStatusHistory` | application_status_history | `models/application.py` | application_id, changed_by | `application` | CHECKs; **no update/delete endpoints** |
| 10 | `ScreeningReview` | screening_reviews | `models/application.py` | application_id, reviewer_id | `application` | score/reason CHECKs |
| 11 | `Interview` | interviews | `models/interview.py` *(empty today)* | application_id, scheduled_by | `application`, `evaluations` | `UniqueConstraint(application, round)`; mode CHECKs |
| 12 | `Evaluation` | evaluations | `models/evaluation.py` *(empty today)* | interview_id, evaluator_id, assigned_by | `interview` | `UniqueConstraint(interview, evaluator)`; PENDING/SUBMITTED CHECKs |
| 13 | `Notification` | notifications | `models/notification.py` *(empty today)* | recipient_id, recruitment_request_id, application_id, interview_id | none | `num_nonnulls` CHECK; partial unread index |

**The one FK cycle** (`applications.cv_document_id → candidate_documents` and `candidate_documents.application_id → applications`): mark the `candidate_documents` side `use_alter=True` so `create_all()` (used by nothing in production, but by tools) adds it with `ALTER TABLE` after both tables exist. In Alembic it is naturally handled: M2 creates `candidate_documents` without `application_id`; M4 adds the column and the FK after creating `applications`. Both relationships between the two classes need explicit `foreign_keys=`.

**Several FKs to `users` in the same table** (e.g. `created_by` + `validated_by`): any `Relationship` to `User` must specify `sa_relationship_kwargs={"foreign_keys": "[JobProfile.created_by]"}`, otherwise SQLAlchemy cannot tell which column to use. Simplest: don't declare those relationships at all; load users by id when needed.

**JSONB fields:** `skills: list[str] = Field(default_factory=list, sa_column=Column(JSONB, nullable=False, server_default=text("'[]'::jsonb")))`. Validate the inner shape with Pydantic schemas in `app/schemas/`, the DB CHECK only guards the top-level type.

**`app/models/__init__.py`:** import every model in dependency order (users → recruitment → candidate → job → application → interview → evaluation → notification) so `SQLModel.metadata` sees them all for Alembic.

---

## 4. Migration order (no circular dependencies)

Every FK points "upward" in this list, so each migration only references tables that already exist.

| Migration | Content | Depends on |
|---|---|---|
| M0 `remove_hr_evaluator_role` | Code first: remove `HR_EVALUATOR` from `UserRole`, `ROLE_PERMISSIONS`, `User.is_evaluator`, and the seed list in `init_db.py`. Migration: delete the seeded user `hr.evaluator@doxa.local` (no other table references users yet), refuse to continue if any *other* user still has that role, then rebuild the `userrole` type without the label (same technique as the existing downgrade of `c21d769a4b11`). Downgrade re-adds the label. | head `c21d769a4b11` |
| M1 `harden_existing_tables` | enum `requestreason`; new columns `reason`, `responsibilities`, `required_skills` on `recruitment_requests` (added with a temporary server default, then default dropped); CHECKs on `users` and `recruitment_requests`; `server_default now()` on their timestamps. **Before adding a CHECK, the migration verifies existing rows comply** (it fails with a clear message otherwise; today they all do). | head `c21d769a4b11` |
| M2 `candidate_tables` | enums `educationlevel`, `documenttype`; tables `candidate_profiles`, `candidate_documents` (without `application_id` yet) | users |
| M3 `job_profile_strategy_posting` | enums `jobprofilestatus`, `recruitmentstrategystatus`, `jobpostingstatus`; tables `job_profiles`, `recruitment_strategies`, `job_postings` (+ partial and composite constraints) | recruitment_requests |
| M4 `applications` | enums `applicationstatus`, `hiringdecision`, `screeningresult`; tables `applications`, `application_status_history`, `screening_reviews`; then `ALTER TABLE candidate_documents ADD application_id` + composite FK + CHECK | job_postings, candidate_documents |
| M5 `interviews_evaluations` | enums `interviewtype`, `interviewmode`, `interviewstatus`, `evaluationstatus`, `evaluationrecommendation`; tables `interviews`, `evaluations` | applications |
| M6 `notifications` | enum `notificationtype`; table `notifications` | all above |
| M7 `workflow_triggers` | PL/pgSQL triggers: `job_postings` publish gate, `applications` insert gate (published + deadline), `job_profiles` insert gate (request approved), `recruitment_strategies` insert gate (profile validated) | all above |

Every `downgrade()` drops in reverse order: indexes → tables → **enum types** (the existing `a4b82f91c6d3` already shows the pattern). Downgrades are only for development; nothing destructive is run against Neon main without your go-ahead.

---

## 5. Code that comes with the models (after approval, in this order)

1. Pydantic schemas (`app/schemas/`) for create/read of each entity – inner JSONB shapes validated here.
2. Permissions added to `Permission` / `ROLE_PERMISSIONS`: `CANDIDATE_PROFILE_MANAGE`, `CANDIDATE_DOCUMENT_UPLOAD`, `JOB_PROFILE_MANAGE` (recruiter), `RUBRIC_PREPARE` (manager), `EVALUATOR_ASSIGN` (internal evaluator), `APPLICATION_FORWARD` (recruiter, step 8), `NOTIFICATION_VIEW_OWN`. Existing `CANDIDATE_OPINION_GIVE` (manager) is reused for screening input and the `manager_decision`; existing `SHORTLIST_SUBMIT` maps to forwarding to HR; existing `DECISION_MAKE` (HR Director) records the final decision.
3. Services (`app/services/`):
   - `application_service.submit_application()` – one transaction: eligibility checks → insert application → insert history `NULL → SUBMITTED` → notifications.
   - `application_service.change_application_status()` – the single status write path (design decision D11) with the transition table from decisions §2.4.
   - `storage_service` – save file, compute SHA-256, return storage key.
4. Routers (`app/api/v1/`): candidates, documents, job profiles, strategies, postings, applications, interviews, evaluations, notifications. Fill the existing empty files; register them in `router.py`.
5. Candidate flow (in scope, decision R1):
   - `POST /auth/register` – public; creates a `users` row with role forced to `CANDIDATE` (email lower-cased, password hashed, phone required).
   - `PUT /candidates/me/profile` – location, LinkedIn, portfolio, headline, summary, experience, education, skills.
   - `POST /candidates/me/documents` – multipart upload. The API checks the size **while streaming** and stops at `MAX_UPLOAD_BYTES` (default 5 MiB) with `413`, checks the real file type from its first bytes (not just the extension), computes SHA-256, saves the file, then inserts the row.
   - `GET /postings` (published only) and `POST /postings/{id}/applications`.
6. Seed: extend `init_db.py` with one approved request → validated profile → approved strategy → published posting, so the candidate flow can be tried immediately.
