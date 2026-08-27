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
| 5 | A Chainlit UI is the primary entry point, with chat threads that survive a browser refresh via `@cl.on_chat_resume` | P1 |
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
An HNSW/IVFFlat index is a scale optimization, and pgvector caps those indexes at 2000 dimensions —
which interacts with the unresolved embedding-dimension question below. Deliberate, documented
deviation; revisit when the corpus grows (see Phase 3 Risk Assessment).

**AD-3 — `cli.py` is repurposed, not deleted.**
It is rewritten in Phase 4 as a thin caller of the same retrieval service function `/chat` uses, so
the RAG path stays single-sourced (DRY) while a headless smoke-test path survives for debugging
without a browser. Keeps `[project.scripts] rag-app` (`pyproject.toml:21-22`) working. Flagged for
user confirmation — see Unresolved Questions #3.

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

- Multi-tenant auth, OAuth, or any login flow (Chainlit runs unauthenticated; `users` table exists only
  because its data layer requires it)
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
| Embedding dimension wrong in the first migration | Med | High | Phase 1 Step 5 measures the live vector length before `alembic revision`; Unresolved Q#2 |
| Chainlit's expected column names drift from our SQLAlchemy models | Med | High | Phase 1 test asserts the exact five table names + camelCase columns; Phase 4 E2E resume is the real gate |
| Dependency resolution conflict between `chainlit` and the `langchain*` stack | Med | Med | Phase 1 Step 1 adds all deps in one `uv add` and runs `uv sync`; resolver surfaces conflicts before any code is written |
| `LLM_MODEL = "gemini-3.5-flash"` is not a real model id | Med | Med | Confirm before Phase 3 (Unresolved Q#1); a smoke call in Phase 3 Step 1 fails loudly if wrong |
| Two `Document` symbols (LangChain vs. ORM) cause silent wrong-type bugs | Med | Med | Import alias convention fixed in Phase 2 Step 3 and reused in Phase 3 |

## Unresolved Questions

1. **`LLM_MODEL = "gemini-3.5-flash"` (`src/rag_app/config.py:23`) does not match Gemini's known
   naming pattern** (published generations are 1.5 / 2.0 / 2.5-flash). Either the app is currently
   failing at LLM-call time and nobody noticed, or a newer generation exists that this planning pass
   cannot confirm. The migration carries this constant forward unchanged, so a wrong value silently
   propagates into Phase 3. **Confirm the app answers questions today before Phase 3 starts.**
2. **Exact output dimensionality of `gemini-embedding-001` must be confirmed against the live API/docs
   before the Alembic migration is generated.** `Vector(n)` is a fixed-width column: guessing wrong
   means dropping the table and redoing the migration after data exists. Phase 1 includes a measure-
   before-migrate step, but the target number should be a conscious decision, not whatever the SDK
   happens to default to — it also determines whether a future ANN index is possible at all
   (pgvector's HNSW/IVFFlat cap is 2000 dimensions for the `vector` type). If the default exceeds
   that cap, decide now whether to request a reduced dimensionality at embed time.
3. **Should `cli.py` and the local-Chroma path be deleted outright once Phase 4 lands, or kept?**
   This plan recommends repurposing `cli.py` as a debug client (AD-3) and deleting only the Chroma
   persistence code plus the `chroma_db/` artifact. Confirm before Phase 4 executes its Delete list —
   it decides whether `langchain-chroma`/`chromadb` come out of `pyproject.toml` and whether the
   offline (no-Postgres) workflow is intentionally given up.

<!-- slug: mvp-migration-to-fastapi-chainlit-postgres -->
