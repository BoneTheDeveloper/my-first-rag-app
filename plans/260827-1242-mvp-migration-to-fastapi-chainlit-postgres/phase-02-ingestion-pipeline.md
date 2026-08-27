---
phase: 2
title: "Phase 2: Ingestion Pipeline"
status: todo
priority: P1
effort: 3h
dependencies: [1]
---

# Phase 2: Ingestion Pipeline

## Overview

Replace the hardcoded-PDF → Chroma write path with a FastAPI `POST /ingest` endpoint that accepts a
multipart PDF upload and persists chunks + embeddings into the Phase 1 `documents` table.

**Scope boundary — read this before touching any file.** This phase replaces *persistence only*.
The parsing, chunking, and embedding logic already exists, works, and is reused as-is:

| Existing code | Fate | Why |
|---|---|---|
| `ingestion.load_document()` (`src/rag_app/ingestion.py:10-14`) | **carries over unchanged** | already takes an overridable `pdf_path` param; call it with the temp path of the upload |
| `ingestion.split_documents()` (`src/rag_app/ingestion.py:17-23`) | **carries over unchanged** | same `CHUNK_SIZE=500` / `CHUNK_OVERLAP=50` (`config.py:12-13`), same `RecursiveCharacterTextSplitter` |
| `vectorstore.build_embeddings()` (`src/rag_app/vectorstore.py:11-12`) | **carries over unchanged** | same `GoogleGenerativeAIEmbeddings(model=EMBEDDING_MODEL)` |
| `vectorstore.build_vector_db()` (`src/rag_app/vectorstore.py:15-22`) | **superseded** by a DB write; left in place this phase, deleted in Phase 3 | it is `Chroma.from_documents` — the only thing actually being replaced |
| `vectorstore.get_retriever()` (`src/rag_app/vectorstore.py:25-27`) | untouched this phase | belongs to the retrieval path (Phase 3) |
| `config.PDF_PATH` (`src/rag_app/config.py:9`) | retained as CLI default only | the endpoint takes the filename from the upload |

The only genuinely new logic is: temp-file handling for the upload, an async batch embed call, and the
row insert. Everything else is wiring.

## Requirements

- [ ] `POST /ingest` accepts `multipart/form-data` with a single PDF file field
- [ ] Non-PDF uploads are rejected with HTTP 400 before any embedding call is made
- [ ] Chunking uses the existing splitter and the existing `CHUNK_SIZE`/`CHUNK_OVERLAP` constants
- [ ] Embeddings use the existing `build_embeddings()` — no second embedding configuration path
- [ ] Chunks + vectors + `source` filename + LangChain metadata land in `documents` rows
- [ ] Re-uploading the same filename replaces its prior rows (no silent duplicate corpus)
- [ ] The temp file is deleted on both success and failure
- [ ] Nothing writes to Chroma via this path
- [ ] `uvicorn rag_app.api:app --reload` serves the app and `/docs` renders

## Architecture

### Data flow (implements `docs/data-flow.md` ingestion steps 1, 3-6)

```text
Client ──multipart PDF──► POST /ingest
                              │
                              ├─ 1. validate content-type / .pdf suffix       → 400 on mismatch
                              ├─ 2. stream to NamedTemporaryFile(suffix=".pdf")
                              ├─ 3. load_document(tmp.name)      [REUSED, unchanged]
                              ├─ 4. split_documents(pages)       [REUSED, unchanged]
                              ├─ 5. await embeddings.aembed_documents([c.page_content …])
                              ├─ 6. DELETE FROM documents WHERE source = :filename
                              ├─ 7. session.add_all([DocumentRow(...) …]); await session.commit()
                              └─ 8. finally: unlink temp file
                              ▼
                     {"source": "...", "chunks_ingested": N}
```

`docs/data-flow.md` step 2 ("saves original file → FileStore") is a documented Non-Goal for the MVP —
the temp file is discarded after parsing. Only chunks and vectors persist.

### Module layout

- `src/rag_app/api.py` — new. Holds `app = FastAPI(...)` and the `/ingest` route. Phase 3 appends
  `/chat` to this same file; two endpoints do not justify a router package (KISS).
- `src/rag_app/ingest_service.py` — new. `async def ingest_pdf(path: str, source: str, session: AsyncSession) -> int`.
  The route stays thin (HTTP concerns only) so Phase 3's tests and the Phase 4 CLI can call the service
  directly without spinning up HTTP.

### Sync-in-async hazard

`PyPDFLoader.load()` and `split_documents()` are blocking CPU/IO calls. In an `async def` route they
would block the event loop. Two acceptable options — pick one and apply it consistently:
- run them via `await anyio.to_thread.run_sync(...)`, or
- declare the ingest work in a `def` (non-async) helper that FastAPI offloads to its threadpool.

The DB write and `aembed_documents` stay async. Do not "solve" this by making the whole route `def` —
that would force sync SQLAlchemy and contradict `docs/system-architecture.md` §2.4.

### Embedding batch size

`aembed_documents` sends all chunks in one call. The handbook PDF is small, but a large upload can hit
provider batch limits. Chunk the list into batches of 100 before calling — cheap insurance, no config
knob (KISS).

## Related Code Files

**Create**
- `/home/luc/orca/workspaces/my-rag-project/puffin/src/rag_app/api.py`
- `/home/luc/orca/workspaces/my-rag-project/puffin/src/rag_app/ingest_service.py`
- `/home/luc/orca/workspaces/my-rag-project/puffin/tests/test_ingest.py`
- `/home/luc/orca/workspaces/my-rag-project/puffin/tests/fixtures/sample.pdf` (tiny 1-2 page PDF; may reuse the existing `TechCorp_Official_Employee_Handbook.pdf`)

**Modify**
- `/home/luc/orca/workspaces/my-rag-project/puffin/src/rag_app/config.py` — none required; only if a `MAX_UPLOAD_MB` guard is added
- `/home/luc/orca/workspaces/my-rag-project/puffin/tests/conftest.py` — add a `TestClient` fixture with `get_session` dependency-overridden to the test DB
- `/home/luc/orca/workspaces/my-rag-project/puffin/README.md` — add the `uvicorn` run command

**Delete** — none this phase. `vectorstore.py`'s Chroma functions stay until Phase 3 cuts the
retrieval path, so `cli.py` keeps working throughout Phase 2.

## Implementation Steps

1. **Create `src/rag_app/api.py`** with `app = FastAPI(title="RAG App")`. Import `rag_app.config`
   first so `load_dotenv()` runs before any Google client is constructed — the same ordering
   constraint documented at `src/rag_app/cli.py:3`. Build the embeddings client **once** at module
   scope (or in a lifespan handler) rather than per request; constructing
   `GoogleGenerativeAIEmbeddings` on every upload re-reads credentials needlessly.

2. **Create `src/rag_app/ingest_service.py`** with `ingest_pdf(path, source, session) -> int`:
   call the reused `load_document` / `split_documents`, batch-embed, delete prior rows for `source`,
   insert new `DocumentRow`s, commit, return the chunk count. Map each chunk as:
   `content=chunk.page_content`, `doc_metadata=chunk.metadata`, `source=source`,
   `embedding=vector`.

3. **Fix the `Document` name collision at the import site**, using the convention set in Phase 1
   Step 6:
   ```python
   from langchain_core.documents import Document as LCDocument
   from rag_app.models import Document as DocumentRow
   ```
   This file is where both symbols meet; getting it wrong yields a confusing SQLAlchemy error at
   commit time, not at import time.

4. **Add the `/ingest` route** in `api.py`:
   ```python
   @app.post("/ingest")
   async def ingest(file: UploadFile = File(...), session: AsyncSession = Depends(get_session)):
   ```
   Validate suffix/content-type → 400. Write to `NamedTemporaryFile(suffix=".pdf", delete=False)`,
   call the service in a `try`, `os.unlink` in `finally`. Return
   `{"source": file.filename, "chunks_ingested": n}`.

5. **Remove the `print()` side-channel from the reused functions' server path.**
   `ingestion.py:12` and `:19` print to stdout — harmless in a CLI, noise in a server. Either leave
   them (acceptable for MVP) or replace with `logging` calls in `ingestion.py`. Choose replacing with
   `logging.info`: it is a two-line change, keeps the CLI output intent, and stops interleaved prints
   in uvicorn logs. Do not delete the messages outright.

6. **Add the `TestClient` fixture** to `tests/conftest.py`: instantiate `TestClient(app)` with
   `app.dependency_overrides[get_session]` pointing at the Phase 1 test-DB session factory, so tests
   hit real Postgres but never the production database.

7. **Verify manually**: `uv run uvicorn rag_app.api:app --reload`, then
   ```bash
   curl -F "file=@TechCorp_Official_Employee_Handbook.pdf" http://localhost:8000/ingest
   ```
   and confirm the row count in Postgres matches `chunks_ingested`.

## Tests

`tests/test_ingest.py` — FastAPI `TestClient` against the real test DB, with the **embedding call
mocked** (per `docs/project-roadmap.md` Phase 2: "mock the embedding API and verify database inserts").
Patch `aembed_documents` to return `[[0.05]*EMBEDDING_DIM] * len(texts)` so no network call and no API
key are needed in CI.

| Test | Asserts |
|---|---|
| `test_ingest_returns_chunk_count` | 200; `chunks_ingested` > 0 and equals `len(split_documents(load_document(fixture)))` |
| `test_ingest_persists_rows` | `SELECT count(*) FROM documents WHERE source = 'sample.pdf'` equals the returned count |
| `test_ingest_stores_content_and_metadata` | a stored row's `content` is non-empty and `doc_metadata` contains the loader's `page`/`source` keys |
| `test_ingest_stores_vector_of_correct_dim` | stored `embedding` length equals `EMBEDDING_DIM` |
| `test_ingest_rejects_non_pdf` | uploading a `.txt` returns 400 **and** the mocked embedder was never called |
| `test_ingest_reupload_replaces_rows` | ingesting the same filename twice leaves one generation of rows, not doubled |
| `test_ingest_missing_file_field` | 422 from FastAPI validation |
| `test_temp_file_cleaned_up_on_failure` | with the embedder patched to raise, response is 5xx and no temp `.pdf` remains in `tempfile.gettempdir()` |
| `test_ingest_does_not_write_chroma` | `PERSIST_DIRECTORY` is not created/modified during the request |

## Success Criteria

- [ ] `uv run pytest tests/test_ingest.py` — all tests pass with zero network calls
- [ ] `curl -F file=@…pdf localhost:8000/ingest` returns a chunk count and rows appear in Postgres
- [ ] Chunk count from `/ingest` equals what the current CLI path produces for the same PDF (proves
      chunking was reused, not re-tuned)
- [ ] `/docs` shows `/ingest` with a file upload field
- [ ] `git diff` on `ingestion.py` shows only the `print` → `logging` change; `split_documents` and
      `load_document` bodies are otherwise untouched
- [ ] `cli.py` still runs (Chroma path intact) — Phase 2 broke nothing

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Blocking PDF parse stalls the event loop under concurrent uploads | Med | Med | Offload to threadpool (Architecture § sync-in-async); MVP is single-user so impact is bounded |
| `Document` name collision (LangChain vs ORM) causes a wrong-type insert | Med | Med | Alias convention enforced in Step 3; `test_ingest_persists_rows` catches it immediately |
| Embedding dimension mismatch between live model and `EMBEDDING_DIM` | Low | High | Phase 1 measured it; `test_ingest_stores_vector_of_correct_dim` re-checks. Real (unmocked) manual ingest in Step 7 is the true gate |
| Temp files accumulate on repeated failures | Med | Low | `finally: os.unlink`; asserted by `test_temp_file_cleaned_up_on_failure` |
| Re-upload silently doubles the corpus and degrades retrieval | Med | Med | Delete-by-`source` before insert; asserted by `test_ingest_reupload_replaces_rows` |
| Large PDF exceeds the provider's batch limit in one `aembed_documents` call | Low | Med | Batch by 100 (Architecture §) |
| Mocked-embedding tests hide a real API contract break | Med | Med | Step 7's manual unmocked ingest is a required success criterion, not optional |

## Rollback

Delete `api.py`, `ingest_service.py`, `tests/test_ingest.py`; revert the `logging` change in
`ingestion.py` and the `conftest.py` fixture addition; `DELETE FROM documents`. The Chroma CLI path is
untouched throughout this phase, so the app remains fully functional after rollback.
