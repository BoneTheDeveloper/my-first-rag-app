import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, StatementError

from rag_app.config.settings import EMBEDDING_DIM
from rag_app.infra.models import Document


@pytest.mark.asyncio
async def test_vector_extension_available(db_session):
    """SELECT extname FROM pg_extension contains vector."""
    result = await db_session.execute(text("SELECT extname FROM pg_extension WHERE extname = 'vector'"))
    assert result.scalar() == "vector"


@pytest.mark.asyncio
async def test_insert_document_row(db_session):
    """Inserting a Document with a synthetic vector round-trips correctly."""
    vector_data = [0.1] * EMBEDDING_DIM
    doc = Document(
        content="Test content",
        doc_metadata={"source": "test.pdf", "page": 1},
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


@pytest.mark.asyncio
async def test_cosine_similarity_ordering(db_session):
    """select(Document).order_by(Document.embedding.cosine_distance(q)).limit(2) returns them in the expected order."""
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
    stmt = select(Document).order_by(Document.embedding.cosine_distance(query_vector)).limit(2)
    result = await db_session.execute(stmt)
    top_docs = result.scalars().all()
    
    assert len(top_docs) == 2
    assert top_docs[0].content == "doc1"
    assert top_docs[1].content == "doc2"


@pytest.mark.asyncio
async def test_wrong_dimension_rejected(db_session):
    """Inserting a vector of the wrong length raises a DB error."""
    wrong_vector = [0.1] * (EMBEDDING_DIM - 1)
    doc = Document(content="wrong dim", embedding=wrong_vector, source="test")
    db_session.add(doc)
    
    with pytest.raises((DBAPIError, StatementError)):
        await db_session.commit()


@pytest.mark.asyncio
async def test_chainlit_tables_exist(db_session):
    """queries information_schema.tables for all five names, and information_schema.columns for the camelCase identifiers."""
    tables = ['users', 'threads', 'steps', 'elements', 'feedbacks']
    
    for table in tables:
        res = await db_session.execute(
            text("SELECT table_name FROM information_schema.tables WHERE table_name = :tbl"),
            {"tbl": table}
        )
        assert res.scalar() == table
        
    # Check for specific camelCase identifiers
    # createdAt in users
    res = await db_session.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = 'users' AND column_name = 'createdAt'"))
    assert res.scalar() == "createdAt"
    
    # threadId in steps
    res = await db_session.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = 'steps' AND column_name = 'threadId'"))
    assert res.scalar() == "threadId"

    # userIdentifier in threads
    res = await db_session.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = 'threads' AND column_name = 'userIdentifier'"))
    assert res.scalar() == "userIdentifier"


@pytest.mark.asyncio
async def test_document_metadata_jsonb(db_session):
    """doc_metadata stores and returns a nested dict unchanged."""
    meta = {"source": "manual", "nested": {"key": "value", "list": [1, 2, 3]}}
    doc = Document(
        content="metadata test",
        doc_metadata=meta,
        source="test",
        embedding=[0.0] * EMBEDDING_DIM
    )
    db_session.add(doc)
    await db_session.commit()
    
    result = await db_session.execute(select(Document).where(Document.content == "metadata test"))
    saved_doc = result.scalar_one()
    
    assert saved_doc.doc_metadata == meta
