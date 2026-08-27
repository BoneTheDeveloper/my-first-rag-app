"""Assemble the retriever, prompt, and LLM into a RAG chain (LCEL)."""

from langchain_core.documents import Document
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.prompts import PromptTemplate
from langchain_core.runnables import Runnable, RunnablePassthrough
from langchain_core.vectorstores import VectorStoreRetriever
from langchain_google_genai import ChatGoogleGenerativeAI

from rag_app.config.settings import LLM_MODEL, LLM_TEMPERATURE


def build_llm() -> BaseChatModel:
    """Initialize the free Gemini model tier."""
    return ChatGoogleGenerativeAI(model=LLM_MODEL, temperature=LLM_TEMPERATURE)


def format_docs(docs: list[Document]) -> str:
    """Stitch retrieved chunks into a single text block."""
    return "\n\n".join(doc.page_content for doc in docs)


def build_rag_chain(
    retriever: VectorStoreRetriever, prompt: PromptTemplate, llm: BaseChatModel
) -> Runnable:
    """Connect retriever, prompt, and LLM using LangChain Expression Language (LCEL)."""
    return (
        {"context": retriever | format_docs, "question": RunnablePassthrough()}
        | prompt
        | llm
    )


def extract_answer(response) -> str:
    """Clean up the output if Gemini returns a list of content blocks."""
    if isinstance(response.content, list):
        return response.content[0]["text"]
    return response.content
