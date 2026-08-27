"""Load the source PDF and split it into retrievable chunks."""

import logging

from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from rag_app.config.settings import CHUNK_OVERLAP, CHUNK_SIZE, PDF_PATH


def load_document(pdf_path: str = PDF_PATH) -> list[Document]:
    """Load the PDF document into a list of LangChain Documents."""
    logging.info("Loading PDF document...")
    loader = PyPDFLoader(pdf_path)
    return loader.load()


def split_documents(document: list[Document]) -> list[Document]:
    """Chunk documents for embedding and retrieval."""
    logging.info("Chunking text...")
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP
    )
    return text_splitter.split_documents(document)
