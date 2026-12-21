# Doxa AI service

Small FastAPI service next to `backend/`. The backend calls it; the browser never does.
LLM orchestration with **LangChain** (`langchain` + `langchain-openai`), FastAPI and Pydantic.
The organizers' gateway is OpenAI-compatible: one model, `ai-grid/Qwen/Qwen4-35B-A3B`, 25M-token quota.

## Where it goes

`ai/` sits NEXT TO `backend/`:

```
tc13DOXA/
├── backend/
├── frontend/
└── ai/                         <- this folder
    ├── app/
    │   ├── main.py             FastAPI app (+ /health)
    │   ├── llm.py              shared LangChain model: get_chat_model(), tokens_used()
    │   ├── request_assistant/
    │   │   ├── schema.py       shape of a hiring request + missing_fields() (pure code)
    │   │   ├── prompt.py       system prompt + user template (edit this to change behaviour)
    │   │   ├── service.py      turn() = prompt | model.with_structured_output(TurnOutput), retried once;
    │   │   │                   guard_draft() puts back items the model dropped silently
    │   │   └── router.py       POST /v1/request-assistant/turn  and  /completeness
    │   ├── posting/            steps 3-4: job posting draft + channels & captions (2 one-call workflows)
    │   │   ├── catalog.py      the channels the AI may choose from + the company paragraph (edit here)
    │   │   ├── schema.py       posting shape, guard, full text, missing_posting() (pure code)
    │   │   ├── prompt.py       draft + channels prompts
    │   │   ├── service.py      draft_posting(), plan_channels()
    │   │   └── router.py       POST /v1/posting/draft, /channels, /completeness   GET /channels/catalog
    │   ├── cv/                 step 6, part 1: CV PDF -> structured profile (once per CV)
    │   │   ├── text.py         PDF -> text, removes name / contacts (never sent to the LLM)
    │   │   ├── schema.py       profile shape, quote guard, durations, repairs of sloppy model output (pure code)
    │   │   ├── prompt.py       extraction prompt
    │   │   ├── service.py      build_record(): 1 call (+1 if the profile visibly misses entries)
    │   │   ├── chunks.py       profile -> one chunk per item (job / training / skill...), pure code
    │   │   ├── store.py        save profile + chunks (embedded) in the db, search_chunks()
    │   │   └── router.py       POST /v1/cvs/profile  (multipart: file + cv_id [+ as_of]) -> profile SAVED + indexed
│   │                       DELETE /v1/cvs/{cv_id} -> removed from the index
    │   ├── screening/          step 6, part 2: pre-screening of the applicants of a posting
    │   │   ├── rank.py         stage 1, free: score per requirement x evidence weight (the table to tune)
    │   │   ├── prompt.py       stage-2 judge prompt
    │   │   ├── service.py      screen(): rank all, LLM judges the top N citing item ids, code suggests
    │   │   │                   shortlist / to_review / not_a_fit + a draft reason
    │   │   └── router.py       POST /v1/screening/run
    │   ├── search/             free question over the CVs ("who did data analysis in banking?")
    │   │   ├── service.py      hybrid retrieval -> group by CV -> ONE LLM call citing item ids
    │   │   └── router.py       POST /v1/search
    │   ├── db.py               SQLAlchemy + pgvector: tables of the `ai` schema (cv_profile, cv_chunk)
    │   ├── embeddings.py       local multilingual-e5-base through LangChain (no tokens)
    │   ├── api_common.py       X-AI-Key check + LLM error -> HTTP code (shared by routers)
    ├── scripts/                chat_cli.py, simulate.py (LLM plays the manager), posting_demo.py, samples.py,
    │                           profile_sample.py (profiles for 20 varied CVs -> data/profiles/, gitignored),
    │                           load_profiles.py (data/profiles/*.json -> database, no tokens),
    │                           screening_demo.py, search_demo.py
    ├── docker-compose.yml      local Postgres + pgvector (until we plug into Neon)
    ├── tests/                  free tests (fake LLM, no API key) + test_live.py (real call, opt-in)
    ├── .env.example  requirements.txt  pytest.ini
```

Future features get their own folder + router: `app/rag/`, `app/assistant/`, `app/workflows/`.

## Setup (Windows, from inside `ai/`)

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
if (!(Test-Path .env)) { copy .env.example .env }    (only creates .env if missing: never erases your key)
(then open .env and replace put-your-key-here with your key)
```

## How to test, in this order

1. **Free tests (no key needed)** -> `pytest -q` expected: `158 passed, 5 deselected`
   **One real call** (uses ~2k tokens) -> `pytest -m live -s` prints the bot's first answer
2. **Start the server** -> `uvicorn app.main:app --reload --port 8001`
   - open http://localhost:8001/
     health expected: `"llm_configured": true`
   - open http://localhost:8001/docs <- interactive page, click an endpoint -> "Try it out"
   - `/v1/request-assistant/completeness` with body `{}`: works without a key, lists what is missing
   - `/v1/request-assistant/turn` with body `{"message": "I need a versatile developer"}`
     -> copy `draft` and `history` from the response into the next call's body, with a new `message`.
3. **Talk to it in the terminal** -> `python -m scripts.chat_cli` (`/draft` shows the draft, `/quit` exits)
4. **Automatic conversation** -> `python -m scripts.simulate nassim` and `python -m scripts.simulate dev`
   Run each 3-5 times (LLMs vary). Read the transcript, not only the PASS/FAIL lines.
5. **Posting demo (steps 3-4)**  ->  `python -m scripts.posting_demo`   (~6k tokens)
   draft from Nassim's approved request -> regenerate "plus court" -> channels ranking + captions
6. **CV profiles** -> `python -m scripts.profile_sample` (20 varied CVs, ~120k tokens, 1-3 min)
   or `python -m scripts.profile_sample CV-0003 CV-0209`. CVs folder: `CV_DIR` env var
   (default `D:\Dev_Projects\TC\CV-ATS-400-DZ`). Open the JSON files in `data/profiles/` to review them.
7. **Database + RAG index** (no tokens) -> start Docker Desktop, then
   `docker compose up -d` then `python -m scripts.load_profiles --ask "Power BI dans une banque"`
   (first run downloads the embedding model, ~1.1 GB). Database tests: `pytest -m db`.
   All 400 CVs: `python -m scripts.profile_sample --all` (resumable, ~30-45 min, ~2.5M tokens), then load_profiles.
8. **Pre-screening** -> `python -m scripts.screening_demo dev 8` (developer request, LLM judges the top 8, ~15k tokens)
   or `nassim 5`, or `dev 0` (ranking only, free)
9. **Free search** -> `python -m scripts.search_demo "Who has built a mobile app with Flutter?"` (~2.5k tokens)

What a good turn looks like: ONE question, with a suggested answer, short; `missing:` gets shorter;
it challenges contradictions; it never submits; the draft contains only what the manager said or accepted.

## Errors you may see

| Code | Meaning                                                                                             |
| ---- | --------------------------------------------------------------------------------------------------- |
| 503  | `LLM_API_KEY` missing in `.env`                                                                     |
| 502  | model returned unusable output twice, or provider error (bad key, quota, wrong model name, refusal) |
| 401  | `AI_SERVICE_KEY` is set and the `X-AI-Key` header is missing/wrong                                  |
| 422  | bad request body (e.g. empty `message`)                                                             |

## How a turn works (LangChain)

```
ChatPromptTemplate(system prompt, user template with draft / MISSING / last 6 messages / message)
  | chat_model.with_structured_output(TurnOutput, method="function_calling")   <- forced tool call, Pydantic-validated
  | check (raise if invalid)
  .with_retry(2 attempts)
then guard_draft(): restores responsibilities/requirements the model dropped without listing them in removed_ids
```

The service is **stateless**: the caller sends the draft + history every turn. No LangChain memory on purpose
(the draft ends up in the backend DB anyway; nothing is lost if this service restarts).

LangSmith tracing is off. To debug a chain, set `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` in `.env`
(it sends prompts, so candidate data, to LangSmith: don't leave it on).

## For the backend team (sketch, adapt names to your settings)

```python
# backend/app/integrations/ai_client.py
import httpx
from app.core.config import settings   # add AI_SERVICE_URL (http://localhost:8001) and AI_SERVICE_KEY

async def request_assistant_turn(payload: dict) -> dict:
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(
            f"{settings.AI_SERVICE_URL}/v1/request-assistant/turn",
            json=payload,                                   # {draft, history, message}
            headers={"X-AI-Key": settings.AI_SERVICE_KEY},
        )
        r.raise_for_status()
        return r.json()                                     # {draft, message, quick_replies, missing, ready, history, tokens}
```

Backend route (e.g. `POST /api/v1/recruitment/assistant/turn`): check the user is a manager, forward to the AI,
return the result. If the AI is down -> return a clear error so the UI falls back to the manual form.

## CV ingestion (what the backend calls)

`POST /v1/cvs/profile` (multipart: `file` = the PDF, `cv_id` = the backend's document id, max 64 chars,
optional `as_of` = date received, YYYY-MM-DD) builds the profile AND saves it with its embedded chunks in the
`ai` schema, so `/v1/screening/run` and `/v1/search` see it immediately. Same `cv_id` again = replaced.
Answers 503 *before* any LLM call when `DATABASE_URL` is not set (no tokens spent on a profile we could not keep).
`DELETE /v1/cvs/{cv_id}` removes a CV from the index (204, idempotent).
The `ai` schema, its tables and the `vector` extension are created at startup when `DATABASE_URL` is set.
