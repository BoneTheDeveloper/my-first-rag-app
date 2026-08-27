# RAG App

A simple RAG (Retrieval-Augmented Generation) chatbot that answers questions about a PDF document using Google Gemini.

## Setup

1. Install dependencies:
```bash
uv sync
```

2. Get your Google API key from [Google AI Studio](https://aistudio.google.com/app/apikey) and add it to `.env`:
```
GOOGLE_API_KEY=your_api_key_here
```

## Database Setup & Migrations

This project uses PostgreSQL with `pgvector` hosted via Docker, and Alembic for schema migrations.

1. Start the database container:
```bash
docker compose up -d
```

2. Run the database migrations to create the tables:
```bash
uv run alembic upgrade head
```

*(If you ever need to wipe the database clean and start over, you can run `docker compose down -v` followed by the two commands above).*

## Run

```bash
uv run rag-app
```

The chatbot will load the employee handbook PDF and create a vector database. Then ask questions in the terminal.
