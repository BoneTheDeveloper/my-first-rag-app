import os
from unittest.mock import patch
import pytest
from sqlalchemy import select

from rag_app.config.settings import EMBEDDING_DIM, PERSIST_DIRECTORY
from rag_app.infra.models import Document


@pytest.fixture
def mock_embeddings():
    """Mock aembed_documents to return synthetic vectors."""
    with patch("langchain_google_genai.GoogleGenerativeAIEmbeddings.aembed_documents") as mock:
        # Side effect that returns an array of matching length
        async def mock_aembed(texts):
            return [[0.05] * EMBEDDING_DIM for _ in texts]
        mock.side_effect = mock_aembed
        yield mock


@pytest.fixture
def sample_pdf(tmp_path):
    """Create a dummy PDF file for testing."""
    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n%Dummy PDF content\n")
    return pdf_path


@pytest.mark.asyncio
async def test_ingest_rejects_non_pdf(client, tmp_path, mock_embeddings):
    txt_path = tmp_path / "sample.txt"
    txt_path.write_text("Hello World")
    
    with open(txt_path, "rb") as f:
        response = await client.post("/ingest", files={"file": ("sample.txt", f, "text/plain")})
        
    assert response.status_code == 400
    assert "PDF" in response.json()["detail"]
    mock_embeddings.assert_not_called()


@pytest.mark.asyncio
async def test_ingest_missing_file_field(client):
    response = await client.post("/ingest")
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_ingest_happy_path(client, sample_pdf, mock_embeddings, db_session):
    """Combines test_ingest_returns_chunk_count, test_ingest_persists_rows, 
    test_ingest_stores_content_and_metadata, test_ingest_stores_vector_of_correct_dim."""
    
    # We need to mock load_document/split_documents too because our dummy PDF is invalid
    # for PyPDFLoader to actually parse.
    with patch("rag_app.ingestion.service.load_document") as mock_load, \
         patch("rag_app.ingestion.service.split_documents") as mock_split:
        
        from langchain_core.documents import Document as LCDocument
        dummy_docs = [
            LCDocument(page_content="chunk 1", metadata={"source": "sample.pdf", "page": 1}),
            LCDocument(page_content="chunk 2", metadata={"source": "sample.pdf", "page": 1})
        ]
        mock_load.return_value = dummy_docs
        mock_split.return_value = dummy_docs
        
        with open(sample_pdf, "rb") as f:
            response = await client.post("/ingest", files={"file": ("sample.pdf", f, "application/pdf")})
            
    assert response.status_code == 200
    data = response.json()
    assert data["source"] == "sample.pdf"
    assert data["chunks_ingested"] == 2
    
    mock_embeddings.assert_called_once_with(["chunk 1", "chunk 2"])
    
    # Check database
    result = await db_session.execute(select(Document).where(Document.source == "sample.pdf"))
    docs = result.scalars().all()
    
    assert len(docs) == 2
    assert docs[0].content == "chunk 1"
    assert docs[0].doc_metadata["page"] == 1
    assert len(docs[0].embedding) == EMBEDDING_DIM


@pytest.mark.asyncio
async def test_ingest_reupload_replaces_rows(client, sample_pdf, mock_embeddings, db_session):
    # Insert a dummy row first
    doc = Document(
        content="old chunk",
        source="sample.pdf",
        doc_metadata={},
        embedding=[0.0] * EMBEDDING_DIM
    )
    db_session.add(doc)
    await db_session.commit()
    
    with patch("rag_app.ingestion.service.load_document") as mock_load, \
         patch("rag_app.ingestion.service.split_documents") as mock_split:
        from langchain_core.documents import Document as LCDocument
        dummy_docs = [LCDocument(page_content="new chunk", metadata={})]
        mock_split.return_value = dummy_docs
        
        with open(sample_pdf, "rb") as f:
            await client.post("/ingest", files={"file": ("sample.pdf", f, "application/pdf")})
            
    # Check database
    result = await db_session.execute(select(Document).where(Document.source == "sample.pdf"))
    docs = result.scalars().all()
    
    # Should be 1 new chunk, the old chunk was deleted
    assert len(docs) == 1
    assert docs[0].content == "new chunk"


@pytest.mark.asyncio
async def test_temp_file_cleaned_up_on_failure(client, sample_pdf, mock_embeddings):
    # Make embeddings fail
    mock_embeddings.side_effect = Exception("API Error")
    
    import tempfile
    temp_dir_before = set(os.listdir(tempfile.gettempdir()))
    
    with patch("rag_app.ingestion.service.load_document") as mock_load, \
         patch("rag_app.ingestion.service.split_documents") as mock_split:
        from langchain_core.documents import Document as LCDocument
        mock_split.return_value = [LCDocument(page_content="fail_chunk")]
        
        with open(sample_pdf, "rb") as f:
            response = await client.post("/ingest", files={"file": ("sample.pdf", f, "application/pdf")})
            
    assert response.status_code == 500
    
    temp_dir_after = set(os.listdir(tempfile.gettempdir()))
    # Ensure no new files were left behind
    new_files = temp_dir_after - temp_dir_before
    # We only care about .pdf files
    pdf_files = [f for f in new_files if f.endswith(".pdf")]
    assert len(pdf_files) == 0


@pytest.mark.asyncio
async def test_ingest_does_not_write_chroma(client, sample_pdf, mock_embeddings, tmp_path):
    # Change PERSIST_DIRECTORY in config momentarily if possible, or just check the default
    chroma_dir = PERSIST_DIRECTORY
    
    # If the directory doesn't exist, it shouldn't be created
    if os.path.exists(chroma_dir):
        mtime_before = os.path.getmtime(chroma_dir)
    else:
        mtime_before = None
        
    with patch("rag_app.ingestion.service.load_document") as mock_load, \
         patch("rag_app.ingestion.service.split_documents") as mock_split:
        from langchain_core.documents import Document as LCDocument
        dummy_docs = [LCDocument(page_content="chunk", metadata={})]
        mock_split.return_value = dummy_docs
        
        with open(sample_pdf, "rb") as f:
            await client.post("/ingest", files={"file": ("sample.pdf", f, "application/pdf")})
            
    if mtime_before is not None:
        assert os.path.getmtime(chroma_dir) == mtime_before
    else:
        assert not os.path.exists(chroma_dir)
