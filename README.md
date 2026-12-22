<div align="center">

<img src="front/public/logo.png" alt="DOXA TALENT" width="380">

### Make every hire count.

A recruitment platform that follows a hire from the manager's first request to the final decision,<br>
with AI that helps at each step and people who make every decision.

![React](https://img.shields.io/badge/React_19-20232A?logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL_+_pgvector-4169E1?logo=postgresql&logoColor=white)
![LangChain](https://img.shields.io/badge/LangChain-1C3C3C?logo=langchain&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)

[The challenge](#the-challenge) · [Features](#features) · [Quick start](#quick-start) · [Demo accounts](#demo-accounts) · [Architecture](ARCHITECTURE.md)

</div>

---

## The challenge

**Doxa Talent is our team's solution to Training Camp XIII (TC XIII), organised by the ETIC club.**

In the camp's scenario, an internal audit at a company called Doxa found that its recruitment was
hard to follow: information was scattered, decisions were poorly documented, teams struggled to
coordinate, and access to confidential candidate data was poorly controlled.

Acting as consultants, each team had to design and build a system that:

- covers the **nine steps** of the process, from the manager's need to HR's final decision;
- gives **six stakeholders** their own space, with only the information their role needs;
- keeps a **record of decisions**, with their authors and dates;
- uses **AI** to help with at least one difficult situation.

The project brings together the camp's four tracks: UI/UX design, frontend, backend and agent-based AI.

## Features

### The nine steps

| Step | Who | What they do in Doxa Talent |
|---|---|---|
| 1. Need | Manager | Describes the need in a form or by chatting with the AI assistant |
| 2. Review | HR Director | Approves, rejects or asks for clarification |
| 3. Job posting | Recruiter | Edits, regenerates or approves the AI's first draft |
| 4. Channels | Recruiter, HR Director | Adjusts the suggested channel plan, gets HR's approval, then publishes |
| 5. Applications | Candidate | Creates a profile, uploads a CV and applies |
| 6. Screening | Recruiter | Reviews the AI ranking, shortlists or rejects, then sends candidates to the coordinator |
| 7. Interviews | Coordinator, evaluators | Schedules interviews, then scores candidates on the manager's rubric |
| 8. Summary | Recruiter | Summarises the evaluations for HR and the manager |
| 9. Decision | Manager, HR Director | Both must agree before the decision is recorded |

### How we answered the innovation scenarios

| Situation in the brief | Our answer | Status |
|---|---|---|
| A manager asks for a "versatile developer" | A chat asks the missing questions and separates essential skills from those that can be learned after hiring | Available |
| A recruiter receives hundreds of CVs | CVs are ranked against the posting, with quotes from each CV as evidence. Free questions such as *"Who has done data analysis in banking?"* are supported | Available |
| An evaluator drops out | They declare it in the app, and the coordinator is notified and picks a replacement or a new slot. The API can also propose evaluators and free slots | Available; AI proposals through the API only |
| The manager and evaluators disagree | A decision-support module compares opinions and lists points to check | Prototype in `ai/`, not connected yet |

### Principles

- **People decide.** The AI writes, ranks and suggests. It never changes an application's status.
- **The AI shows its evidence.** CV verdicts quote the passages they rely on.
- **Privacy first.** Names and contact details are removed from CVs before the language model reads them.
- **The backend has the last word.** It checks every permission and every change of step, whatever the interface shows.

## Architecture

![Architecture of Doxa Talent](architecture-schema.svg)

| Folder | Role | Built with |
|---|---|---|
| [`front/`](front) | One interface, six role-based spaces | React 19, TypeScript, Vite, Tailwind CSS 4 |
| [`backend/`](backend) | Business rules, permissions, data, files, notifications | FastAPI, SQLModel, Alembic, PostgreSQL |
| [`ai/`](ai) | Request assistant, writing, CV screening and search (RAG) | FastAPI, LangChain, pgvector, sentence-transformers |

The browser only talks to the backend, and only the backend talks to the AI service.

## Quick start

### What you need

- **Docker** with Compose
- **A PostgreSQL database with the `pgvector` extension**, for example a free [Neon](https://neon.tech) project.
  Compose doesn't start a database.
- **An API key for an OpenAI-compatible language model**, for the AI features
- About **2 GB of free memory** for the AI service

### 1. Get the code and create the settings files

```bash
git clone https://github.com/Mergif/tc13DOXA.git
cd tc13DOXA
cp backend/.env.example backend/.env
cp ai/.env.example ai/.env
```

### 2. Fill them in

| File | Variable | Value |
|---|---|---|
| `backend/.env` | `DATABASE_URL` | `postgresql://user:password@host/dbname?sslmode=require` (replace the SQLite example, which isn't supported) |
| `backend/.env` | `SECRET_KEY` | A long random value, for example from `openssl rand -hex 32` |
| `ai/.env` | `DATABASE_URL` | The same database, starting with `postgresql+psycopg://` |
| `ai/.env` | `LLM_API_KEY`, `LLM_MODEL`, `LLM_BASE_URL` | Your model provider |
| both | `AI_SERVICE_KEY` | The same random value in both files |

Uploaded files go to an S3-compatible bucket if you fill in the `AWS_*` variables. Otherwise they
stay in a Docker volume. Never commit the `.env` files.

### 3. Start

```bash
docker compose up -d --build
```

Open **http://localhost:8080**. The database tables are created automatically.

The first build is long: it downloads PyTorch and a 1.1 GB embedding model. To use another port, set
`DOXA_PORT`, for example `DOXA_PORT=9000 docker compose up -d`.

### 4. Add demo data (optional)

```bash
docker compose exec backend python -m app.database.seed_demo --with-ai
```

This adds accounts, requests, a published posting written by the AI, and applications at different
stages. It only adds what is missing. Without `--with-ai`, it creates no posting and no applications.

## Demo accounts

These accounts come from the demo data. The password is `password123` for all of them.

| Role | Email |
|---|---|
| Manager | `manager@doxa.local` |
| HR Director | `hr.director@doxa.local` |
| Recruiter | `recruiter@doxa.local` |
| Interview coordinator | `coordinator@doxa.local` |
| Evaluator | `operational@doxa.local` |
| Candidate | `candidate@doxa.local` |

> [!WARNING]
> This password is public. For an instance that others can reach, choose your own when you create the
> demo data: `docker compose exec -e SEED_PASSWORD=your-password backend python -m app.database.seed_demo`.

## Development

You need Python 3.13 and Node.js 22. For a local database, `ai/docker-compose.yml` starts PostgreSQL
with pgvector on port 5444:

```bash
docker compose -f ai/docker-compose.yml up -d
```

Use `postgresql://doxa:doxa@localhost:5444/doxa` in `backend/.env`, and the same address starting with
`postgresql+psycopg://` in `ai/.env`. Then start each service in its own terminal:

```bash
# AI service: http://localhost:8001/docs
cd ai
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8001
```

```bash
# Backend: http://localhost:8000/docs
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

```bash
# Frontend: http://localhost:5173
cd front
cp .env.example .env
npm ci
npm run dev
```

On Windows, activate the environment with `.venv\Scripts\activate`.

### Tests

More than 480 automated tests cover the backend and the AI service. They use a fake language model, so
they need no API key.

```bash
# Backend: needs an empty, disposable PostgreSQL database, never your real one
cd backend
pip install -r requirements-dev.txt
TEST_DATABASE_URL=postgresql://user:password@localhost:5432/doxa_test pytest

# AI service
cd ai
pytest

# Frontend: type check and production build
cd front
npm run build
```

## Deployment

[`render.yaml`](render.yaml) describes a deployment on [Render](https://render.com):

- **Backend:** Docker service. It applies the database migrations when it starts.
- **Frontend:** static site. Set `VITE_API_BASE_URL` to the backend's address followed by `/api/v1`, and
  add the site's address to `FRONTEND_ORIGINS` on the backend.
- **AI service:** turned off by default, because it needs a plan with about 2 GB of memory.

## Known limits

- The scheduling agent and decision support in `ai/` work on their own but aren't connected to the platform.
- AI interview proposals exist in the API but have no page yet.
- The AI only reads CVs in PDF format.
- Background AI jobs run inside the backend, so a restart loses the job in progress.
- Pages refresh every 20 seconds rather than instantly.

## Documentation

| Document | What it covers |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Services, statuses, data, security and AI flows |
| [Database schema](backend/docs/database-schema.md) | Every table, column and rule |
| [Database diagram](backend/docs/database-erd.md) | How the tables are related |
| [Design decisions](backend/docs/database-design-decisions.md) | Why the data model looks this way |
| [AI service](ai/README.md) | How each AI feature works and how to test it |
| [Design system](front/DESIGN.md) | Colours, typography and interface rules |

## The team

Built by a team of campers during Training Camp XIII. See everyone who
[contributed to the code](https://github.com/Mergif/tc13DOXA/graphs/contributors).

Thank you to the ETIC club and the camp's trainers for the challenge.

---

<div align="center">
<sub>Doxa Talent · Training Camp XIII · An educational project with fictional demo data.</sub>
</div>
