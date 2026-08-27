# Testing Strategy

This document outlines the testing philosophy and strategy for the Puffin project, specifically covering the database and document ingestion layers.

## Philosophy

- **Test What We Own:** Focus on application behavior, business rules, and integration contracts. We do not write tests to verify that our frameworks (e.g., PostgreSQL, SQLAlchemy, Chainlit) work correctly.
- **Behavior Over Implementation:** Test the outcome of operations (e.g., "Can I retrieve this document?") rather than structural details (e.g., "Does this exact column name exist?"). If the implementation detail is wrong, the behavioral test will catch it.
- **Isolate Fast:** Tests run locally and sequentially. We isolate state using database transactions that roll back automatically, ensuring a pristine environment for each test without the overhead of dropping and recreating tables.

## Database Testing

**Where:** `tests/test_database.py`

Database tests verify that our ORM mappings and repository abstractions (like `DocumentRetriever`) interact correctly with the `pgvector` PostgreSQL instance.

**Rules:**
1. **Always use the `db_session` fixture:** It automatically wraps your test in a database transaction and rolls it back upon completion. This keeps tests blazing fast and avoids state leakage.
2. **Never test schema details:** We explicitly avoid writing structural tests that query `information_schema` (an anti-pattern). Instead, we rely on standard CRUD and retrieval tests. If a column is missing or a camelCase naming contract is broken, the integration test will throw a `ProgrammingError`.
3. **Test the integration bridge:** Validate that complex types (like nested `JSONB` metadata and `vector` arrays) serialize and deserialize correctly.

## Ingestion & API Testing

**Where:** `tests/test_ingest.py`

Ingestion tests verify the HTTP boundary. They ensure the API correctly accepts file uploads, parses PDFs, chunks text, orchestrates embeddings, and handles cleanup.

**Rules:**
1. **Mock external boundaries:** Never hit live external services (like Google Gemini API) during tests. Use the `mock_embeddings` fixture to intercept `aembed_documents` calls and return synthetic vectors.
2. **Test via the `client` fixture:** Drive tests through the FastAPI HTTP boundary using the `client` fixture (which overrides the `get_session` dependency to use the test database).
3. **Verify side-effects and unhappy paths:**
   - Ensure temporary files (`/tmp/puffin_*`) are cleaned up immediately, even when an exception is raised (e.g., if the embedding API fails).
   - Ensure duplicate uploads result in a clean overwrite of the old source rows (idempotency), not duplicated data.
   - Assert standard HTTP 422 errors for missing files or invalid formats (like `.txt`).