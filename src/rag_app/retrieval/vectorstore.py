"""Build the embedding model, vector database, and retriever."""

from langchain_google_genai import GoogleGenerativeAIEmbeddings

from rag_app.config.settings import EMBEDDING_MODEL


def build_embeddings() -> GoogleGenerativeAIEmbeddings:
    return GoogleGenerativeAIEmbeddings(model=EMBEDDING_MODEL)
