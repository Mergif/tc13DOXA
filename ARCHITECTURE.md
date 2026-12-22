# Doxa Talent: architecture

Doxa Talent manages a recruitment from the manager's request to the final hiring decision.
AI helps with writing, ranking and searching. **People make every decision.**

## 1. Overview

![Architecture diagram of Doxa Talent](architecture-schema.svg)

| Part | Role | Main technologies | Local port |
|---|---|---|---|
| `front/` | Pages for the six roles | React 19, TypeScript, Vite, Tailwind CSS 4 | 5173 |
| `backend/` | Business rules, access rights, data, notifications | FastAPI, SQLModel, Alembic, psycopg 3 | 8000 |
| `ai/` | Request chat, posting drafts, channels, CV reading, screening, search | FastAPI, LangChain, pgvector, sentence-transformers | 8001 |

Main rules:

- **The browser only calls the backend.** The backend calls the AI service.
- **The backend is the authority.** The front hides unavailable actions, but the backend checks every right and status again.
- **The AI only suggests.** It never changes an application's status.
- **The two services own separate tables.** The AI service only touches the `ai` schema. Both schemas can live in one database.

## 2. Repository

```text
tc13DOXA/
├── front/src/
│   ├── api/            HTTP client, endpoint calls, types, API-to-page mapping
│   ├── context/        DoxaContext: session, shared data, actions, 20 s refresh
│   ├── pages/          one folder per role, plus auth and shared
│   └── components/     shared UI
├── backend/
│   ├── app/api/v1/     HTTP endpoints
│   ├── app/services/   business rules and background AI jobs
│   ├── app/models/     database tables and enums
│   ├── app/schemas/    request and response shapes
│   ├── app/integrations/  AI client and object storage
│   ├── app/core/       settings, passwords, JWT, permissions
│   ├── app/middleware/ request id, logging, error handling
│   ├── alembic/        database migrations
│   └── tests/
├── ai/app/
│   ├── request_assistant/  step 1: chat that builds a request
│   ├── posting/            steps 3-4: draft and channels
│   ├── cv/                 CV to profile, chunks and index
│   ├── screening/          step 6: ranking and evidence
│   ├── search/             questions over CVs
│   ├── assistant/          scheduling agent (not called by the backend)
│   └── decision/           decision support (not called by the backend)
└── render.yaml         deployment
```

## 3. Roles

| Role in the code | Who | Main actions |
|---|---|---|
| `manager` | Hiring manager | Create requests, prepare the evaluation rubric, give a position on candidates |
| `hr_director` (`drh` in the front) | HR Director | Review requests, approve postings and channels, record the final decision |
| `recruiter` | Recruiter | Manage postings, screen applications, forward the summary |
| `internal_evaluator` | Interview coordinator | Schedule interviews, assign and replace evaluators |
| `operational_evaluator` | Evaluator | Submit evaluations, declare unavailability |
| `candidate` | Candidate | Apply, send documents, confirm interviews |

Permissions are defined in `backend/app/models/user.py`. Rights on a specific record are checked
separately: for example, a manager only sees applications to their own requests.

## 4. The nine steps

| Step | Who | What happens | AI |
|---|---|---|---|
| 1. Request | Manager | Fills in the form or uses the chat | Asks for missing information |
| 2. HR review | HR Director | Approves, rejects or asks for clarification | |
| 3. Posting | Recruiter | Edits, approves or regenerates a version | First draft, prepared after HR's approval |
| 4. Channels and publishing | Recruiter, HR Director | Plan submitted to HR, then published | Recommends channels and writes captions |
| 5. Application | Candidate | Creates a profile, uploads a CV, applies | Reads and indexes the CV |
| 6. Screening | Recruiter | Reviews, asks for information, shortlists or rejects, then sends shortlisted candidates to the coordinator | Ranks CVs and quotes its evidence |
| 7. Interviews | Coordinator, evaluators | Schedules, then evaluates against the rubric | |
| 8. Summary | Recruiter | Forwards the evaluations to HR and the manager | |
| 9. Decision | Manager, then HR Director | Both must agree, or HR plans another interview | |

### Application status

```mermaid
stateDiagram-v2
    [*] --> submitted
    submitted --> under_review
    submitted --> needs_information
    submitted --> shortlisted
    under_review --> needs_information
    under_review --> shortlisted
    needs_information --> under_review
    shortlisted --> interview_scheduled
    interview_scheduled --> shortlisted: interview cancelled
    interview_scheduled --> interview_completed
    interview_completed --> interview_scheduled: another interview
    interview_completed --> pending_decision: forwarded
    pending_decision --> interview_scheduled: another interview
    pending_decision --> accepted
    pending_decision --> rejected
```

Not drawn, to keep it readable: an application can also be `rejected` at any point up to
`shortlisted`, and `withdrawn` by the candidate at any point before a final decision.

`change_status()` in `backend/app/services/applications.py` applies these rules and records every
change in `application_status_history`.

### Posting status

`draft → pending_hr → hr_approved → published → closed`. HR can also answer `hr_refused`, which
returns the posting to the recruiter. A posting can be `cancelled`.

## 5. Data

```mermaid
erDiagram
    users ||--o{ recruitment_requests : creates
    users ||--o| candidate_profiles : has
    recruitment_requests ||--o{ job_postings : leads_to
    job_postings ||--o{ job_posting_versions : has
    job_posting_versions ||--o{ channel_plans : has
    job_postings ||--o{ applications : receives
    candidate_profiles ||--o{ applications : submits
    candidate_profiles ||--o{ candidate_documents : owns
    applications ||--o{ application_status_history : records
    applications ||--o{ screening_reviews : has
    applications ||--o{ interviews : has
    interviews ||--o{ evaluations : has
    users ||--o{ evaluations : fills_in
    users ||--o{ notifications : receives
```

- **Backend:** 13 tables. Only Alembic changes them; nothing is created when the app starts.
- **AI service:** `ai.cv_profile` (structured profile) and `ai.cv_chunk` (searchable pieces with vectors).
- **Assigning an evaluator** means creating their row in `evaluations`, with status `pending`.
- **Files** are stored in object storage, or in a local folder during development. They are only
  served through the backend, after an access check.

Full details: [database schema](backend/docs/database-schema.md), [diagram](backend/docs/database-erd.md)
and [design decisions](backend/docs/database-design-decisions.md).

## 6. AI

### Background jobs

Slow AI work runs after the HTTP response, using FastAPI `BackgroundTasks`
(`backend/app/services/ai_jobs.py`).

| Trigger | Job |
|---|---|
| HR approves a request | Create the posting and its first draft |
| Recruiter approves a version | Prepare the channel plan |
| Candidate applies | Read and index the CV |
| Recruiter starts AI screening | Index missing CVs, then rank the applicants |

```mermaid
sequenceDiagram
    participant R as Recruiter
    participant B as Backend
    participant A as AI service
    participant L as LLM
    R->>B: Start AI screening
    B-->>R: Accepted
    B->>A: Request + CV ids
    A->>A: Rank all CVs (vectors, no LLM)
    A->>L: Judge the best CVs
    L-->>A: Verdicts with evidence
    A-->>B: Ranking and suggestions
    B->>B: Save and notify
    B-->>R: Results at the next refresh
```

The request chat, CV search and manual regeneration are answered directly, without a background job.

### How CVs are used

1. The text is extracted from the PDF. Name and contact details are removed before the LLM sees it.
2. The LLM builds a structured profile, which the code checks against quotes from the CV.
3. The profile is split into pieces. Their vectors are computed by a model running inside the AI
   service (`multilingual-e5-base`), so nothing is sent out for this.
4. Search combines meaning and keywords, and only covers the CVs the backend allows.

CVs and other user text are marked as untrusted data in the prompts, to limit prompt injection.

### When the AI fails

The backend answers 502, 503 or 504 and saves no invented result. Background jobs send an
`ai_task_failed` notification.

## 7. Security

- **Passwords:** Argon2.
- **Sessions:** JWT, 60 minutes by default. The token only holds the user id; the role is read from
  the database at each request, so changes apply immediately.
- **AI service:** protected by `X-AI-Key`. Set `AI_REQUIRE_KEY=true` in production.
- **CORS:** only the addresses in `FRONTEND_ORIGINS`.
- **Uploads:** 5 MB maximum, with the content checked.
- **Evaluation conditions:** visible to the manager who wrote them, the coordinator and the
  evaluators; hidden from the recruiter, HR and the candidate.

## 8. API

All backend routes start with `/api/v1`. Interactive documentation is at `/docs` on each service.

| Area | Routes |
|---|---|
| Sign-in | `/auth` |
| Requests and chat | `/recruitment/requests` |
| Postings, versions, channels | `/postings` |
| Public job offers | `/jobs` |
| Candidate profile and documents | `/candidates` |
| Applications and screening | `/applications` |
| Interviews and evaluators | `/interviews`, `/evaluators` |
| Rubric and evaluations | `/postings/{id}/rubric`, `/evaluations` |
| Decisions | `/applications/{id}/forward`, `/manager-decision`, `/decision` |
| AI screening and search | `/postings/{id}/ai-screening`, `/search/cvs` |
| Notifications | `/notifications` |

## 9. Configuration and deployment

Copy each `.env.example` to `.env`. Never commit the real values.

| Part | Main variables |
|---|---|
| Front | `VITE_API_BASE_URL` |
| Backend | `DATABASE_URL`, `SECRET_KEY`, `FRONTEND_ORIGINS`, `AI_SERVICE_URL`, `AI_SERVICE_KEY`, `S3_BUCKET`, `AWS_*`, `SMTP_*` |
| AI | `DATABASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_BASE_URL`, `AI_SERVICE_KEY`, `AI_REQUIRE_KEY` |

- **Backend:** `render.yaml` deploys it to Render with Docker. The container runs
  `alembic upgrade head` before starting.
- **AI service:** has a Dockerfile and needs about 2 GB of RAM. Its Render section is commented out.
- **Front:** `render.yaml` deploys it as a static site.
- **Docker:** `docker-compose.yml` runs the three services together; see the [README](README.md).

Run locally, with one terminal per service, after installing each part's dependencies:

```bash
cd ai && uvicorn app.main:app --port 8001
cd backend && alembic upgrade head && uvicorn app.main:app --port 8000
cd front && npm run dev
```

Backend tests need `TEST_DATABASE_URL` to point to a disposable PostgreSQL database; see
[database testing](backend/docs/database-testing.md).

## 10. Known limits

- Background jobs run inside the backend process. A restart, or Render's free plan going to sleep,
  loses the job in progress, and it must be started again by hand.
- The front refreshes every 20 seconds; there is no live connection.
- The AI reads PDF CVs only. DOCX files can be uploaded but aren't analysed.
- The scheduling agent and decision support in `ai/` exist but aren't connected to the backend.
- The front's password reset and account verification pages have no matching backend route.
