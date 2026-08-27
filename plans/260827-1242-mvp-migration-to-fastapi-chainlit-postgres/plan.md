---
title: "MVP Migration to FastAPI + Chainlit + PostgreSQL/pgvector"
description: "Migrate the single-PDF Chroma/CLI RAG app to the documented FastAPI + Chainlit + Postgres 16/pgvector all-in-one architecture in four sequential phases."
status: pending
priority: P1
effort: 14h
branch: featrue/modularization
tags: [rag, fastapi, chainlit, postgres, pgvector, sqlalchemy, alembic, migration]
created: 2026-08-27
---

# MVP Migration to FastAPI + Chainlit + PostgreSQL/pgvector

## Overview

Today the app is a blocking terminal loop (`src/rag_app/cli.py:25-38`) that ingests one hardcoded PDF
(`src/rag_app/config.py:9`), embeds it into a local Chroma directory
(`src/rag_app/vectorstore.py:20-22`), and answers via an LCEL chain (`src/rag_app/chain.py:23-31`).

`docs/system-architecture.md` accepts a different target: a FastAPI async backend, a Chainlit chat UI,
and **one** PostgreSQL 16 + pgvector instance serving both relational chat history and vector chunks,
accessed through SQLAlchemy 2.0 async (asyncpg) with Alembic-managed schema. The pgvector-as-all-in-one
choice is already settled in `docs/rag-database-research-report.md`; this plan does not revisit it.

This plan makes `docs/project-roadmap.md`'s four phases concretely executable. Phase boundaries and
count are preserved exactly (DB Foundation → Ingestion → Retrieval & LLM → Frontend UI). Phases are
strictly sequential — each one's artifacts are the next one's inputs.

**Migration posture:** additive-then-cut. Chroma keeps working until Phase 3 replaces retrieval; only
then are `build_vector_db`/`get_retriever` and the `chroma_db/` artifact removed. There is no data to
migrate — the Chroma store is a derived cache of one PDF and is simply re-ingested.

### Current → target component mapping

| Concern | Today | After migration | Phase |
|---|---|---|---|
| PDF load | `ingestion.load_document()` hardcoded path | same function, called with an uploaded temp path | 2 |
| Chunking | `ingestion.split_documents()` | unchanged, same `CHUNK_SIZE`/`CHUNK_OVERLAP` | 2 |
| Embeddings | `vectorstore.build_embeddings()` | unchanged model, async `aembed_documents` | 2 |
| Vector persistence | `Chroma.from_documents` → `./chroma_db` | `models.Document` rows in Postgres/pgvector | 2 |
| Retrieval | `vector_db.as_retriever(k=2)` | SQLAlchemy `ORDER BY embedding <=> :q LIMIT k` | 3 |
| Prompt | `prompts.build_rag_prompt()` | unchanged | 3 |
| LLM | `chain.build_llm()` / `extract_answer()` | unchanged | 3 |
| Chain wiring | `chain.build_rag_chain()` (LCEL w/ retriever) | `prompt \| llm` invoked with pre-fetched context | 3 |
| Chat history | none (process memory) | Chainlit tables in Postgres | 1, 4 |
| Entry point | `cli.py` terminal loop | Chainlit UI; `cli.py` repurposed as debug client | 4 |

## Goals

| # | Goal | Priority |
|---|------|----------|
| 1 | One PostgreSQL 16 + pgvector instance holds both chat history and document vectors; schema is Alembic-owned Python code | P1 |
| 2 | `docker compose up` boots a usable DB on a clean checkout (today it fails — `init.sql` is referenced but absent) | P1 |
| 3 | A FastAPI `/ingest` endpoint accepts an uploaded PDF and persists chunks + vectors, replacing the hardcoded-path Chroma flow | P1 |
| 4 | A FastAPI `/chat` endpoint answers from pgvector cosine search, reusing the existing prompt and LLM code unchanged | P1 |
| 5 | A Chainlit UI is the primary entry point, with chat threads that survive a browser refresh via `@cl.on_chat_resume` (requires the single-user login of AD-5) | P1 |
| 6 | Every phase ships automated tests (pytest / FastAPI `TestClient`), per the roadmap's per-phase test requirement | P1 |
| 7 | Chunking, embedding, prompt, and LLM logic are reused rather than rewritten (DRY) | P2 |

## Phases

| # | Phase | Depends on | Effort | Status |
|---|-------|------------|--------|--------|
| 1 | [Phase 1: DB Foundation](./phase-01-db-foundation.md) | — | 4h | Pending |
| 2 | [Phase 2: Ingestion Pipeline](./phase-02-ingestion-pipeline.md) | 1 | 3h | Pending |
| 3 | [Phase 3: Retrieval and LLM](./phase-03-retrieval-and-llm.md) | 2 | 3h | Pending |
| 4 | [Phase 4: Frontend UI (Chainlit)](./phase-04-frontend-ui-chainlit.md) | 3 | 4h | Pending |

Dependency graph (strictly linear — no parallelizable work, no shared-file contention):

```text
P1 (schema + engine) -> P2 (writes rows) -> P3 (reads rows) -> P4 (drives /chat + reads threads)
```

File ownership is disjoint per phase except `src/rag_app/api.py` (created in P2, extended in P3) and
`src/rag_app/config.py` (touched in P1 and P2). Because phases are sequential, neither is a conflict.

## Architecture Decisions

**AD-1 — The "relational chat history" schema is Chainlit's, not ours.**
`docs/project-roadmap.md` asks for a `ChatMessage` model. Chainlit's `SQLAlchemyDataLayer` does not
accept an arbitrary schema: it issues SQL against five fixed tables (`users`, `threads`, `steps`,
`elements`, `feedbacks`) with camelCase column identifiers. So `models.py` defines exactly those
tables, and the roadmap's `ChatMessage` maps to Chainlit's `steps` table (one row per user/assistant
message). Inventing a parallel `ChatMessage` table would leave `@cl.on_chat_resume` reading tables
nothing writes. Defined in Phase 1 so Alembic — not Chainlit — owns the DDL.

**AD-2 — Exact cosine search for the MVP, no ANN index.**
`docs/system-architecture.md` §3.3 mentions ANN. The corpus is one small handbook PDF (a few dozen
chunks); a sequential scan with pgvector's `<=>` operator returns identical, exactly-correct results.
An HNSW/IVFFlat index is purely a scale optimization. Deliberate, documented deviation; revisit when
the corpus grows (see Phase 3 Risk Assessment).

*Corrected in Validation Session 1:* an earlier draft of this decision claimed the 3072-dimension
embedding made a future ANN index impossible, because pgvector caps `vector`-column indexes at 2000
dimensions. That cap is real but **not** a dead end — pgvector's documented answer is a `halfvec`
expression index, which needs no column-type change:
`CREATE INDEX ON documents USING hnsw ((embedding::halfvec(3072)) halfvec_vector_cosine_ops)`.
Dimensionality and indexing strategy are therefore independent choices; 3072 was selected on
retrieval-quality grounds alone.

**AD-3 — `cli.py` is repurposed, not deleted.**
It is rewritten in Phase 4 as a thin caller of the same retrieval service function `/chat` uses, so
the RAG path stays single-sourced (DRY) while a headless smoke-test path survives for debugging
without a browser. Keeps `[project.scripts] rag-app` (`pyproject.toml:21-22`) working. Flagged for
user confirmation — see Unresolved Questions #3.

**AD-5 — Single-user password auth is required for chat resume (added in Validation Session 1).**
Chainlit does not treat authentication as optional for persistence *reads*. Verified in its source:
`get_current_user()` returns `None` unless `require_login()` is true (`chainlit/auth.py:86-88`), and
both thread endpoints reject a null user —
`POST /project/threads` and `GET /project/thread/{thread_id}` each
`raise HTTPException(status_code=401, detail="Unauthorized")` (`chainlit/server.py`). Threads and
steps would still be *written* to Postgres, but the history sidebar and `@cl.on_chat_resume` would be
unreachable, making Goal #5 and `docs/project-roadmap.md` Phase 4's resume item impossible.

`require_login()` is satisfied by any of: `CHAINLIT_CUSTOM_AUTH` env var, a `password_auth_callback`,
a `header_auth_callback`, or configured OAuth. The MVP registers a **`@cl.password_auth_callback`
accepting one env-configured credential**, and sets `CHAINLIT_AUTH_SECRET` (Chainlit's
`ensure_jwt_secret()` raises at startup without it). This is a login gate, not multi-tenancy: no
registration, no OAuth, no RLS, no per-user vector filtering.

**AD-4 — Chunking/embedding code carries over verbatim; only persistence is replaced.**
`load_document()` already takes an overridable path parameter (`src/rag_app/ingestion.py:10`), so the
uploaded-file flow needs no signature change. What dies is Chroma persistence
(`src/rag_app/vectorstore.py:15-27`), not the pipeline around it.

## Success Criteria

- [ ] `docker compose up -d` on a clean clone starts Postgres with the `vector` extension present
- [ ] `alembic upgrade head` creates the vector table and the five Chainlit tables
- [ ] `POST /ingest` with a PDF multipart upload returns a chunk count and inserts that many rows
- [ ] `POST /chat` returns a grounded answer sourced from pgvector cosine search, not Chroma
- [ ] Chainlit UI answers questions and restores a prior thread after a browser refresh
- [ ] `pytest` passes for all four phases' suites against an isolated test database
- [ ] No Chroma dependency or `chroma_db/` artifact remains in the runtime path after Phase 4
- [ ] `docs/project-roadmap.md`'s 16 checklist items each map to a completed step in this plan

## Non-Goals

Explicitly **not** built in this MVP. Do not add these opportunistically:

- Multi-tenant auth, OAuth, user registration, or per-user data isolation. **A single-user password
  login IS in scope** — Validation Session 1 established that Chainlit gates thread history and resume
  behind `require_login()`, so the MVP's resume requirement (Goal #5) is impossible without it. See
  AD-5. The non-goal is multi-tenancy, not authentication as such.
- Row-Level Security or per-user data isolation policies
- Any dedicated/disaggregated vector DB — Qdrant, Pinecone, Weaviate. Settled in
  `docs/rag-database-research-report.md`; pgvector only
- Multi-document management UI (list/delete/re-index). Upload is one PDF at a time
- Production deployment, CI pipelines, container hardening, secret managers, or observability beyond
  what the four phases already require
- Streaming token-by-token responses (`docs/data-flow.md` step J shows streaming; MVP returns a
  complete answer — noted as a documented simplification, revisit post-MVP)
- Raw-file object storage (`docs/data-flow.md` FileStore / S3). Uploads are parsed from a temp file and
  discarded; only chunks and vectors persist
- Reranking, hybrid/BM25 search, query rewriting, or chat-history-aware query condensation

## Risks (plan-level)

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Embedding dimension wrong in the first migration | ~~Med~~ Low | High | **Largely retired** — 3072 measured live (Validation Session 1). Residual: a later `EMBEDDING_MODEL` change; `test_wrong_dimension_rejected` catches drift |
| Chainlit's expected column names drift from our SQLAlchemy models | ~~Med~~ Low | High | **Downgraded** — identifiers verified verbatim against `chainlit/data/sql_alchemy.py` (Validation Session 1). Residual: a Chainlit version upgrade. Phase 1 test asserts names; Phase 4 E2E resume is the real gate |
| Dependency resolution conflict between `chainlit` and the `langchain*` stack | Med | Med | All 10 pinned versions confirmed to exist on PyPI and `chainlit>=3.10,<3.14` is compatible with `.python-version` 3.12 (Validation Session 1), but cross-package resolution is still unproven until `uv add` runs. Phase 1 Step 1 does one resolver pass before any code is written |
| ~~`LLM_MODEL` is not a real model id~~ | — | — | **Retired** — verified working by live smoke call (Validation Session 1) |
| Two `Document` symbols (LangChain vs. ORM) cause silent wrong-type bugs | Med | Med | Import alias convention fixed in Phase 2 Step 3 and reused in Phase 3 |

## Unresolved Questions

1. ~~**`LLM_MODEL = "gemini-3.5-flash"` does not match Gemini's known naming pattern.**~~
   **RESOLVED — Validation Session 1.** The model id is valid. A live smoke call
   (`build_llm().invoke(...)`) returned a correct answer, so the app works today and the constant
   carries forward unchanged. The suspicion was wrong. Secondary finding: the response arrives as a
   *list of content blocks*, confirming that `chain.extract_answer`'s list branch
   (`src/rag_app/chain.py:34-38`) is the live path and must be preserved in Phase 3, not treated as
   defensive dead code.
2. ~~**Exact output dimensionality of `gemini-embedding-001` must be confirmed.**~~
   **RESOLVED — Validation Session 1.** Measured live: **3072**. Full 3072 was chosen deliberately
   over reduced-dimensionality options (768/1536) for retrieval quality; storage is ~12KB/row, which
   is negligible at this corpus size. The 2000-dimension index cap does not constrain this choice —
   see the correction in AD-2.
3. **Should `cli.py` and the local-Chroma path be deleted outright once Phase 4 lands, or kept?**
   **STILL OPEN — decide before Phase 4 executes its Delete list.** This plan recommends repurposing
   `cli.py` as a debug client (AD-3) and deleting only the Chroma persistence code plus the
   `chroma_db/` artifact. It decides whether `langchain-chroma`/`chromadb` come out of
   `pyproject.toml` and whether the offline (no-Postgres) workflow is intentionally given up.

## Validation Log

### Session 1 — 2026-08-27
**Trigger:** `/ak:plan validate` — user requested validation starting with Phase 1.
**Tier:** Standard (4 phases → Fact Checker + Contract Verifier)
**Questions asked:** 5

#### Verification Results
- **Claims checked:** 46 (all four phases; Phase 1 deepest per the user's "start with first phase")
- **Verified:** 42 | **Failed:** 3 | **Corrected:** 1
- **Roles run:** Fact Checker, Contract Verifier (Standard tier, 4 phases)

**Verified (selection):**
- All 10 pinned dependency versions match PyPI exactly: fastapi 0.141.1, uvicorn 0.52.4,
  chainlit 2.12.0, SQLAlchemy 2.0.52, asyncpg 0.31.0, alembic 1.19.1, pgvector 0.5.0, pytest 9.1.1,
  pytest-asyncio 1.4.0, httpx 0.28.1. `chainlit` requires `>=3.10,<3.14`; `.python-version` is 3.12 —
  compatible.
- **AD-1 confirmed against Chainlit source** (`chainlit/data/sql_alchemy.py`): raw SQL targets exactly
  `users`, `threads`, `steps`, `elements`, `feedbacks`, using quoted camelCase identifiers
  `createdAt`, `threadId`, `userIdentifier`, `userId`, `parentId`, `forId`, `chainlitKey`,
  `objectKey`, `showInput`, `waitForAnswer`, `isError`. `SQLAlchemyDataLayer.__init__` takes
  `conninfo` plus an optional `storage_provider` (defaults to `None`) — consistent with the MVP's
  no-object-storage non-goal.
- Source citations accurate: `docker-compose.yml:16` (init.sql mount), `docker-compose.yml:9-11`
  (credentials), `pyproject.toml:9` (requires-python), `pyproject.toml:21-22` (script entry),
  `.gitignore:13` (`.env`), `config.py:23` (LLM_MODEL), `ingestion.py:10` (overridable pdf_path).
- `env.example` contains a single `GOOGLE_API_KEY=` line, as stated.
- `tests/`, `alembic/`, `alembic.ini`, `init.sql` confirmed absent — Phase 1's Create list is correct.

**Additional verification (Phases 2-4):**
- `GoogleGenerativeAIEmbeddings` exposes `aembed_documents` / `aembed_query` — Phase 2 and 3's async
  calls are real. (`output_dimensionality` is also supported, confirming Q1's reduced-dim options were
  genuine.)
- `ingestion.py` `print()` calls are at lines 12 and 19 exactly as Phase 2 Step 5 claims.
- **[Contract Verifier]** Phase 3's caller claim is exact: `build_vector_db` / `get_retriever` are
  referenced only at `cli.py:7,15,16`. `build_rag_chain` only at `cli.py:4,20`. No hidden consumers.
- `format_docs`'s sole current caller is inside `build_rag_chain` (`chain.py:28`) — Phase 3's step
  order (create `retrieval.py` before trimming `chain.py`) correctly avoids orphaning it.
- pgvector operator semantics confirmed: `<=>` is cosine distance (`<->` L2, `<#>` inner product).
- `SQLAlchemyDataLayer.__init__(conninfo, storage_provider=None, ...)` — Phase 4's call form is valid
  and omitting storage is supported.
- All Phase 4 source citations accurate: `cli.py:11-20`, `cli.py:25-38`, `README.md:5-23`,
  `.gitignore:16`, `pyproject.toml:21-22`.

**Failures found and fixed:**
1. **[Fact Checker] Phase 1 Step 3 — missing import.** The step writes `os.getenv(...)` into
   `config.py`, but that file imports only `from dotenv import load_dotenv`. Would raise `NameError`.
   *Fixed:* Step 3 now adds `import os` explicitly; a success-criteria checkbox covers it.
2. **[Fact Checker] AD-2 / Q#2 — overstated constraint.** The plan claimed 3072 dimensions
   "determines whether a future ANN index is possible at all." False. pgvector's README documents a
   `halfvec` expression index for >2000 dimensions with no column-type change.
   *Fixed:* AD-2 rewritten with the correction and the exact `CREATE INDEX` form; Q#2 updated;
   Phase 3's ANN section and risk row reconciled.
3. **[Flow Tracer] Phase 4 — resume was unreachable as specified. Highest-impact finding.**
   The plan's Non-Goals declared "Chainlit runs unauthenticated" while Goal #5 and Phase 4's
   acceptance gate required `@cl.on_chat_resume` to restore history. Chainlit's source makes these
   mutually exclusive: `get_current_user()` returns `None` when `require_login()` is false
   (`chainlit/auth.py:86-88`), and the two thread-read endpoints raise
   `HTTPException(401, "Unauthorized")` on a null user (`chainlit/server.py`). Rows would be written
   but never readable back. *Fixed:* AD-5 added; single-user password auth brought into scope; see
   Q5 below.

**Corrected (minor):** `defaultOpen` was listed among Chainlit's camelCase identifiers but does not
appear in its SQL layer. Removed; `userId` added, which does appear.

#### Questions & Answers

1. **[Architecture]** Embeddings measure 3072 dims. Since halfvec-cast indexing keeps ANN available at
   any of these sizes, this is now about storage cost and retrieval quality, not future-proofing.
   Which dimensionality should the migration bake in?
   - Options: Keep full 3072 (Recommended) | Reduce to 1536 at embed time | Reduce to 768
   - **Answer:** Keep full 3072
   - **Rationale:** Fixes `Vector(3072)` in `models.py` and the migration. Highest retrieval quality;
     ~12KB/row is negligible for one PDF. `build_embeddings()` needs no `output_dimensionality`
     parameter, so `vectorstore.py` carries over unchanged into Phase 2.

2. **[Architecture]** Chainlit's five tables have a fixed schema its data layer queries directly. How
   should that DDL be authored in Phase 1?
   - Options: Hand-model in SQLAlchemy, Alembic owns DDL (Recommended) | Apply Chainlit's official DDL,
     Alembic stamps it | Defer Chainlit tables to Phase 4
   - **Answer:** Hand-model in SQLAlchemy, Alembic owns DDL
   - **Rationale:** Confirms AD-1 as written. One migration source of truth; autogenerate and
     downgrade both work. Accepted residual risk: a Chainlit upgrade changing its schema, caught by
     `test_chainlit_tables_exist` and the Phase 4 resume E2E.

3. **[Architecture]** Phase 1's tests need a real Postgres to exercise pgvector operators. How should
   the test database be provisioned?
   - Options: Separate `mydb_test` on the compose container (Recommended) | testcontainers-python |
     Same `mydb`, transaction rollback only
   - **Answer:** Separate `mydb_test` on the compose container
   - **Rationale:** Confirms the phase's Test isolation strategy. No new dependency; `docker compose`
     must be running for the suite, accepted for a local-dev MVP.

4. **[Scope]** How should the two verification failures and the now-resolved open questions be handled
   in the plan files?
   - Options: Fix all now, then continue validating (Recommended) | Fix now and stop after Phase 1 |
     Record findings only, change nothing
   - **Answer:** Fix all now, then continue validating
   - **Rationale:** Corrections applied to `plan.md` and `phase-01` before validating Phases 2-4, so
     later phases are checked against a corrected baseline.

5. **[Architecture]** Chainlit gates thread history and resume behind `require_login()`. The plan's
   "no auth" non-goal and its Goal #5 (resume after refresh) are mutually exclusive. How should this be
   resolved?
   - Options: Add single-user password auth (Recommended) | Use `header_auth_callback` with a fixed
     user | Drop resume from the MVP
   - **Answer:** Add single-user password auth
   - **Rationale:** **This question came from a plan defect, not a preference.** Verification found
     `get_current_user()` returns `None` without login (`chainlit/auth.py:86-88`), and both
     `POST /project/threads` and `GET /project/thread/{thread_id}` raise 401 on a null user
     (`chainlit/server.py`). As written, Phase 4's acceptance gate (E2E step 7, resume with intact
     history) was unreachable. Resolution recorded as AD-5; propagated to Phase 4 as Step 6b, a
     requirement, two success criteria, E2E step 1b, two tests, and two risk rows.

#### Confirmed Decisions
- `EMBEDDING_DIM = 3072` — measured, not assumed; full precision kept for retrieval quality
- Chainlit's five tables hand-modeled in `models.py`, DDL owned by Alembic (AD-1 stands)
- Test isolation via a separate `mydb_test` database on the existing compose container
- `LLM_MODEL = "gemini-3.5-flash"` carries forward unchanged — verified working
- `chain.extract_answer`'s list-of-content-blocks branch is the live path and must survive Phase 3

- Single-user password auth is IN scope (AD-5) — required by Chainlit for any history read; the
  non-goal is multi-tenancy, not authentication

#### Impact on Phases
- **Phase 1:** Step 3 gains `import os`; Step 5 rewritten (measurement done, ANN claim corrected);
  Step 6 pins `Vector(3072)`; `defaultOpen` removed and `userId` added; two risks downgraded from Med
  to Low; success criteria updated. No new work — the `users` table AD-1 already required is exactly
  what AD-5's login populates.
- **Phase 2:** no changes. All claims verified.
- **Phase 3:** Q#1 framing corrected throughout — Step 1 is now a pre-flight regression check, not a
  model-id investigation; risk row retired. `extract_answer`'s list branch confirmed live — do not
  simplify it away. ANN section and risk row updated with the halfvec upgrade path.
- **Phase 4:** substantially updated for AD-5 — new Step 6b (auth callback + `CHAINLIT_AUTH_SECRET`),
  a new requirement, two success criteria (including a no-committed-credentials check), E2E step 1b,
  two new tests, two new/updated risk rows, plus `APP_USERNAME`/`APP_PASSWORD` in `config.py` and
  `env.example`, and a README note explaining *why* the login exists so it is not "simplified" away.
  Q#3 (Chroma deletion) remains the one open gate.

### Whole-Plan Consistency Sweep
- **Files reread:** `plan.md`, `phase-01-db-foundation.md`, `phase-02-ingestion-pipeline.md`,
  `phase-03-retrieval-and-llm.md`, `phase-04-frontend-ui-chainlit.md`
- **Decision deltas checked:** 5 (Q#1 resolved, Q#2 resolved, ANN/halfvec correction, `defaultOpen`
  removal, AD-5 auth scope change)
- **Reconciled stale references:** 4 — all in `phase-03` (precondition text, Step 1 gate, `LLM_MODEL`
  risk row, and the "2000-dim cap interacts with Q#2" note), each of which still framed Q#1/Q#2 as
  open after `plan.md` had resolved them
- **Unresolved contradictions:** 0
- Grep re-sweep confirms zero remaining references to Q#1/Q#2 as open; Q#3 references correctly
  persist in `phase-03` and `phase-04` since that gate is still open. `ak plan validate` passes;
  task count 62 → 67.

<!-- slug: mvp-migration-to-fastapi-chainlit-postgres -->
