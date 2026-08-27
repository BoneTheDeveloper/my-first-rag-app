---
phase: 4
title: "Phase 4: Frontend UI (Chainlit)"
status: todo
priority: P1
effort: 4h
dependencies: [3]
---

# Phase 4: Frontend UI (Chainlit)

## Overview

Put a Chainlit chat UI in front of the Phase 3 `/chat` endpoint, persist threads to the Chainlit
tables created in Phase 1, restore prior conversations via `@cl.on_chat_resume`, and make the browser
the primary entry point instead of the terminal loop at `src/rag_app/api/cli.py:25-38`.

This phase also performs the migration's final cleanup: Chroma comes out of the tree — gated on
plan.md Unresolved Q#3, which must be confirmed with the user before the Delete list is executed.

Acceptance for this phase is a **manual E2E run** (upload → ask → refresh → resume), matching
`docs/project-roadmap.md` Phase 4's stated intent. Automated tests cover the pieces that can be
covered; the resume behavior spans a browser session and is verified by hand.

## Requirements

- [ ] `chainlit run chainlit_app.py` serves a working chat UI
- [ ] A single-user password login is registered and `CHAINLIT_AUTH_SECRET` is set (AD-5 — prerequisite
      for every history/resume requirement below)
- [ ] Asking a question in the UI returns an answer sourced from pgvector, via the FastAPI `/chat` route
- [ ] A PDF attached in the chat is ingested through `/ingest`
- [ ] Threads and messages are written to the `threads`/`steps` tables from Phase 1
- [ ] The thread history sidebar lists prior threads (returns 401 without AD-5's login)
- [ ] `@cl.on_chat_resume` restores a prior thread's message history after a browser refresh
- [ ] `api/cli.py` no longer owns the RAG pipeline; it calls the same service `/chat` uses
- [ ] `README.md` documents the new run sequence (compose → alembic → uvicorn → chainlit)
- [ ] Chroma removal decision executed per the user's answer to Unresolved Q#3

## Architecture

### Runtime topology (two processes)

```text
browser ──► chainlit (:8000)  ──HTTP──►  uvicorn / FastAPI (:8001)  ──asyncpg──►  Postgres:5432
                  │                                                                   ▲
                  └──────────── SQLAlchemyDataLayer (threads, steps) ──────────────────┘
```

Chainlit is kept as a **separate process** talking to FastAPI over HTTP rather than mounted into the
FastAPI app. Rationale: `docs/system-architecture.md` §2.1-2.2 describes a decoupled UI and backend,
and `docs/data-flow.md` step C shows Chainlit *forwarding* the question to the chat route. Mounting
would collapse that boundary and make the `/chat` contract untestable in isolation. Cost: two commands
to start, and FastAPI must move to a non-default port (Chainlit defaults to 8000) — document
`--port 8001` in the README.

### Chat history persistence

Register Chainlit's official data layer against the same database:

```python
@cl.data_layer
def get_data_layer():
    return SQLAlchemyDataLayer(conninfo=config.DATABASE_URL)
```

`conninfo` **must** carry the `+asyncpg` prefix — the same `DATABASE_URL` from Phase 1 Step 3 already
does. Chainlit writes to the five tables whose DDL Alembic owns (plan.md AD-1); it does not create or
migrate them itself. No `storage_provider` is passed — file elements are a Non-Goal, and Chainlit
logs a warning rather than failing.

`@cl.on_chat_resume(thread)` then only needs to rebuild in-session state; Chainlit renders the stored
`steps` rows itself.

### Authentication is mandatory for resume — not optional (plan.md AD-5)

**The data layer alone is not sufficient.** Registering it makes Chainlit *write* threads and steps,
but *reading* them back is gated on an authenticated user. Verified in Chainlit source during
Validation Session 1:

- `chainlit/auth.py:86-88` — `get_current_user()` returns `None` when `require_login()` is false.
- `chainlit/server.py` — `POST /project/threads` (history sidebar) and `GET /project/thread/{thread_id}`
  (opening a thread) both `raise HTTPException(status_code=401, detail="Unauthorized")` on a null user.

Without a login, the E2E gate below (steps 6-7) returns 401 and this phase cannot pass. Register a
single-user password callback:

```python
@cl.password_auth_callback
def auth(username: str, password: str) -> cl.User | None:
    if (username, password) == (config.APP_USERNAME, config.APP_PASSWORD):
        return cl.User(identifier=username)
    return None
```

Also set **`CHAINLIT_AUTH_SECRET`** — `ensure_jwt_secret()` raises at startup when `require_login()`
is true and no secret is present. Generate with `chainlit create-secret`.

Scope note: this is a login gate, not multi-tenancy. No registration, no OAuth, no RLS, and vector
search is not filtered per user. `cl.User(identifier=...)` is what populates the `users` table and
becomes `userIdentifier` on threads.

### Data flow (implements `docs/data-flow.md` steps A-K)

```text
A. user types question              -> @cl.on_message
B. Chainlit writes thread/step rows -> Postgres relational tables (automatic, via data layer)
C. forward question                 -> httpx POST http://localhost:8001/chat
D-I. (Phase 3 pipeline: embed -> cosine search -> prompt -> LLM)
J. answer                           -> cl.Message(content=answer).send()
K. answer step persisted            -> Postgres (automatic)

Upload path: cl.AskFileMessage / message attachment -> httpx POST /ingest (multipart)
```

Step J is a complete-response send, not token streaming — documented Non-Goal in plan.md.

### `api/cli.py` disposition — repurposed (plan.md AD-3)

Rewritten as a thin debug client: it keeps the `while True` / `exit`/`quit` loop shape from
`cli.py:25-38` but replaces the ingest+Chroma bootstrap (`api/cli.py:11-20`) with a direct
`asyncio.run(answer_question(q, session))` call into Phase 3's service. Justification: the RAG path
stays single-sourced (no duplicated logic to drift), `[project.scripts] rag-app` at
`pyproject.toml:21-22` keeps working, and a browser-free smoke path survives for debugging. It is no
longer the primary entry point — the README leads with Chainlit.

The trade-off being accepted: `api/cli.py` now requires a running Postgres, so the fully-offline workflow
the Chroma version allowed is given up. That is the substance of Unresolved Q#3.

## Related Code Files

**Create**
- `/home/luc/orca/workspaces/my-rag-project/puffin/chainlit_app.py`
- `/home/luc/orca/workspaces/my-rag-project/puffin/.chainlit/config.toml` (generated on first run)
- `/home/luc/orca/workspaces/my-rag-project/puffin/chainlit.md` (welcome screen)
- `/home/luc/orca/workspaces/my-rag-project/puffin/tests/test_chainlit_app.py`

**Modify**
- `/home/luc/orca/workspaces/my-rag-project/puffin/src/rag_app/cli.py` — full rewrite as debug client
- `/home/luc/orca/workspaces/my-rag-project/puffin/README.md` — new run sequence + prerequisites
- `/home/luc/orca/workspaces/my-rag-project/puffin/env.example` — add `API_BASE_URL=http://localhost:8001`, plus key names only for `APP_USERNAME`, `APP_PASSWORD`, `CHAINLIT_AUTH_SECRET` (AD-5). No values.
- `/home/luc/orca/workspaces/my-rag-project/puffin/src/rag_app/config.py` — add `API_BASE_URL`, `APP_USERNAME`, `APP_PASSWORD`
- `/home/luc/orca/workspaces/my-rag-project/puffin/.gitignore` — add `.chainlit/translations/`, `.files/`
- `/home/luc/orca/workspaces/my-rag-project/puffin/pyproject.toml` — remove `chromadb`, `langchain-chroma` (gated on Q#3)

**Delete** — all gated on the user's answer to plan.md Unresolved Q#3; do not execute unconfirmed:
- `/home/luc/orca/workspaces/my-rag-project/puffin/chroma_db/` (and its `.gitignore:16` entry)
- `/home/luc/orca/workspaces/my-rag-project/puffin/src/rag_app/config.py` → `PDF_PATH` line 9, once
  nothing defaults to the hardcoded handbook

## Implementation Steps

1. **Confirm Unresolved Q#3 with the user before touching the Delete list.** Present the recommendation
   (repurpose `api/cli.py`, delete Chroma) and the trade-off (loss of the offline path). Everything else in
   this phase proceeds regardless of the answer.

2. **Scaffold the Chainlit app.** Create `chainlit_app.py` at the repo root with `@cl.on_chat_start`
   sending a short welcome that states the two supported actions (attach a PDF, ask a question).
   Run `chainlit run chainlit_app.py -w` once to let it generate `.chainlit/` and `chainlit.md`.

3. **Add `API_BASE_URL`** to `config/settings.py` (default `http://localhost:8001`) and `env.example`, following
   the existing dotenv constant pattern. Create one module-level `httpx.AsyncClient` in
   `chainlit_app.py` rather than per message.

4. **Wire `@cl.on_message` to `/chat`.** POST `{"question": message.content}`, await, then
   `await cl.Message(content=data["answer"]).send()`. Surface a readable error message on non-200 or
   connection refusal — "backend unavailable" is a likely first-run experience given the two-process
   topology.

5. **Wire uploads to `/ingest`.** If `message.elements` contains a PDF, POST it as multipart to
   `/ingest` and reply with the chunk count. Keep it to one file at a time (Non-Goal: multi-doc
   management).

6. **Register the data layer** with `@cl.data_layer` returning
   `SQLAlchemyDataLayer(conninfo=config.DATABASE_URL)` as per Architecture above.

6b. **Register the single-user password auth callback and set `CHAINLIT_AUTH_SECRET`** (plan.md AD-5).
   Without this the sidebar and resume return 401 and Step 7 / the E2E gate cannot pass — do this
   before attempting resume, not after debugging a 401. Add `APP_USERNAME` / `APP_PASSWORD` to
   `config/settings.py` and `env.example` (names only, no values committed); generate the secret with
   `chainlit create-secret` and keep it in the local `.env` only.

7. **Implement `@cl.on_chat_resume(thread)`.** Chainlit re-renders stored steps automatically; this
   handler restores any per-session state the app keeps (for the MVP that is minimal — log the resumed
   `thread["id"]` and re-send nothing). Keep it genuinely small; do not re-replay messages manually or
   the UI will duplicate them.

8. **Verify the data layer against the Phase 1 schema early.** Send one message, then
   `SELECT id, "threadId", output FROM steps` in psql. If Chainlit errors on an unknown column, fix
   `models.py` plus a new Alembic migration — do not patch Chainlit. This is the moment Phase 1's AD-1
   assumption is actually proven.

9. **Rewrite `api/cli.py`** per the Architecture section: keep the loop and exit handling, call
   `answer_question` through an `AsyncSessionLocal` session, drop all ingest/Chroma bootstrap. Add a
   docstring saying it is a debug client, not the primary entry point.

10. **Execute the Chroma removal** (only if Step 1 confirmed): `uv remove chromadb langchain-chroma`,
    delete `chroma_db/`, drop the `.gitignore` entry, `uv sync`, then `grep -rn "chroma" .` to confirm
    nothing remains outside `uv.lock` history.

11. **Update `README.md`** with the full run sequence, replacing the current two-step Setup/Run section
    (`README.md:5-23`) which still describes the Chroma flow:
    ```bash
    docker compose up -d
    uv sync
    uv run alembic upgrade head
    uv run uvicorn rag_app.api.routes:app --port 8001   # terminal 1
    uv run chainlit run chainlit_app.py          # terminal 2
    ```
    Document all required env vars — `GOOGLE_API_KEY`, `DATABASE_URL`, `APP_USERNAME`, `APP_PASSWORD`,
    `CHAINLIT_AUTH_SECRET` (generated by `chainlit create-secret`) — and note `uv run rag-app` as the
    optional debug CLI. State that a login is required and why (AD-5: Chainlit gates thread history
    behind an authenticated user), so a future reader does not "simplify" the auth away and silently
    break resume.

## Tests

`tests/test_chainlit_app.py` — unit-level, with `httpx` calls mocked. Chainlit's decorated handlers are
plain async functions and can be called directly; do not try to drive the websocket layer.

| Test | Asserts |
|---|---|
| `test_on_message_posts_to_chat_endpoint` | handler POSTs to `{API_BASE_URL}/chat` with the user's text as `question` |
| `test_on_message_sends_answer` | the backend's `answer` field is what gets sent to `cl.Message` |
| `test_on_message_handles_backend_error` | on a 500/connection error, a readable error message is sent and no exception escapes |
| `test_pdf_attachment_posts_to_ingest` | a PDF element triggers a multipart POST to `/ingest` |
| `test_non_pdf_attachment_rejected` | a `.txt` attachment gets a rejection message, no HTTP call |
| `test_data_layer_uses_asyncpg_conninfo` | the configured `conninfo` starts with `postgresql+asyncpg://` — a common `on_chat_resume` breakage |
| `test_on_chat_resume_is_registered` | the resume handler exists and accepts a thread dict without raising |
| `test_auth_callback_registered` | `chainlit.config.code.password_auth_callback is not None` — i.e. `require_login()` is true, without which the history endpoints 401 (AD-5) |
| `test_auth_accepts_valid_and_rejects_invalid` | the callback returns a `cl.User` for the configured credential and `None` for a wrong password |

`tests/test_database.py` (Phase 1) already asserts the five Chainlit tables and camelCase columns
exist; re-run it here as the schema-contract regression.

Regression: `uv run pytest tests/` — all four suites green.

### Manual E2E (this phase's acceptance evidence)

Run against a clean database (`docker compose down -v && docker compose up -d && alembic upgrade head`):

1. Start uvicorn (:8001) and chainlit (:8000).
1b. Log in with the AD-5 credential. If no login screen appears, `require_login()` is false — the
   auth callback did not register, and steps 6-7 will 401. Fix before continuing.
2. Open the UI; attach `TechCorp_Official_Employee_Handbook.pdf`; confirm a chunk count is reported.
3. Ask a question whose answer is in the handbook; confirm the answer is grounded (not "I don't know").
4. Ask a second question; confirm both exchanges are visible.
5. `SELECT count(*) FROM steps;` — confirm rows exist for both exchanges.
6. Refresh the browser and reopen the thread from the history sidebar.
7. **Confirm both prior exchanges render, in order, with no duplicates.** ← the phase gate.
8. Ask a third question in the resumed thread; confirm it answers and persists.
9. `uv run rag-app`, ask the same question; confirm the CLI returns a comparable answer (proves the
   shared service path).

Record the outcome of steps 7 and 9 in the plan's completion note.

## Success Criteria

- [ ] `uv run pytest tests/` — all four phases' suites pass
- [ ] `require_login()` is true: password callback registered and `CHAINLIT_AUTH_SECRET` set (AD-5)
- [ ] No credentials committed — `APP_PASSWORD` / `CHAINLIT_AUTH_SECRET` live only in the git-ignored `.env`; `env.example` carries key names with empty values
- [ ] Manual E2E steps 1-9 complete, with step 7 (resume with intact history, no duplicates) verified
- [ ] `steps` and `threads` tables contain rows after a UI conversation
- [ ] README's run sequence works verbatim on a clean clone + clean volume
- [ ] `api/cli.py` contains no Chroma import and no ingest bootstrap; `uv run rag-app` still works
- [ ] Q#3 answered and its consequence executed (Chroma removed, or explicitly retained with a note)
- [ ] `ruff check` clean
- [ ] All 16 `docs/project-roadmap.md` checklist items are satisfied

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Chainlit's data layer rejects the Alembic-owned schema (column name/type mismatch) | ~~Med~~ Low | **High** | Downgraded — table and column identifiers verified against `chainlit/data/sql_alchemy.py` in Validation Session 1. Step 8 still verifies after the very first message; fix via `models.py` + migration. Phase 1's `test_chainlit_tables_exist` is the early warning |
| Auth callback omitted → history/resume 401 despite rows existing in Postgres | ~~High~~ Low | **High** | **Was an unrecognized plan defect until Validation Session 1.** Now Step 6b, a requirement, a success criterion, E2E step 1b, and two tests. Symptom to watch: threads/steps rows exist but the sidebar is empty |
| `CHAINLIT_AUTH_SECRET` missing → Chainlit refuses to start once auth is registered | Med | Med | `ensure_jwt_secret()` fails loudly at startup, not silently; generate via `chainlit create-secret` (Step 6b) |
| `on_chat_resume` renders duplicated messages | Med | Med | Keep the handler minimal (Step 7) — the common cause is manually re-sending stored steps |
| Port collision: Chainlit and uvicorn both default to 8000 | High | Low | Fixed `--port 8001` for FastAPI, documented in README; deterministic ports, no auto-increment |
| Two-process topology confuses first-run users ("backend unavailable") | High | Low | Explicit error message in Step 4 + README ordering |
| Deleting Chroma is irreversible for the offline workflow | Med | Med | Gated on Q#3 (Step 1); recoverable from git history regardless |
| `conninfo` missing `+asyncpg` silently breaks persistence | Med | High | `test_data_layer_uses_asyncpg_conninfo`; reuses the one `DATABASE_URL` constant |
| Chainlit version churn changes the data-layer API | Low | Med | Version floor pinned in Phase 1 (`chainlit>=2.12.0`) and locked in `uv.lock` |
| Manual E2E is skipped under time pressure | Med | High | It is the phase's only acceptance evidence for resume; listed as a hard success criterion |

## Rollback

Delete `chainlit_app.py`, `chainlit.md`, `.chainlit/`, `tests/test_chainlit_app.py`; `git checkout`
`api/cli.py`, `README.md`, `config/settings.py`, `pyproject.toml`. If Chroma was removed in Step 10, restore it with
`git checkout` on `pyproject.toml` + `uv sync` (the `chroma_db/` directory is a derived artifact — one
re-ingest rebuilds it). The FastAPI backend from Phases 2-3 keeps working headlessly and via the
debug CLI, so a Phase 4 rollback leaves a functional, if UI-less, system.
