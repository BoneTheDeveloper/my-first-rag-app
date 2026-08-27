import logging
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession
from langchain_core.embeddings import Embeddings
from langchain_core.documents import Document as LCDocument

from rag_app.infra.models import Document as DocumentRow
from rag_app.ingestion.loaders import load_document, split_documents


async def ingest_pdf(
    path: str, source: str, session: AsyncSession, embeddings: Embeddings
) -> int:
    """Load, chunk, embed, and persist a PDF into the database."""
    logging.info(f"Ingesting PDF: {source}")
    
    # These are blocking I/O calls, offloaded to the threadpool.
    import anyio
    raw_docs = await anyio.to_thread.run_sync(load_document, path)
    chunks = await anyio.to_thread.run_sync(split_documents, raw_docs)
    
    chunk_texts = [chunk.page_content for chunk in chunks]
    
    # Batch embed texts in chunks of 100
    batch_size = 100
    all_embeddings = []
    
    logging.info(f"Embedding {len(chunk_texts)} chunks...")
    for i in range(0, len(chunk_texts), batch_size):
        batch_texts = chunk_texts[i:i + batch_size]
        batch_embeddings = await embeddings.aembed_documents(batch_texts)
        all_embeddings.extend(batch_embeddings)
        
    # Delete any prior rows for this source to avoid duplicates on re-upload
    logging.info(f"Deleting old rows for source: {source}")
    await session.execute(delete(DocumentRow).where(DocumentRow.source == source))
    
    # Create DocumentRow objects
    logging.info("Saving chunks to database...")
    rows_to_insert = []
    for chunk, embedding in zip(chunks, all_embeddings, strict=True):
        row = DocumentRow(
            content=chunk.page_content,
            doc_metadata=chunk.metadata,
            source=source,
            embedding=embedding
        )
        rows_to_insert.append(row)
        
    session.add_all(rows_to_insert)
    await session.commit()
    
    logging.info(f"Successfully ingested {len(rows_to_insert)} chunks for {source}")
    return len(rows_to_insert)
