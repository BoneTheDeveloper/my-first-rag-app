# Project Roadmap: Monolith to RAG Migration

This document outlines the step-by-step implementation plan for migrating the monolithic application to a Retrieval-Augmented Generation (RAG) architecture using FastAPI, Chainlit, and PostgreSQL with pgvector.

## Phase 1: Database Foundation
**Goal:** Establish the PostgreSQL database connection, define relational and vector schemas, and set up migration tracking.

- [ ] **Setup SQLAlchemy async engine:** Create the database connection (`database.py`) using `asyncpg`.
- [ ] **Create DB Models:** Define the Chainlit relational tables and `Document` (vector) models (`models.py`).
- [ ] **Setup Alembic migrations:** Initialize Alembic and generate the first migration script to create the tables.
- [ ] **Write DB unit tests:** Write `pytest` tests using an isolated test database to verify `pgvector` inserts and queries.

## Phase 2: Ingestion Pipeline (Data Loading)
**Goal:** Build the backend logic to parse documents, chunk text, generate embeddings, and save them to the database.

- [ ] **Implement Document Parser & Chunker:** Logic to read text and split it into optimized chunk sizes.
- [ ] **Integrate Embedding API:** Connect to the embedding provider (e.g., OpenAI, local models) to convert chunks into vectors.
- [ ] **Build FastAPI `/ingest` Endpoint:** Create the HTTP route to trigger the ingestion process.
- [ ] **Write Ingestion API Tests:** Use `FastAPI.testclient` to mock the embedding API and verify database inserts.

## Phase 3: Retrieval & LLM (Core Logic)
**Goal:** Implement the semantic search and LLM generation logic.

- [ ] **Implement Cosine Similarity Search:** Use SQLAlchemy to query the top matching vectors for a given input.
- [ ] **Build LLM Prompt Context Logic:** Combine retrieved chunks with the user's prompt.
- [ ] **Build FastAPI `/chat` Endpoint:** Create the core route for LLM interaction.
- [ ] **Write Retrieval Logic Tests:** Mock the LLM response and ensure the context injection works correctly via `TestClient`.

## Phase 4: Frontend UI (Chainlit)
**Goal:** Connect the interactive UI prototype to the FastAPI backend and persist chat history.

- [ ] **Scaffold Chainlit App:** Initialize the Chainlit frontend.
- [ ] **Connect to FastAPI:** Configure Chainlit to communicate with the `/chat` backend route.
- [ ] **Implement Chat History Persistence:** Use `@cl.on_chat_resume` to load previous sessions from the PostgreSQL relational tables.
- [ ] **Perform Manual E2E Test:** End-to-end validation of document upload, querying, and chat history resumption.