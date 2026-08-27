---
phase: 3
title: "Phase 3: Retrieval and LLM"
status: done
priority: P1
effort: 3h
dependencies: [2]
---

# Phase 3: Retrieval and LLM

## Overview

Add `POST /chat`: embed the question, run a pgvector cosine-similarity query against the `documents`
table written in Phase 2, format the hits into the existing prompt, call the existing LLM, return the
answer. This is where Chroma is finally cut out of the retrieval path.

**Scope boundary — what changes vs. what carries over.** Almost all of the RAG logic survives intact.
Exactly one function is retired:

| Existing code | Fate | Detail |
|---|---|---|
| `prompts.RAG_TEMPLATE` + `build_rag_prompt()` (`src/rag_app/generation/prompts.py`) | **unchanged** | same `{context}` / `{question}` variables |
| `chain.build_llm()` (`src/rag_app/generation/chain.py`) | **unchanged** | same `ChatGoogleGenerativeAI(LLM_MODEL, LLM_TEMPERATURE)` |
| `chain.format_docs()` (`src/rag_app/generation/chain.py`) | **unchanged** | it only reads `doc.page_content`; retrieval hands it LangChain `Document` objects wrapped from DB rows, so its signature and body stay as-is |
| `chain.extract_answer()` (`src/rag_app/generation/chain.py`) | **unchanged** | Gemini's list-of-content-blocks handling is still needed |
| `chain.build_rag_chain()` (`src/rag_app/generation/chain.py`) | **RETIRED — the only real code change** | its `{"context": retriever \| format_docs, ...}` branch is typed to `VectorStoreRetriever` (`chain.py:7,24`) and cannot accept a raw SQL result. Replaced by `build_answer_chain(prompt, llm) -> prompt \| llm`, invoked with a pre-built `{"context", "question"}` dict |
| `config.RETRIEVER_K = 2` (`src/rag_app/config/settings.py`) | **reused** | now the SQL `LIMIT`, same value, same meaning |
| `vectorstore.get_retriever()` (`src/rag_app/retrieval/vectorstore.py`) | **deleted** | Chroma-specific; superseded by the SQL query |
| `vectorstore.build_vector_db()` (`src/rag_app/retrieval/vectorstore.py`) | **deleted** | nothing writes Chroma after Phase 2 |
| `vectorstore.build_embeddings()` (`src/rag_app/retrieval/vectorstore.py`) | **kept** | still the single embedding entry point, now shared by ingest and query |
| `config.PERSIST_DIRECTORY` (`src/rag_app/config/settings.py`) | **deleted** | last reference goes with the two functions above |

Net: `vectorstore.py` shrinks to just `build_embeddings()`, and `chain.py` loses one function and
gains a simpler one.

**Precondition:** `LLM_MODEL = "gemini-3.5-flash"` (`src/rag_app/config/settings.py`) was **verified working**
by a live smoke call in Validation Session 1 — plan.md Q#1 is resolved, and the constant carries
forward unchanged. Step 1 below is retained as a cheap pre-flight regression check (it proves the API
key and model still work *before* new retrieval code can be blamed), not as an open question.

## Requirements

- [ ] `POST /chat` accepts `{"question": "..."}` and returns `{"answer": "...", "sources": [...]}`
- [ ] Retrieval is a SQLAlchemy cosine-distance query with `LIMIT RETRIEVER_K`, not a Chroma call
- [ ] The prompt text sent to the LLM is byte-identical to what the current CLI would build for the
      same retrieved chunks
- [ ] Empty corpus returns a graceful answer, not a 500
- [ ] `chain.py` retains `build_llm`, `format_docs`, `extract_answer` unmodified
- [ ] Chroma is no longer imported anywhere in the retrieval path
- [ ] `cli.py` still runs at the end of this phase (it is rewritten in Phase 4, not here)

## Architecture

### Data flow (implements `docs/data-flow.md` steps D-I)

```text
POST /chat {"question": q}
      │
      ├─ D/E. vector = await embeddings.aembed_query(q)          [reuses build_embeddings()]
      ├─ F.   SELECT * FROM documents
      │        ORDER BY embedding <=> :vector          -- Document.embedding.cosine_distance(vector)
      │        LIMIT :RETRIEVER_K
      ├─ G.   rows -> [LCDocument(page_content=r.content, metadata=r.doc_metadata) for r in rows]
      ├─       context = format_docs(lc_docs)                     [chain.py:18-20, UNCHANGED]
      ├─ H.   chain = build_rag_prompt() | build_llm()            [prompts.py:19, chain.py:13]
      │        response = await chain.ainvoke({"context": context, "question": q})
      ├─ I.   answer = extract_answer(response)                   [chain.py:34-38, UNCHANGED]
      ▼
{"answer": ..., "sources": [{"source": ..., "page": ...}, ...]}
```

The row → `LCDocument` wrap (step G) is the seam that keeps `format_docs` unchanged. That is
deliberate: adapting the data to the existing function is one line; changing the function would ripple
into anything else that formats context.

### Why cosine distance specifically

pgvector's `<=>` is cosine distance (0 = identical, 2 = opposite). Chroma's default was also cosine,
so retrieval semantics carry over and answer quality should be comparable — a useful sanity check
during manual verification. Use `Document.embedding.cosine_distance(v)` from `pgvector.sqlalchemy`
rather than hand-written SQL, per `docs/system-architecture.md` §2.4's "without the maintenance burden
of raw SQL".

### No ANN index in the MVP — deliberate

Per plan.md AD-2, no HNSW/IVFFlat index is created. Exact sequential scan over a few dozen chunks is
correct and fast. Recorded here so a future reader knows this was decided, not forgotten. The follow-up
trigger is stated in the Risk table below.

The 3072-dimension embedding does **not** block a future index. pgvector caps plain `vector`-column
indexes at 2000 dimensions, but its documented workaround is a `halfvec` expression index that needs
no column-type change and no re-ingest:
`CREATE INDEX ON documents USING hnsw ((embedding::halfvec(3072)) halfvec_vector_cosine_ops)`.
(Corrected in Validation Session 1 — an earlier draft wrongly called 3072 a dead end for ANN.)

### Module layout

- `src/rag_app/retrieval/retriever.py` — new. `search_similar(question, session, k)` and
  `answer_question(question, session) -> AnswerResult`. Phase 4's `cli.py` and the `/chat` route both
  call `answer_question`, so the RAG path is single-sourced (DRY).
- `src/rag_app/api/routes.py` — extended with the `/chat` route. Same file as Phase 2; sequential phases mean
  no edit contention.

## Related Code Files

**Create**
- `/home/luc/orca/workspaces/my-rag-project/puffin/src/rag_app/retrieval/retriever.py`
- `/home/luc/orca/workspaces/my-rag-project/puffin/tests/test_chat.py`

**Modify**
- `/home/luc/orca/workspaces/my-rag-project/puffin/src/rag_app/api/routes.py` — add `/chat` + Pydantic request/response models
- `/home/luc/orca/workspaces/my-rag-project/puffin/src/rag_app/generation/chain.py` — remove `build_rag_chain` (lines 23-31) and its now-unused `VectorStoreRetriever`/`RunnablePassthrough` imports (lines 6-7); add `build_answer_chain(prompt, llm)`
- `/home/luc/orca/workspaces/my-rag-project/puffin/src/rag_app/retrieval/vectorstore.py` — remove `build_vector_db`, `get_retriever`, and the `Chroma`/`VectorStoreRetriever` imports (lines 3, 5)
- `/home/luc/orca/workspaces/my-rag-project/puffin/src/rag_app/config/settings.py` — remove `PERSIST_DIRECTORY` (line 16)
- `/home/luc/orca/workspaces/my-rag-project/puffin/src/rag_app/api/cli.py` — minimal edit only to keep imports valid after the deletions above (full rewrite is Phase 4)

**Delete**
- No files deleted. `chroma_db/` and the `chromadb`/`langchain-chroma` dependencies are removed in
  Phase 4, once nothing references them — gated on Unresolved Q#3.

## Implementation Steps

1. **Pre-flight: re-confirm the LLM path still works.** Before writing anything, run the existing CLI
   (`uv run rag-app`) and ask one question. `gemini-3.5-flash` was verified working in Validation
   Session 1, so this is a regression check on the API key and model availability, not a model-id
   investigation. If it now fails, **stop and report** — do not guess a replacement id.

2. **Create `src/rag_app/retrieval/retriever.py`.**
   - `async def search_similar(question, session, k=RETRIEVER_K) -> list[LCDocument]`:
     `aembed_query` → `select(DocumentRow).order_by(DocumentRow.embedding.cosine_distance(v)).limit(k)`
     → wrap rows as `LCDocument(page_content=row.content, metadata=row.doc_metadata or {})`.
     Return `[]` when the table is empty (do not raise).
   - `async def answer_question(question, session) -> AnswerResult`: calls `search_similar`,
     `format_docs`, then `build_rag_prompt() | build_llm()` via `ainvoke`, then `extract_answer`.
     Returns answer plus the source metadata of the hits.
   - Build the embeddings client and LLM once at module scope, not per call.

3. **Edit `chain.py` — surgical.** Delete `build_rag_chain` (lines 23-31) and the imports it alone
   used: `RunnablePassthrough`, `VectorStoreRetriever`, `PromptTemplate`-as-param-type stays if still
   referenced. Add:
   ```python
   def build_answer_chain(prompt: PromptTemplate, llm: BaseChatModel) -> Runnable:
       """Prompt + LLM only; context is retrieved and formatted by rag_app.retrieval."""
       return prompt | llm
   ```
   Do **not** touch `build_llm`, `format_docs`, or `extract_answer`. Run `ruff check` — the `F401`
   rule (`pyproject.toml:40`) will flag any import left dangling.

4. **Trim `vectorstore.py`** to `build_embeddings()` only; remove `PERSIST_DIRECTORY` from `config.py`
   and the now-unused `RETRIEVER_K` import in that module. Grep for every remaining reference before
   deleting — expected callers of the removed functions are exactly `cli.py:7` and `cli.py:15-16`.

5. **Patch `cli.py` minimally** so the app still imports and runs: point it at
   `retrieval.answer_question` through a small `asyncio.run(...)` wrapper, keeping the existing
   `while True` loop and `exit`/`quit` handling (`cli.py:25-38`) intact. The full repurposing decision
   is Phase 4's; this step only prevents a broken tree mid-migration.

6. **Add `/chat` to `api.py`** with Pydantic `ChatRequest(question: str)` and
   `ChatResponse(answer: str, sources: list[dict])`; the handler delegates to `answer_question` with a
   `Depends(get_session)` session. Reject empty/whitespace questions with 400.

7. **Verify manually end-to-end**: `POST /ingest` the handbook PDF, then `POST /chat` a question whose
   answer is in the PDF; compare the answer against what `uv run rag-app` produced pre-migration.
   Differences beyond wording indicate a retrieval regression, not an LLM quirk.

## Tests

`tests/test_chat.py` — `TestClient` against the real test DB, with **the LLM mocked** (per
`docs/project-roadmap.md` Phase 3: "Mock the LLM response and ensure the context injection works").
Embeddings are mocked too, so tests seed deterministic vectors and assert exact retrieval ordering.

| Test | Asserts |
|---|---|
| `test_chat_returns_answer` | 200 and `answer` equals the mocked LLM's text |
| `test_context_injection` | the mocked LLM is called with a prompt whose `{context}` contains the seeded chunk text — the roadmap's core assertion |
| `test_retrieval_orders_by_cosine_distance` | seed 3 rows with known vectors; the nearest `RETRIEVER_K` appear in the prompt and the far one does not |
| `test_respects_retriever_k` | exactly `RETRIEVER_K` (=2) chunks reach the prompt even with 5 rows seeded |
| `test_prompt_matches_existing_template` | rendered prompt contains `RAG_TEMPLATE`'s fixed sentences ("If you don't know the answer…") — proves `prompts.py` was reused verbatim |
| `test_sources_returned` | response `sources` carry each hit's `source`/`page` metadata |
| `test_empty_corpus_graceful` | with zero rows: 200, empty context, no exception |
| `test_empty_question_rejected` | whitespace-only question → 400, LLM never called |
| `test_extract_answer_list_content` | mocked response with list-of-blocks content is unwrapped by the untouched `extract_answer` (`chain.py:36-37`) |
| `test_no_chroma_import` | importing `rag_app.retrieval` / `rag_app.api` does not import `langchain_chroma` (guards the migration's whole point) |

Regression: `uv run pytest tests/` — Phase 1 and 2 suites still green.

## Success Criteria

- [ ] `uv run pytest tests/` — all three phases' suites pass
- [ ] `POST /chat` returns a grounded answer after a real `/ingest`, with sources
- [ ] `grep -rn "chroma" src/` returns hits only in `pyproject.toml`-adjacent leftovers, never in the
      `/chat` code path
- [ ] `ruff check` clean — no unused imports left by the `chain.py`/`vectorstore.py` trims
- [ ] `git diff src/rag_app/generation/chain.py` shows `build_llm`, `format_docs`, `extract_answer` untouched
- [ ] Manual answer quality is comparable to the pre-migration CLI on the same question
- [ ] `uv run rag-app` still starts (Step 5's minimal patch held)

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| ~~`LLM_MODEL` is invalid and blocks the phase~~ | ~~Med~~ Low | High | **Largely retired** — verified working by live smoke call (Validation Session 1). Residual: key revocation or model deprecation, caught by Step 1's pre-flight before any code is written |
| Retrieval quality regresses vs. Chroma | Low | High | Both use cosine; Step 7 A/B-compares one real question. If worse, check distance operator (`<=>` not `<->`) before touching chunking |
| Trimming `vectorstore.py`/`chain.py` breaks an unnoticed caller | Med | Med | Step 4 greps all references first; `ruff` F401 + full test run catch the rest. Known callers: `cli.py:7,15-16` only |
| Sequential scan becomes slow as the corpus grows | Low (MVP) | Med | Accepted (AD-2). Trigger for revisit: `/chat` p95 > 500 ms or > ~5k rows. The upgrade path is confirmed available despite the 3072-dim embedding: `CREATE INDEX ON documents USING hnsw ((embedding::halfvec(3072)) halfvec_vector_cosine_ops)` — a `halfvec` expression index, no column-type change, no re-ingest |
| Query embedding computed with different settings than ingest embeddings | Low | High | Both go through the single `build_embeddings()`; `test_no_chroma_import` plus shared module scope prevent a second config path |
| Mocked LLM tests pass while the real prompt is malformed | Med | Med | `test_prompt_matches_existing_template` asserts real template text; Step 7 is an unmocked required check |
| Async LLM call (`ainvoke`) behaves differently from the CLI's `invoke` | Low | Med | `extract_answer` handles both response shapes; covered by `test_extract_answer_list_content` and Step 7 |

## Rollback

Delete `retrieval.py` and `tests/test_chat.py`; `git checkout` `chain.py`, `vectorstore.py`,
`config.py`, `cli.py`; remove the `/chat` route from `api.py`. This restores the Chroma retrieval path
in full — the `chroma_db/` directory and its dependencies are intentionally not removed until Phase 4,
precisely so this rollback stays a one-command revert.
