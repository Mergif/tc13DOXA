# Steps 3-4 – Job posting and recruitment channels (backend)

The **AI service** (`ai/`, owned by the AI team) writes the posting and recommends channels.
This backend **calls it, validates its answers, saves them as versions, and runs the approvals**.
It never generates text itself.

```
manager request (APPROVED, with job_request)
  └─ recruiter: posting ─ AI draft ─ regenerate / manual edit ─ approve version
       └─ AI channel plan ─ select channels, edit captions ─ approve plan ─ submit
            └─ HR Director: approve ─ recruiter publishes (deadline) ─ records where each channel was posted ─ close
                     └─ or refuse (comment) ─ recruiter revises ─ resubmits
```

## 1. Configuration (`backend/.env`)

| Variable | Default | Meaning |
|---|---|---|
| `AI_SERVICE_URL` | `http://localhost:8001` | Where the AI service runs |
| `AI_SERVICE_KEY` | *(empty)* | Same value as `AI_SERVICE_KEY` in `ai/.env`; sent as `X-AI-Key`. Never put it in code |
| `AI_SERVICE_TIMEOUT` | `120` | Seconds to wait for an AI answer (minimum 90) |

## 2. Endpoints (`/api/v1/postings`)

REC = recruiter, HRD = HR Director, MGR = manager who made the request (read only).

| Method & path | Who | What |
|---|---|---|
| `POST /postings` | REC | Start a posting for an APPROVED request that has a `job_request` |
| `GET /postings?status=&recruitment_request_id=` | REC, HRD, MGR (own) | List, with the current title |
| `GET /postings/{id}` | REC, HRD, MGR (own) | Posting + current version + submitted channel plan |
| `GET /postings/channel-catalog` | REC, HRD | Channels the AI can recommend |
| `POST /postings/{id}/draft` | REC | AI first draft → version 1 (`{"terms": {...}}`) |
| `POST /postings/{id}/regenerate` | REC | AI revision → new version (`{"instruction", "base_version_id"?, "terms"?}`) |
| `POST /postings/{id}/versions` | REC | Manual edit → new version; AI only checks completeness (`{"content", "base_version_id"?}`) |
| `GET /postings/{id}/versions` | read roles | History, newest first |
| `GET /postings/{id}/versions/{vid}` | read roles | One version with content |
| `POST /postings/{id}/versions/{vid}/approve` \| `/refuse` | REC | Only the current version; approval needs `ready = true` |
| `POST /postings/{id}/versions/{vid}/channel-plans` | REC | AI channel plan for the APPROVED current version (`{"channels": ["linkedin"]}` optional). Call again = another plan |
| `GET /postings/{id}/versions/{vid}/channel-plans` | read roles | All plans of a version |
| `GET /postings/{id}/channel-plans/{pid}` | read roles | One plan |
| `PATCH /postings/{id}/channel-plans/{pid}` | REC | `{"channels": [{"channel_id", "selected"?, "final_caption"?}]}` – AI captions are kept |
| `POST /postings/{id}/channel-plans/{pid}/approve` \| `/refuse` | REC | Approval: ≥ 1 selected channel, each with a final caption |
| `POST /postings/{id}/submit` | REC | To HR (`{"channel_plan_id"?}` – default: last approved plan). Notifies HR Directors |
| `POST /postings/{id}/hr-approve` | HRD | Optional comment. Notifies the recruiter |
| `POST /postings/{id}/hr-refuse` | HRD | Comment required. Notifies the recruiter |
| `POST /postings/{id}/publish` | REC | `{"application_deadline": "2027-03-31T23:59:00+01:00"}`. Notifies the manager |
| `POST /postings/{id}/publications` | REC | Record where a channel was posted: `{"channel_id", "external_url"?, "published_at"?}` |
| `POST /postings/{id}/close` | REC | Stop applications |
| `POST /postings/{id}/cancel` | REC | Abandon an unpublished posting |

`POST /recruitment/requests` accepts an optional `job_request` (the AI's `JobRequest` format, see
`app/integrations/ai_schemas.py`). Without it a posting cannot be started (422).

## 3. Errors

| Code | When |
|---|---|
| 403 | Wrong role (e.g. HR editing, recruiter approving for HR) |
| 404 | Posting / version / plan not found, or belongs to another posting |
| 409 | Not possible now: posting with HR, version not current or not ready, already decided, … – `detail` says why |
| 422 | Invalid input, request without `job_request`, refusal without comment, deadline in the past |
| 502 | AI service failed, rejected our key (check `AI_SERVICE_KEY`), or answered something invalid |
| 503 | AI service unreachable or has no LLM key |
| 504 | AI service did not answer within `AI_SERVICE_TIMEOUT` |

On **any** AI error nothing is saved. If the posting changed while the AI was working (e.g. cancelled), the AI answer is discarded (409).

## 4. Where the code is

| File | Role |
|---|---|
| `app/integrations/ai_client.py` | HTTP calls to the AI service, error mapping |
| `app/integrations/ai_schemas.py` | Shapes exchanged with the AI service (validated before saving) |
| `app/services/postings.py` | Posting creation, versions (draft / regenerate / manual edit), numbering under a lock |
| `app/services/channel_plans.py` | Version decision, channel plans, plan decision |
| `app/services/posting_workflow.py` | Submit, HR decision, publish, publication record, close, cancel |
| `app/api/v1/postings.py` | Endpoints (thin) |
| `app/models/job.py` + migration `b2d4f6a8c0e1` | Tables and database guards (triggers) |

## 5. How to test it yourself

### Automated tests (no AI, no tokens, no Neon)

The suite needs an **empty PostgreSQL database that is not the main one** (it refuses the main `DATABASE_URL`).
Every test is rolled back. The AI service is replaced by a fake.

```bash
cd backend
# one-time: a private local PostgreSQL in ~/doxa-testdb
initdb -D ~/doxa-testdb -U postgres --auth=trust
pg_ctl -D ~/doxa-testdb -o "-p 55432 -k /tmp" -l ~/doxa-testdb/log start
psql -h /tmp -p 55432 -U postgres -c "create database doxa_test"

TEST_DATABASE_URL="postgresql://postgres@/doxa_test?host=/tmp&port=55432" .venv/bin/pytest tests -q
```

| Folder | What it checks |
|---|---|
| `tests/db/` | The database refuses invalid states (versions immutable, AI captions frozen, workflow order, …) and concurrent version numbering |
| `tests/integrations/` | AI client: requests sent, error mapping (401/422/502/503/timeout/down), invalid answers rejected |
| `tests/api/` | Every endpoint, every role, every refusal, and one test walking the whole journey request → closed posting |

### By hand in the browser

1. Start the backend: `.venv/bin/uvicorn app.main:app --reload --reload-dir app` → http://127.0.0.1:8000/docs
2. Start the AI service (AI team's folder, with its LLM key): `uvicorn app.main:app --port 8001` inside `ai/`.
   Without it, draft / regenerate / channel plans / catalog return 503 – everything else works.
3. In `/docs`, **Authorize** as `manager@doxa.local` / `password123`, create a request **with `job_request`**;
   as `hr.director@doxa.local`, approve it; as `recruiter@doxa.local`, follow the order of section 2.

⚠️ Everything created through `/docs` is saved in the database in `.env` (Neon). There is no delete endpoint.
