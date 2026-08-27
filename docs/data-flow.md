# RAG Architecture Data Flow

The following Mermaid diagram outlines the ingestion and retrieval data flows for the FastAPI + Chainlit + PostgreSQL stack.

```mermaid
flowchart TB
    User((User))

    subgraph UI [Frontend Prototype]
        Chainlit[Chainlit Chat UI]
    end

    subgraph API [FastAPI Backend]
        Ingest[Ingestion Route]
        Chunker[Text Chunker]
        EmbedAPI[Embedding Logic]
        ChatRoute[Retrieval & LLM Route]
    end

    subgraph DB [PostgreSQL 16 'All-in-One']
        Relational[(Relational Tables\nChat History, Users)]
        VectorDB[(pgvector Tables\nText Chunks, Vectors)]
    end

    subgraph External [External / Storage]
        FileStore[(Raw File Storage\nLocal/S3)]
        LLM[LLM Provider\nOpenAI, Anthropic, etc.]
    end

    %% Ingestion Flow
    User -- "1. Uploads PDF" --> Ingest
    Ingest -- "2. Saves original file" --> FileStore
    Ingest -- "3. Extracts text" --> Chunker
    Chunker -- "4. Sends chunks" --> EmbedAPI
    EmbedAPI -- "5. Gets embeddings" --> LLM
    EmbedAPI -- "6. Stores text chunk + vector" --> VectorDB

    %% Chat/Retrieval Flow
    User -- "A. Asks Question" --> Chainlit
    Chainlit -- "B. Saves session/thread" --> Relational
    Chainlit -- "C. Forwards question" --> ChatRoute
    ChatRoute -- "D. Embeds question" --> EmbedAPI
    EmbedAPI -- "E. Gets query vector" --> LLM
    ChatRoute -- "F. Vector Similarity Search" --> VectorDB
    VectorDB -- "G. Returns top matching text chunks" --> ChatRoute
    ChatRoute -- "H. Sends prompt + text chunks" --> LLM
    LLM -- "I. Returns Generated Answer" --> ChatRoute
    ChatRoute -- "J. Streams Answer" --> Chainlit
    Chainlit -- "K. Updates Chat History" --> Relational
```
