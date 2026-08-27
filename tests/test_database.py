import pytest
from sqlalchemy import select, text

from rag_app.config.settings import EMBEDDING_DIM
from rag_app.infra.models import Document
from rag_app.retrieval.retriever import DocumentRetriever

@pytest.mark.asyncio
async def test_vector_extension_available(db_session):
    """SELECT extname FROM pg_extension contains vector."""
    result = await db_session.execute(text("SELECT extname FROM pg_extension WHERE extname = 'vector'"))
    assert result.scalar() == "vector"


@pytest.mark.asyncio
async def test_insert_document_row(db_session):
    """Inserting a Document with a synthetic vector and nested JSONB round-trips correctly."""
    vector_data = [0.1] * EMBEDDING_DIM
    meta = {"source": "test.pdf", "page": 1, "nested": {"key": "value", "list": [1, 2, 3]}}
    doc = Document(
        content="Test content",
        doc_metadata=meta,
        source="test.pdf",
        embedding=vector_data
    )
    db_session.add(doc)
    await db_session.commit()
    
    # Read back
    result = await db_session.execute(select(Document).where(Document.source == "test.pdf"))
    saved_doc = result.scalar_one()
    
    assert saved_doc.content == "Test content"
    assert len(saved_doc.embedding) == EMBEDDING_DIM
    assert saved_doc.doc_metadata == meta


@pytest.mark.asyncio
async def test_cosine_similarity_ordering(db_session):
    """DocumentRetriever.search() returns documents ordered by cosine distance."""
    # Create an orthogonal set of vectors
    # vector 1 is close to our query
    vec1 = [0.9] + [0.0] * (EMBEDDING_DIM - 1)
    # vector 2 is perpendicular
    vec2 = [0.0, 1.0] + [0.0] * (EMBEDDING_DIM - 2)
    # vector 3 is completely opposite
    vec3 = [-0.9] + [0.0] * (EMBEDDING_DIM - 1)
    
    doc1 = Document(content="doc1", embedding=vec1, source="test1")
    doc2 = Document(content="doc2", embedding=vec2, source="test2")
    doc3 = Document(content="doc3", embedding=vec3, source="test3")
    
    db_session.add_all([doc1, doc2, doc3])
    await db_session.commit()
    
    query_vector = [1.0] + [0.0] * (EMBEDDING_DIM - 1)
    
    # Cosine distance order (smaller is closer)
    retriever = DocumentRetriever(db_session)
    top_docs = await retriever.search(query_vector, top_k=2)
    
    assert len(top_docs) == 2
    assert top_docs[0].content == "doc1"
    assert top_docs[1].content == "doc2"


