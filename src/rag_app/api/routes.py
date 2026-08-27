import os
import tempfile
from typing import Annotated, Any

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from rag_app.infra.database import get_session
from rag_app.ingestion.service import ingest_pdf
from rag_app.retrieval.retriever import answer_question
from rag_app.retrieval.vectorstore import build_embeddings

app = FastAPI(title="RAG App")

# Build the embeddings client once at module scope to avoid re-reading credentials
embeddings_client = build_embeddings()


@app.post("/ingest")
async def ingest(
    file: Annotated[UploadFile, File(...)], session: Annotated[AsyncSession, Depends(get_session)]
):
    """Accepts a PDF upload, chunks it, and ingests it into the vector database."""

    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")
    if file.content_type != "application/pdf":
        raise HTTPException(
            status_code=400, detail="Invalid content type. Must be application/pdf."
        )

    temp_path = None
    try:
        # Create a temp file to hold the uploaded PDF
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(await file.read())
            temp_path = tmp.name

        chunks_ingested = await ingest_pdf(
            path=temp_path, source=file.filename, session=session, embeddings=embeddings_client
        )

        return {"source": file.filename, "chunks_ingested": chunks_ingested}

    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


class ChatRequest(BaseModel):
    question: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[dict[str, Any]]


@app.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest, session: Annotated[AsyncSession, Depends(get_session)]
):
    """Answers a question using the RAG pipeline."""
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    result = await answer_question(request.question, session)
    return ChatResponse(answer=result["answer"], sources=result["sources"])
