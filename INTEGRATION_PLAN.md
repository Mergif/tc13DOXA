# Backend ↔ AI integration (branch `integration-back-ai`)

Handoff file: a new session can continue from here without re-asking. Decisions are final (agreed 2026-12-21).
`backend` and `agentic-rayane` are untouched; everything lands in `integration-back-ai`.

## Flow
manager chats with request assistant (DRAFT request) → submit → HR approves → backend auto-creates posting and
AI drafts it (background) → recruiter edits/regenerates/approves version → backend auto-asks channel plan
(background) → recruiter submits → HR approves → publish → candidates apply with PDF CV → CV profiled+indexed
(background) → recruiter runs AI screening (background) → recruiter decides → RAG search for staff.

## Decisions
- Q2 Only the backend calls the AI (X-AI-Key). Browser never talks to `ai/`.
- Q3 Chat stored on the request: new status `DRAFT`, JSONB column `assistant` on `recruitment_requests`
  (`{"history": [...], "missing": [...], "ready": bool, "quick_replies": [...]}`); draft JobRequest in `job_request`.
- Q11 Submit: department = manager's `users.department` (else required in body); `reason` category from body;
  chat free-text reason → `description`; number_of_positions = Σ positions.count; responsibilities = joined
  texts; required_skills = requirements (essential = MUST_HAVE).
- Q12 Drafts saved loosely as AI returns them; strict JobRequest validation + AI `missing` empty on submit.
- Manager may keep chatting and resubmit after NEEDS_CLARIFICATION (→ PENDING).
- Q4/Q5 HR approve returns at once; background task creates posting + AI draft with EMPTY terms. Failure → posting
  stays DRAFT, recruiter retries with existing draft endpoint.
- Q6 Channel plan generated in background when recruiter approves a version.
- Q7 AI tables in the same Neon DB, schema `ai`, owned by the AI service (not counted in the 13 tables).
- Q8 CVs PDF only (other documents still PDF/DOCX).
- Q10 DONE (commit f77ee86): `/v1/cvs/profile` saves profile+chunks; `DELETE /v1/cvs/{cv_id}`; ai tables at startup.
- Q13 JSONB column `ai_screening` on `applications` (last suggestion, reason, verdicts, evidence, run_at).
  Recruiter decision stays in `screening_reviews`.
- Q14 CV profiled in background when candidate APPLIES (cv_id = candidate_documents.id), not at upload.
  Recruiter clicks "run AI screening" per posting → background over applicants with an indexed CV.
- Q15 RAG search: recruiter + HR director over all applicants' CVs; manager only applicants of own postings;
  candidates never.
- Q16 backend `.env`: AI_SERVICE_URL=http://localhost:8001, AI_SERVICE_KEY (generated, same in ai/.env);
  ai/.env DATABASE_URL = Neon neondb with `postgresql+psycopg://`. Tests always fake the AI.
- Q9 Scheduling assistant + decision helper: merged, NOT wired (MockBackend) — later step.

## Checklist
- [x] P0 branch + merge agentic-rayane + CV persistence fix in ai/
- [x] P1 ai_client: request-assistant turn, cvs profile/delete, screening run, search (+ schemas)
- [x] P2 migration: DRAFT status, nullable legacy cols with CHECK, `assistant` JSONB, `applications.ai_screening`
- [x] P3 request assistant endpoints: start draft, turn, submit, (resubmit after clarification)
- [x] P4 auto posting draft after HR approve; auto channel plan after version approve (background)
- [x] P5 CV PDF only; profile on apply (background); unindex when CV archived
- [x] P6 AI screening run + read endpoints
- [x] P7 RAG search endpoint with permissions
- [x] P7b tests for P1-P7 (tests/api/test_ai_integration_api.py, tests/integrations/test_ai_client.py)
- [x] P8 env (.env files written, git-ignored), 270 backend + 158 ai tests, alembic check, commit
- [x] P9a migration c3e5a7b9d1f2 applied to Neon neondb (2026-12-21; still 13 tables)
- [ ] P9b fill LLM_API_KEY in ai/.env, start ai service, live smoke test (real CV)
- [x] P10a pushed origin/integration-back-ai
- [ ] P10b frontend integration

Tests (from backend/): local PG cluster or temp Neon DB via TEST_DATABASE_URL; AI tests from ai/: `.venv/bin/pytest -q`.

## Where things are (code done, uncommitted until P8)
- migration `backend/alembic/versions/c3e5a7b9d1f2_ai_integration.py` (DRAFT, assistant, ai_screening, AI_TASK_* notif types)
- `backend/app/services/request_assistant.py` + routes in `api/v1/recruitment.py` (/requests/assistant, /{id}/assistant, /{id}/submit, DELETE draft)
- `backend/app/services/ai_jobs.py` (JobRunner, background jobs) hooked in recruitment approve, postings approve_version, applications submit
- `backend/app/api/v1/ai.py` (POST/GET /postings/{id}/ai-screening, POST /search/cvs)
- tests/api/conftest.py: get_job_runner override + savepoint release (jobs share the test connection)
- CV uploads: PDF only (services/applications.py store_upload)
- Unindex on CV archive: not needed (CVs are only indexed once used in an application, which keeps them).

## Run it locally
1. `cd ai && pip install -r requirements.txt` (first CV downloads the ~1.1 GB embedding model); put LLM_API_KEY in ai/.env
2. `cd ai && uvicorn app.main:app --port 8001`   (creates schema `ai` + pgvector in neondb at startup)
3. `cd backend && alembic upgrade head && uvicorn app.main:app --reload`
Background jobs use a 600 s AI timeout; results arrive as AI_TASK_COMPLETED / AI_TASK_FAILED notifications.

## New endpoints (backend, /api/v1)
- POST /recruitment/requests/assistant {message} -> DRAFT + first reply (assistant.last_reply, quick_replies, missing, ready)
- POST /recruitment/requests/{id}/assistant {message};  POST /recruitment/requests/{id}/submit {reason, department?}
- DELETE /recruitment/requests/{id} (draft only)
- POST /postings/{id}/ai-screening {top_n} (202, recruiter);  GET /postings/{id}/ai-screening
- POST /search/cvs {question, posting_id?, language?}
- automatic: HR approve -> posting + AI draft; version approve -> channel plan; apply -> CV indexed

# Front ↔ back integration (front repo qyhafid-bit/tcv-front-2, cloned in tc13DOXA/front, branch integration-front-back-ai)
Decisions (2026-12-22, all "yes"; user has push rights on the front repo):
- F1 keep pages/UI; replace DoxaContext internals with real API calls via new `front/src/api/` (backend DTOs + mappers to front types)
- F2 manager AI assistant page + floating chat = real request assistant (chat → ready → submit with reason dropdown); classic form kept as fallback
- F3 recruiter posting workspace in campaigns page (auto draft, terms, regenerate, approve/refuse, channel plan edit/approve, submit, publish); HR posting review
- F4 backend `GET /api/v1/jobs` (published + open, public fields only) + candidate jobs page, PDF CV upload, apply
- F5 hide from menu (code kept): messages, audit log, password reset, verify, 2FA, Google Calendar
- F6 remove mock fallback/localStorage data for connected features; demo data = backend seed_demo
- F7 `front/` in tc13DOXA/.gitignore (done)
Base URL `VITE_API_BASE_URL=http://localhost:8000/api/v1`; toasts show backend `detail`.

## Front checklist
- [x] B1 backend GET /jobs (+tests)
- [x] A1 src/api client + DTO types + mappers
- [x] A2 DoxaContext on real API (auth, requests, applications, interviews, notifications)
- [x] A3 manager assistant chat (page + floating)
- [x] A4 recruiter posting workspace + HR posting review
- [x] A5 candidate jobs page + CV upload + apply
- [x] A6 AI screening + CV search in recruiter screening / search pages
- [x] A7 hide unsupported menu items; `npm run build` clean; live test with local backend + seed
- [~] A8 front committed (4448b9b on integration-front-back-ai); push refused (403 for GitHub user Mergif): needs collaborator access or a fork

Also done: rubric editor (manager), interview scheduling + completion (coordinator), evaluation form on the rubric, recruiter forward, sign-up page. Live check: local backend (local DB + local storage) + seed, front API calls all OK; AI calls fail cleanly without the AI service. Still to test: the AI flows with the real LLM key.
