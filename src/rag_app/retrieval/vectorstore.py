"""Build the embedding model, vector database, and retriever."""

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.vectorstores import VectorStoreRetriever
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from rag_app.config.settings import EMBEDDING_MODEL, PERSIST_DIRECTORY, RETRIEVER_K


def build_embeddings() -> GoogleGenerativeAIEmbeddings:
    return GoogleGenerativeAIEmbeddings(model=EMBEDDING_MODEL)


def build_vector_db(
    chunks: list[Document], embeddings: GoogleGenerativeAIEmbeddings
) -> Chroma:
    """Embed chunks and persist them to the vector database."""
    print("Creating vector database...")
    return Chroma.from_documents(
        documents=chunks, embedding=embeddings, persist_directory=PERSIST_DIRECTORY
    )


def get_retriever(vector_db: Chroma) -> VectorStoreRetriever:
    """Configure the database to act as a document retriever."""
    return vector_db.as_retriever(search_kwargs={"k": RETRIEVER_K})
