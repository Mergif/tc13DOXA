# DOXA – Database Testing Plan

> Status: **IMPLEMENTED.** 219 tests: database rules (`tests/db/`), AI client (`tests/integrations/`) and API endpoints of steps 3-4 (`tests/api/`). How to run them and what each folder covers: [steps-3-4-postings.md §5](steps-3-4-postings.md#5-how-to-test-it-yourself).

### How to run

```bash
pip install -r requirements-dev.txt
# any EMPTY PostgreSQL database that is NOT the main one; the suite runs `alembic upgrade head` on it
TEST_DATABASE_URL="postgresql://user:password@host/doxa_test" .venv/bin/pytest tests -q
```

The suite refuses to run if `TEST_DATABASE_URL` equals the main `DATABASE_URL`, and every test is rolled back.

---

## 1. Test setup

| Choice | Reason |
|---|---|
| **PostgreSQL, never SQLite** | The schema relies on PostgreSQL features: native enums, JSONB, partial unique indexes, composite FKs, `num_nonnulls`, regex CHECKs, triggers. SQLite would silently skip most of them and the tests would lie. |
| Database = a **dedicated Neon branch** (`test`) or a local `postgres:18` container | Never the main Neon branch: tests create and destroy data. Configured with `TEST_DATABASE_URL`; the test suite refuses to start if it equals `DATABASE_URL`. |
| Schema created by **`alembic upgrade head`** once per session | Tests the real migrations, not `SQLModel.metadata.create_all()` (which could differ). |
| Each test runs inside a transaction that is **rolled back** | Fast and isolated; no cleanup code. Tests that need two concurrent sessions use real commits and clean up explicitly. |
| Tools | `pytest`, `httpx` / FastAPI `TestClient`, small factory helpers (`make_user(role=...)`, `make_published_posting()`, `make_candidate_with_cv()`) |

Layout:

```text
tests/
  conftest.py              engine, session-per-test, client, factories
  db/                      constraint tests – raw inserts, expect IntegrityError
  services/                workflow / transition tests
  api/                     permission and HTTP status tests
  migrations/              upgrade / downgrade round trip
```

---

## 2. Constraint tests (`tests/db/`) – the database itself refuses bad data

Each test inserts directly through the session and asserts `sqlalchemy.exc.IntegrityError` (or `DBAPIError` for CHECK / trigger errors).

### Relationships and ownership
- [ ] A second `candidate_profiles` row for the same `user_id` fails (one profile per user).
- [ ] `candidate_documents` with an unknown `candidate_id` fails (FK).
- [ ] Application whose `cv_document_id` belongs to **another** candidate fails (composite FK).
- [ ] Supporting document whose `application_id` is another candidate's application fails (composite FK).
- [ ] Supporting document of type `CV` fails (`ck_candidate_documents_supporting_not_cv`).
- [ ] Posting whose `recruitment_strategy_id` belongs to a **different** job profile fails (composite FK).
- [ ] Deleting a `candidate_documents` row used by an application fails (`RESTRICT`).
- [ ] Deleting a user referenced anywhere fails (`RESTRICT`).

### Duplicates
- [ ] Second application with the same (`job_posting_id`, `candidate_id`) fails.
- [ ] Same evaluator assigned twice to one interview fails.
- [ ] Two `VALIDATED` job profiles for one request fail (partial unique).
- [ ] Two `APPROVED` strategies for one profile fail.
- [ ] Two interviews with the same `round_number` for one application fail.
- [ ] Duplicate `storage_key` fails.
- [ ] `users.email` in uppercase fails (`ck_users_email_lowercase`).

### CHECK constraints (one test per CHECK, parametrized)
- [ ] `number_of_positions = 0`; `size_bytes = 0` and `> 10 MiB`; unsupported `mime_type`; bad checksum.
- [ ] `linkedin_url = 'http://evil.com'` fails; valid LinkedIn URL passes.
- [ ] `job_profiles.status = VALIDATED` without `validated_by` fails.
- [ ] `CHANGES_REQUESTED` without `review_comment` fails.
- [ ] Posting `PUBLISHED` without `published_at` fails; deadline before `published_at` fails.
- [ ] Screening `REJECT` without comment fails; `SHORTLIST` without score fails; score 101 fails.
- [ ] Interview `scheduled_end <= scheduled_start` fails; `IN_PERSON` without location fails; `VIDEO` with `http://` link fails.
- [ ] Evaluation `SUBMITTED` without `recommendation` fails; `PENDING` with a score fails.
- [ ] Application `ACCEPTED` without `decided_by` fails; `decided_by` without `decided_at` fails.
- [ ] **Dual approval:** `ACCEPTED` with `manager_decision = NULL` or `REJECT` fails; final `REJECTED` (with `decided_by`) with `manager_decision = SELECT` fails; `decided_by` set without any `manager_decision` fails.
- [ ] `PENDING_DECISION` without `recruiter_summary` fails.
- [ ] Rubric set without `rubric_prepared_by` fails; empty rubric array fails.
- [ ] Posting whose `required_document_types` does not contain `CV` fails.
- [ ] Request with empty `required_skills` fails.
- [ ] History row with `from_status = to_status` fails; first row not `SUBMITTED` fails.
- [ ] Notification with both `application_id` and `interview_id` fails.
- [ ] Empty `required_skills` / `sourcing_channels` array fails; JSONB object where an array is expected fails.

### Triggers (candidate eligibility at database level)
- [ ] Inserting an application on a `DRAFT` posting fails.
- [ ] … on a `CLOSED` or `CANCELLED` posting fails.
- [ ] … after `application_deadline` fails.
- [ ] Publishing a posting whose profile is not `VALIDATED` fails.
- [ ] Publishing a posting whose strategy is not `APPROVED` fails.
- [ ] Creating a job profile for a `PENDING` / `REJECTED` request fails.
- [ ] Happy path: approved request → validated profile → approved strategy → published posting → application succeeds.

---

## 3. Workflow tests (`tests/services/`)

### Candidate registration and upload
- [ ] `POST /auth/register` creates a `CANDIDATE` even if the body sends `"role": "hr_director"`.
- [ ] Registering twice with the same email (any letter case) returns 409.
- [ ] Uploading a CV of exactly `MAX_UPLOAD_BYTES` succeeds; one byte more returns 413 and **no file and no row** are left behind.
- [ ] A `.pdf` file whose content is not a PDF is refused.
- [ ] A candidate cannot upload to, or list, another candidate's documents.

### Application submission
- [ ] Candidate without a profile cannot apply.
- [ ] Candidate must pass a CV (`document_type = CV`); a `DIPLOMA` id is refused; an archived CV is refused.
- [ ] Posting requires `["CV", "DIPLOMA"]` → application without a diploma is refused; with one it succeeds and the diploma row has `application_id` set.
- [ ] Successful submission creates **exactly**: 1 application (`SUBMITTED`), 1 history row (`NULL → SUBMITTED`, `changed_by` = candidate), the expected notifications – and all in one transaction (force an error in the notification step → nothing is saved).
- [ ] Applying twice returns a clean "already applied" error, not a 500.
- [ ] **Concurrency:** two sessions submit the same application at the same time → exactly one succeeds.

### Status transitions (one parametrized test over the full matrix)
- [ ] For every (from, to) pair in decisions §2.4: allowed pairs succeed, **every other pair is refused** (generated: all 10 × 10 combinations).
- [ ] Step 9 end to end: recruiter forwards (`PENDING_DECISION`) → manager records `SELECT` → HR Director records `ACCEPTED`. HR Director trying to accept **before** the manager, or when the manager said `REJECT`, gets a clear 409.
- [ ] Additional evaluation: `PENDING_DECISION → INTERVIEW_SCHEDULED` clears `manager_decision`; a new round number is used.
- [ ] Interviews cannot be scheduled while the profile has no rubric.
- [ ] A manager's screening review does not change the application status; a recruiter's does.
- [ ] Every successful change adds exactly one history row with correct `from_status`, `to_status`, `changed_by`, and `applications.status` equals the latest `to_status`.
- [ ] Final statuses (`ACCEPTED`, `REJECTED`, `WITHDRAWN`) accept no further transition.
- [ ] `ACCEPTED` sets `decided_by` / `decided_at`.
- [ ] Withdrawal cancels pending interviews.
- [ ] Cancelling a posting rejects its open applications with `changed_by = NULL` and a comment.
- [ ] The candidate receives a notification for each status change visible to them.

### Other workflows
- [ ] Recruitment request: `NEEDS_CLARIFICATION → PENDING` by the owner works; by another manager is refused.
- [ ] Validating job profile v2 archives v1; v1 can no longer be edited.
- [ ] Re-screening after `NEEDS_INFORMATION` adds a second review; the latest one is returned as current.
- [ ] Evaluation can be submitted only by its evaluator, only once, only when the interview is `COMPLETED`; editing after submission is refused.
- [ ] Assigning a user who is not an active `OPERATIONAL_EVALUATOR` to an interview is refused.
- [ ] `INTERVIEW_COMPLETED` is reached only when every evaluation is `SUBMITTED` or `CANCELLED`.

---

## 4. Permission tests (`tests/api/`)

Parametrized over the 6 roles × each endpoint, asserting 200/201, 403 or 404.

- [ ] Only `HR_DIRECTOR` can approve requests, validate profiles, approve strategies, record the final decision.
- [ ] Only `RECRUITER` can create job profiles, create/publish postings, screen applications and forward them to HR.
- [ ] Only `INTERNAL_EVALUATOR` can assign evaluators and schedule interviews.
- [ ] Only the `MANAGER` who owns the request can write the rubric and record `manager_decision`.
- [ ] A candidate sees **only their own** profile, documents, applications, interviews, notifications (another candidate's id → 404, not 403, so ids cannot be probed).
- [ ] A candidate never sees screening scores, evaluation scores or internal comments.
- [ ] An evaluator sees only applications for interviews they are assigned to (has an `evaluations` row).
- [ ] An evaluator cannot read other evaluators' evaluations before submitting their own.
- [ ] A manager sees only applications for postings that come from **their own** requests.
- [ ] A deactivated user gets 403 on every endpoint.
- [ ] A candidate cannot set `role` through the registration endpoint.

---

## 5. Migration tests (`tests/migrations/`)

- [ ] `alembic upgrade head` on an empty database succeeds.
- [ ] `alembic downgrade base` then `upgrade head` again succeeds (all enums dropped and recreated).
- [ ] After `upgrade head`, `alembic check` reports **no difference** between models and database (catches model/migration drift).
- [ ] M0 on a copy of the real data (Neon branch of main): removes `HR_EVALUATOR` and the `hr.evaluator@doxa.local` user; refuses if another user still has that role.
- [ ] M1 on the same copy succeeds; the 6 remaining seeded users and existing requests pass the new CHECKs.

---

## 6. Definition of done for the database layer

1. All checklists above pass on a fresh Neon test branch.
2. `alembic check` is clean.
3. The ERD in `database-erd.md` still matches the models (reviewed in the PR).
4. No test uses SQLite; no test touches the main Neon branch.
