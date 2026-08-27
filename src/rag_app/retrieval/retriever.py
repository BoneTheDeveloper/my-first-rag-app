from typing import Any

from langchain_core.documents import Document as LCDocument
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from rag_app.config.settings import RETRIEVER_K
from rag_app.generation.chain import build_answer_chain, build_llm, extract_answer, format_docs
from rag_app.generation.prompts import build_rag_prompt
from rag_app.infra.models import Document as DocumentRow
from rag_app.retrieval.vectorstore import build_embeddings

# Build singletons
embeddings_client = build_embeddings()
llm_client = build_llm()
rag_prompt = build_rag_prompt()
answer_chain = build_answer_chain(rag_prompt, llm_client)


async def search_similar(
    question: str, session: AsyncSession, k: int = RETRIEVER_K
) -> list[LCDocument]:
    """Search the database for documents similar to the question."""
    query_vector = await embeddings_client.aembed_query(question)

    stmt = (
        select(DocumentRow).order_by(DocumentRow.embedding.cosine_distance(query_vector)).limit(k)
    )
    result = await session.execute(stmt)
    rows = result.scalars().all()

    if not rows:
        return []

    return [LCDocument(page_content=row.content, metadata=row.doc_metadata or {}) for row in rows]


async def answer_question(question: str, session: AsyncSession) -> dict[str, Any]:
    """End-to-end RAG answer pipeline."""
    lc_docs = await search_similar(question, session)
    context = format_docs(lc_docs)

    response = await answer_chain.ainvoke({"context": context, "question": question})
    answer = extract_answer(response)

    return {"answer": answer, "sources": [doc.metadata for doc in lc_docs]}
