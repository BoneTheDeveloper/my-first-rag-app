# System Architecture & Tech Stack

## 1. Overview
This document outlines the architecture for migrating the existing monolithic application into a modular Retrieval-Augmented Generation (RAG) application. The design embraces a decoupled architecture, separating the conversational UI from the backend logic while consolidating the persistence layer to minimize operational overhead.

## 2. Technology Stack

### 2.1. Backend API
- **Framework:** FastAPI (Python)
- **Paradigm:** Asynchronous API endpoints
- **Role:** Serves as the core orchestrator for embedding generation, vector retrieval, and interaction with the LLM API.

### 2.2. Frontend / Prototype UI
- **Framework:** Chainlit
- **Role:** Provides a rapid-prototyping, chat-based AI interface. Handles user interaction and streams responses.

### 2.3. Database & Storage
- **Engine:** PostgreSQL 16 (Containerized via Docker)
- **Vector Extension:** `pgvector`
- **Role:** Functions as an "All-in-One" persistent data store, handling both:
  - **Relational Data:** Chainlit chat history, user metadata, and application state.
  - **Vector Data:** Document chunks and high-dimensional embeddings for RAG retrieval.

### 2.4. Data Modeling & ORM
- **ORM:** SQLAlchemy 2.0 (using the `asyncpg` async driver)
- **Migrations:** Alembic
- **Role:** Manages database schemas strictly as Python code. It provides native integration with FastAPI's Pydantic data validation and enables seamless execution of complex vector queries (like cosine similarity search) without the maintenance burden of raw SQL.

## 3. Core RAG Data Flow

1. **Ingestion:** Documents are parsed, chunked, and embedded via a backend FastAPI pipeline. The vectors are saved to the PostgreSQL database using SQLAlchemy.
2. **User Interaction:** A user submits a query through the Chainlit interface.
3. **Semantic Search:** FastAPI intercepts the query, converts it to an embedding, and queries the database. SQLAlchemy uses `pgvector`'s indexing to perform a rapid Approximate Nearest Neighbor (ANN) search.
4. **Generation:** The retrieved context is bundled with the original query and sent to the LLM.
5. **Session Persistence:** As the chat progresses, Chainlit persists the thread and messages into the standard relational tables in the same PostgreSQL database, allowing users to resume chats later.
