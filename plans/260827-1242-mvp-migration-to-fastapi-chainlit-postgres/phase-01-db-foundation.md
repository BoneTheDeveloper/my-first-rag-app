---
phase: 1
title: "Phase 1: DB Foundation"
status: todo
priority: P1
effort: 4h
dependencies: []
---

# Phase 1: DB Foundation

## Overview

Stand up the persistence layer the other three phases build on: new dependencies, a bootable Postgres
container, an async SQLAlchemy engine, the ORM models (vector + Chainlit-compatible relational), the
first Alembic migration, and a pgvector round-trip test.

No application behavior changes in this phase. The existing Chroma CLI keeps working untouched —
this is purely additive. That is deliberate: it means Phase 1 can be reverted by deleting new files.

## Requirements

- [ ] New runtime deps present and locked: fastapi, uvicorn, chainlit, sqlalchemy[asyncio], asyncpg, alembic, pgvector
- [ ] New dev deps present: pytest, pytest-asyncio, httpx
- [ ] `docker compose up -d` succeeds on a clean checkout and the `vector` extension exists in `mydb`
- [ ] `DATABASE_URL` follows the existing dotenv pattern and is documented in `env.example`
- [ ] `src/rag_app/database.py` exposes an async engine + session factory + FastAPI dependency
- [ ] `src/rag_app/models.py` defines the vector table and the five Chainlit data-layer tables
- [ ] Embedding dimension is *measured*, not assumed, before the migration is generated
- [ ] `alembic upgrade head` creates all tables from empty; `alembic downgrade base` removes them
- [ ] pytest proves a vector insert + cosine-similarity query round-trip against a real Postgres

## Architecture

### Data flow introduced

```text
.env DATABASE_URL ──► database.py: create_async_engine(postgresql+asyncpg://…)
                              │
                              ├─► async_sessionmaker ──► get_session() (FastAPI dependency, per-request)
                              │
models.py Base.metadata ──► alembic autogenerate ──► versions/*.py ──► Postgres 16 + pgvector
```

### Schema

Two independent groups in one database (the "all-in-one" premise of `docs/system-architecture.md` §2.3):

**Vector group — `documents`** (owned by this app; read in Phase 3, written in Phase 2)

| Column | Type | Notes |
|---|---|---|
| `id` | `Integer` PK | |
| `content` | `Text` | the chunk text; maps to LangChain `Document.page_content` |
| `doc_metadata` | `JSONB` | LangChain `Document.metadata` (source, page). Attribute is **not** named `metadata` — that name is reserved on SQLAlchemy declarative classes |
| `source` | `String` indexed | uploaded filename; lets a re-upload replace prior rows |
| `embedding` | `Vector(EMBEDDING_DIM)` | `pgvector.sqlalchemy.Vector` |
| `created_at` | `TIMESTAMP(timezone=True)` | server default `now()` |

**Relational group — Chainlit data-layer tables** (owned by Chainlit at runtime; DDL owned by us)

`users`, `threads`, `steps`, `elements`, `feedbacks`. Chainlit's `SQLAlchemyDataLayer` executes SQL
against these exact names with **camelCase, quoted column identifiers** (`createdAt`, `threadId`,
`userIdentifier`, `userId`, `parentId`, `forId`, `chainlitKey`, `objectKey`, `showInput`,
`waitForAnswer`, `isError`). Verified verbatim against
`chainlit/data/sql_alchemy.py` (Validation Session 1) — all five table names and every identifier
above appear in its raw SQL. Declare them with explicit column names:

```python
created_at: Mapped[str] = mapped_column("createdAt", Text)
```

so Python stays snake_case while the DDL matches what Chainlit queries. The roadmap's `ChatMessage`
concept is the `steps` table — see plan.md AD-1. Do not add a separate `ChatMessage` table.

### Test isolation strategy

A separate database (`mydb_test`) on the same compose container, not testcontainers — no new
dependency, and the compose service already exists. A session-scoped fixture connects to the
maintenance `postgres` database, drops/creates `mydb_test`, runs `CREATE EXTENSION IF NOT EXISTS
vector` inside it, then `Base.metadata.create_all`. Each test runs in a transaction that is rolled
back. Rationale: exercising real pgvector operators is the entire point of this phase's tests —
a mocked DB would prove nothing.

## Related Code Files

**Create**
- `/home/luc/orca/workspaces/my-rag-project/puffin/init.sql`
- `/home/luc/orca/workspaces/my-rag-project/puffin/src/rag_app/database.py`
- `/home/luc/orca/workspaces/my-rag-project/puffin/src/rag_app/models.py`
- `/home/luc/orca/workspaces/my-rag-project/puffin/alembic.ini`
- `/home/luc/orca/workspaces/my-rag-project/puffin/alembic/env.py` (+ `script.py.mako`, `versions/`)
- `/home/luc/orca/workspaces/my-rag-project/puffin/tests/__init__.py`
- `/home/luc/orca/workspaces/my-rag-project/puffin/tests/conftest.py`
- `/home/luc/orca/workspaces/my-rag-project/puffin/tests/test_database.py`

**Modify**
- `/home/luc/orca/workspaces/my-rag-project/puffin/pyproject.toml` (deps + `[tool.pytest.ini_options]`)
- `/home/luc/orca/workspaces/my-rag-project/puffin/src/rag_app/config.py` (add `DATABASE_URL`, `EMBEDDING_DIM`)
- `/home/luc/orca/workspaces/my-rag-project/puffin/env.example` (add `DATABASE_URL=`)
- `/home/luc/orca/workspaces/my-rag-project/puffin/.env` (local only, not committed)
- `/home/luc/orca/workspaces/my-rag-project/puffin/.gitignore` (ignore `.pytest_cache`)

**Delete** — none. Phase 1 is purely additive.

## Implementation Steps

1. **Add dependencies in one resolver pass.** A single `uv add` so any `chainlit` ↔ `langchain*`
   conflict surfaces immediately instead of after code exists:
   ```bash
   uv add fastapi uvicorn[standard] chainlit "sqlalchemy[asyncio]" asyncpg alembic pgvector
   uv add --dev pytest pytest-asyncio httpx
   ```
   Latest versions verified 2026-08-27: fastapi 0.141.1, uvicorn 0.52.4, chainlit 2.12.0,
   SQLAlchemy 2.0.52, asyncpg 0.31.0, alembic 1.19.1, pgvector 0.5.0, pytest 9.1.1,
   pytest-asyncio 1.4.0, httpx 0.28.1. `httpx` is required by FastAPI's `TestClient` in Phases 2-3.
   Compatibility check: `chainlit` requires `>=3.10,<3.14`; `pyproject.toml:9` pins `>=3.12` and
   `.python-version` is 3.12 — compatible, but if `uv` reports a conflict, stop and report rather
   than pinning older `langchain` versions unilaterally.
   Then `uv sync` and confirm `uv.lock` updated cleanly.

2. **Create `init.sql` — this fixes a currently-broken reference, it is not a new invention.**
   `docker-compose.yml:16` already mounts `./init.sql` into `/docker-entrypoint-initdb.d/`, but no
   `init.sql` exists anywhere in the repo, so `docker compose up` fails today on a clean checkout
   (Docker creates a *directory* at that path, and the extension never gets created). Content:
   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   ```
   Verify: `docker compose down -v && docker compose up -d`, then
   `docker exec my_postgres_db psql -U postgres -d mydb -c "\dx"` shows `vector`.
   Note: init scripts run **only on first boot of an empty volume** — `down -v` is required when
   re-testing, otherwise the mount is ignored and the bug looks fixed when it is not.

3. **Add config values** to `src/rag_app/config.py`, following the file's existing style (module-level
   constants after the `load_dotenv()` call at line 6). The file currently imports only
   `from dotenv import load_dotenv` — `import os` must be added or `os.getenv` raises `NameError`:
   ```python
   import os  # add — not currently imported in config.py

   DATABASE_URL = os.getenv(
       "DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/mydb"
   )
   EMBEDDING_DIM = 3072  # measured 2026-08-27 against live gemini-embedding-001 (Validation Session 1)
   ```
   Credentials/port/db-name come from `docker-compose.yml:9-11` and `:6-7`. The `+asyncpg` driver
   prefix is mandatory — both SQLAlchemy's async engine and Chainlit's data layer (Phase 4) require it.
   Add `DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/mydb` to `env.example`
   (currently a single `GOOGLE_API_KEY=` line) and to the local `.env`.

4. **Create `src/rag_app/database.py`.** Import `config` first so `load_dotenv()` has run — the same
   ordering discipline `cli.py:3` already documents. Expose:
   - `engine = create_async_engine(DATABASE_URL, echo=False, pool_pre_ping=True)`
   - `AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)`
   - `async def get_session() -> AsyncGenerator[AsyncSession, None]` — FastAPI dependency yielding a
     session inside `async with`, so lifetime is strictly per-request. No module-level session object,
     no session stored on app state: a shared `AsyncSession` is not concurrency-safe and would leak
     transaction state across requests.
   - `class Base(DeclarativeBase)` lives in `models.py`, not here, to avoid an import cycle
     (`alembic/env.py` imports `models` for metadata and `database` for the URL).

5. **Confirm the embedding dimension — already measured, re-verify only if the model changes.**
   Validation Session 1 (2026-08-27) ran this probe against the live API and got **3072**:
   ```python
   from rag_app.vectorstore import build_embeddings
   print(len(build_embeddings().embed_query("dimension probe")))
   ```
   `EMBEDDING_DIM = 3072` is a confirmed value, not a guess. Full 3072 was chosen deliberately
   (Validation Session 1, Q1) for retrieval quality; storage is ~12KB/row, negligible for one PDF.
   Re-run the probe only if `EMBEDDING_MODEL` changes.

   3072 exceeds pgvector's 2000-dimension cap for indexing a plain `vector` column, but this
   **forecloses nothing**: an HNSW index on >2000 dims is built through a `halfvec` expression cast
   with no column-type change —
   `CREATE INDEX ON documents USING hnsw ((embedding::halfvec(3072)) halfvec_vector_cosine_ops)`
   (pgvector README, "What if I want to index vectors with more than 2,000 dimensions?"). The MVP
   still uses exact search by design (plan.md AD-2); this is simply the documented upgrade path when
   the corpus outgrows a sequential scan.

6. **Create `src/rag_app/models.py`** per the Architecture section: `Base`, `Document` (vector table,
   `Vector(EMBEDDING_DIM)` = `Vector(3072)`), and `User`/`Thread`/`Step`/`Element`/`Feedback` with
   explicit camelCase column names and `__tablename__` values
   `users`/`threads`/`steps`/`elements`/`feedbacks`. Chainlit
   uses UUID primary keys and TEXT timestamps for its tables — mirror its types exactly rather than
   "improving" them to native `TIMESTAMP`; its data layer writes ISO strings.
   Name the ORM class `Document` per the roadmap, but establish the import convention now, since
   `langchain_core.documents.Document` is already used in `ingestion.py:4`, `chain.py:3`, and
   `vectorstore.py:4`:
   ```python
   from langchain_core.documents import Document as LCDocument
   from rag_app.models import Document as DocumentRow
   ```

7. **Initialize Alembic and generate the first migration.**
   ```bash
   uv run alembic init -t async alembic
   ```
   Then edit `alembic/env.py`: set `target_metadata = models.Base.metadata`, and override the ini URL
   with `config.DATABASE_URL` at runtime rather than hardcoding credentials into `alembic.ini`.
   In the generated migration, **manually add `op.execute("CREATE EXTENSION IF NOT EXISTS vector")` as
   the first upgrade operation** — autogenerate does not emit it, and `init.sql` only covers containers
   created from an empty volume, not a pre-existing or externally provisioned database.
   ```bash
   uv run alembic revision --autogenerate -m "create document vector table and chainlit tables"
   uv run alembic upgrade head
   ```
   Review the generated file before applying: confirm the `Vector` column type imported correctly
   (Alembic needs `from pgvector.sqlalchemy import Vector` in the migration's imports — autogenerate
   often omits it) and that camelCase column names are quoted as written.

8. **Write the test fixtures** in `tests/conftest.py` per the Test isolation strategy above, plus
   `[tool.pytest.ini_options]` in `pyproject.toml` with `asyncio_mode = "auto"` and
   `testpaths = ["tests"]`.

## Tests

`tests/test_database.py` — all against a real `mydb_test` database:

| Test | Asserts |
|---|---|
| `test_vector_extension_available` | `SELECT extname FROM pg_extension` contains `vector` |
| `test_insert_document_row` | inserting a `Document` with a synthetic `[0.1]*EMBEDDING_DIM` vector round-trips; `embedding` reads back with the expected length |
| `test_cosine_similarity_ordering` | insert three rows with hand-built orthogonal/near vectors; `select(Document).order_by(Document.embedding.cosine_distance(q)).limit(2)` returns them in the expected order — the exact operator Phase 3 depends on |
| `test_wrong_dimension_rejected` | inserting a vector of the wrong length raises a DB error (guards against a silent `EMBEDDING_DIM` drift) |
| `test_chainlit_tables_exist` | queries `information_schema.tables` for all five names, and `information_schema.columns` for the camelCase identifiers `createdAt`, `threadId`, `userIdentifier` — this is the cheap early warning for the Phase 4 resume path |
| `test_document_metadata_jsonb` | `doc_metadata` stores and returns a nested dict unchanged |

Migration check (manual, once): `alembic upgrade head` → `alembic downgrade base` → `alembic upgrade head`
on an empty database completes without error.

## Success Criteria

- [ ] `uv sync` resolves with all new deps; `uv.lock` committed
- [ ] `docker compose down -v && docker compose up -d` yields a container where `\dx` lists `vector`
- [ ] `EMBEDDING_DIM = 3072` in `config.py` (confirmed measurement, Validation Session 1)
- [ ] `config.py` imports `os` — required by the new `DATABASE_URL` lookup
- [ ] `alembic upgrade head` creates `documents` + the five Chainlit tables on an empty DB
- [ ] `alembic downgrade base` drops them cleanly
- [ ] `uv run pytest tests/test_database.py` — all tests pass
- [ ] Existing CLI still runs unchanged (`uv run rag-app`) — proof this phase was additive
- [ ] No secrets committed: `.env` stays ignored (`.gitignore:13`), only `env.example` gains a key name

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Wrong `EMBEDDING_DIM` bakes into the migration | ~~Med~~ **Low** | **High** | Largely retired: 3072 measured live in Validation Session 1. Residual risk is a later `EMBEDDING_MODEL` change; `test_wrong_dimension_rejected` catches that drift. If wrong after data exists: new migration altering the column type + full re-ingest (cheap — one PDF) |
| Chainlit column names don't match what its data layer queries | ~~Med~~ **Low** | **High** | Downgraded: identifiers verified verbatim against `chainlit/data/sql_alchemy.py` in Validation Session 1. Residual risk is a Chainlit version upgrade changing its schema. `test_chainlit_tables_exist` asserts identifiers; true verification is Phase 4's resume E2E. If mismatched, fix in `models.py` + a follow-up migration, not by editing Chainlit |
| `chainlit` conflicts with the pinned `langchain*` stack | Med | Med | Step 1 does one resolver pass before any code; on conflict stop and report rather than downgrading langchain silently |
| Alembic autogenerate omits the `Vector` import / emits a broken type | Med | Med | Step 7 mandates reviewing the generated file before `upgrade` |
| Forgetting `docker compose down -v` makes the `init.sql` fix look verified when it isn't | High | Low | Called out explicitly in Step 2's verification |
| Async engine misuse (module-level shared session) leaks transaction state across requests | Low | High | Step 4 fixes per-request lifetime via `get_session()` dependency; no session on app state |

## Rollback

Delete `init.sql`, `database.py`, `models.py`, `alembic/`, `alembic.ini`, `tests/`; revert
`pyproject.toml`, `config.py`, `env.example`; `docker compose down -v`. Nothing in the running app
imports these yet, so rollback is a clean file removal with zero behavioral impact.
