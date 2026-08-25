"""Prompt templates for the RAG chain."""

from langchain_core.prompts import PromptTemplate

# Hidden prompt structure for the LLM
RAG_TEMPLATE = """
Use the following pieces of retrieved context to answer the question.
If you don't know the answer, just say that you don't know.
Use three sentences maximum and keep the answer concise.

Context: {context}

Question: {question}

Answer:
"""


def build_rag_prompt() -> PromptTemplate:
    return PromptTemplate.from_template(RAG_TEMPLATE)
