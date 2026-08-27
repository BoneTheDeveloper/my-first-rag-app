# Research Report: Database Architecture for Monolith to FastAPI + Chainlit RAG Migration

## Executive Summary
Migrating a monolithic application to a Retrieval-Augmented Generation (RAG) architecture using FastAPI (backend) and Chainlit (UI prototype) requires a dual-faceted database strategy. You need **relational persistence** for Chainlit's chat history/user sessions and **vector storage** for RAG semantic search. 

The industry consensus for 2024-2026 strongly recommends starting with **PostgreSQL + `pgvector`** as an "all-in-one" solution for both requirements. This minimizes operational overhead, leverages standard ORMs (SQLAlchemy) natively supported by FastAPI and Chainlit, and avoids distributed data synchronization issues. For applications expecting massive scale (>10M vectors) or complex hybrid search, separating the architecture into PostgreSQL (sessions/metadata) plus a dedicated vector database like **Qdrant** or **Pinecone** is the optimal path.

## Research Methodology
- **Sources consulted**: 3 comprehensive aggregations of industry standards, documentation, and 2024/2025 engineering consensus on RAG architectures.
- **Date range of materials**: 2024 - 2025 (latest architectural standards).
- **Key search terms used**: RAG database architecture, FastAPI vector database best practices, Chainlit chat history persistence, pgvector vs dedicated vector databases (Qdrant, Milvus, Weaviate).

## Key Findings

### 1. Technology Overview
A complete RAG app requires two types of data persistence:
1.  **Application State & Chat History (Relational/NoSQL)**: Chainlit requires a data layer to persist user sessions, threads, steps, and user feedback (essential for "Resume Chat" functionality).
2.  **Embeddings & Document Chunks (Vector Store)**: FastAPI needs to query high-dimensional vectors to retrieve context for the LLM.

### 2. Current State & Trends
The market has split into two dominant architectural patterns:
- **The Consolidated Architecture**: Using **PostgreSQL** with the `pgvector` extension. PostgreSQL handles traditional relational data (Chainlit user sessions, metadata) while `pgvector` handles vector embeddings. This is the dominant trend for early-to-mid stage RAG applications due to its ACID compliance and architectural simplicity.
- **The Disaggregated Architecture**: Using PostgreSQL for user sessions/metadata, alongside a **Dedicated Vector Database** (Pinecone, Qdrant, Milvus) for vector search. This is trending for high-concurrency, billion-vector scale, or teams requiring advanced Hybrid Search (BM25 + Semantic).

### 3. Best Practices
- **Chainlit Persistence**: You must explicitly enable Chainlit's Data Layer. Use the official PostgreSQL-based data layer or a custom SQLAlchemy implementation to store threads. Use `@cl.on_chat_resume` to hydrate the UI upon user return.
- **FastAPI Integration**: Always use asynchronous database drivers (e.g., `asyncpg` for PostgreSQL, or async SDKs for Qdrant/Pinecone) to prevent blocking FastAPI's event loop during heavy RAG retrieval steps.
- **Indexing**: Always use **HNSW** (Hierarchical Navigable Small World) indexes in your vector database (including `pgvector`) over IVFFlat for production to ensure sub-millisecond query latency.

### 4. Security Considerations
- **Multi-tenant Data Isolation**: RAG apps often handle sensitive user documents. Ensure your database supports Row-Level Security (RLS). PostgreSQL excels here, allowing you to isolate vector search results strictly to the authenticated user's ID.
- **Chainlit Authentication**: To securely resume chat history, integrate an authentication provider (OAuth, Password) in Chainlit and map the `user.identifier` to your database queries.

### 5. Performance Insights
- **`pgvector` vs Dedicated**: `pgvector` can comfortably handle up to ~10 million vectors with proper HNSW indexing on standard hardware.
- **Metadata Filtering**: RAG accuracy heavily relies on filtering (e.g., "search this vector, but only in documents from 2024"). Qdrant and Weaviate outperform basic SQL databases when doing highly complex pre-filtering on massive metadata JSONs.

## Comparative Analysis: Vector Database Selection

| Database | Architecture Fit | Pros | Cons | Best For |
| :--- | :--- | :--- | :--- | :--- |
| **PostgreSQL + pgvector** | Consolidated | Single DB to manage; perfect for Chainlit persistence + vectors; ACID compliant. | High vector loads can steal CPU from transactional queries. | 90% of use cases; standard SME migration. |
| **Qdrant** | Disaggregated | Extremely fast (Rust); excellent metadata filtering; async-first Python SDK. | Requires maintaining two DBs (Postgres + Qdrant). | High performance, self-hosted, advanced filtering. |
| **Pinecone** | Disaggregated | Zero-ops; managed serverless; effortless FastAPI integration. | Can get expensive at scale; lack of local testing capability. | Teams lacking DevOps; rapid cloud deployment. |
| **Weaviate** | Disaggregated | Built-in vectorization; excellent Hybrid search (BM25 + Vector). | Steeper learning curve (GraphQL). | Apps needing keyword + semantic search parity. |

## Implementation Recommendations

### Recommended Architecture
**Step 1**: Provision a PostgreSQL instance (e.g., Supabase, Neon, RDS).
**Step 2**: Enable `pgvector` extension.
**Step 3**: Use PostgreSQL for **both** Chainlit's data layer (users, chat threads) and FastAPI's RAG retrieval (document chunks, embeddings).

### Quick Start Guide
1. **Setup Postgres**: `CREATE EXTENSION vector;`
2. **Chainlit Config**: In `.chainlit/config.toml`, configure the data layer or write a custom SQLAlchemy data layer referencing your `DATABASE_URL`.
3. **FastAPI Backend**: Expose endpoints for `/ingest` (chunking & embedding to pgvector) and `/retrieve` (performing cosine similarity search).

### Code Examples

**FastAPI + SQLAlchemy (pgvector) Async Query:**
```python
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from pgvector.sqlalchemy import Vector
from sqlalchemy import select

# Use asyncpg for FastAPI
engine = create_async_engine("postgresql+asyncpg://user:pass@localhost/db")


async def search_similar_documents(query_embedding: list[float], limit: int = 5):
    async with AsyncSession(engine) as session:
        # Cosine distance: document.embedding <=> query_embedding
        stmt = (
            select(Document)
            .order_by(Document.embedding.cosine_distance(query_embedding))
            .limit(limit)
        )
        result = await session.execute(stmt)
        return result.scalars().all()
```

**Chainlit Data Layer Hook:**
```python
import chainlit as cl


@cl.on_chat_resume
async def on_chat_resume(thread: cl.ThreadDict):
    # This hook is triggered when a user resumes a chat.
    # The official data layer automatically fetches the thread from Postgres.
    # Here you can re-hydrate your LangChain/LlamaIndex memory objects.
    memory = restore_memory_from_db(thread["id"])
    cl.user_session.set("memory", memory)
```

### Common Pitfalls
1. **Synchronous DB calls in FastAPI**: Using standard `psycopg2` will block FastAPI. Always use `asyncpg`.
2. **Missing Indexes**: Querying `pgvector` without creating an HNSW index results in sequential scans. Performance will plummet after 100k vectors.
3. **Ephemeral Chainlit**: Forgetting to configure a persistent Data Layer in Chainlit, causing users to lose their chat history on browser refresh.

## Resources & References
### Official Documentation
- [pgvector Documentation](https://github.com/pgvector/pgvector)
- [Chainlit Data Layer & Persistence](https://docs.chainlit.io/data-layer)
- [FastAPI Async SQL (SQLAlchemy)](https://fastapi.tiangolo.com/advanced/async-sql-relational-databases/)

### Recommended Tutorials
- *Migrating from Monolith to Microservices with FastAPI* (Architecture Patterns)
- *Supabase + pgvector for RAG applications*

## Appendices

### A. Glossary
- **RAG**: Retrieval-Augmented Generation.
- **HNSW**: Hierarchical Navigable Small World, the standard indexing algorithm for fast approximate nearest neighbor (ANN) search.
- **Hybrid Search**: Combining keyword search (BM25) with semantic vector search to improve RAG accuracy.

### B. Unresolved Questions
- What is the exact data volume (number of documents/vectors) expected for this migration? (This dictates whether to stop at `pgvector` or adopt Qdrant).
- What ORM does the current monolithic app use? (If SQLAlchemy, migration to PostgreSQL/pgvector will be highly synergistic).