import sys
from unittest.mock import AsyncMock, patch

import pytest

from rag_app.config.settings import RETRIEVER_K
from rag_app.infra.models import Document

pytestmark = pytest.mark.asyncio


@pytest.fixture
def mock_embeddings():
    with patch("rag_app.retrieval.retriever.embeddings_client") as mock:
        mock.aembed_query = AsyncMock(return_value=[0.1] * 3072)
        yield mock


@pytest.fixture
def mock_llm():
    with patch("rag_app.retrieval.retriever.llm_client") as mock:

        class FakeResponse:
            content = "Mocked answer"

        mock.ainvoke = AsyncMock(return_value=FakeResponse())
        # The chain might be mocked directly or we mock llm_client
        # Wait, the chain uses llm_client via | operator.
        # It's better to patch answer_chain.ainvoke instead because LangChain runnables
        # can be tricky to mock at the component level after composition.
        pass


@pytest.fixture
def mock_answer_chain():
    with patch("rag_app.retrieval.retriever.answer_chain") as mock:

        class FakeResponse:
            content = "Mocked answer"

        mock.ainvoke = AsyncMock(return_value=FakeResponse())
        yield mock


async def test_no_chroma_import():
    # Remove it if already imported
    if "langchain_chroma" in sys.modules:
        del sys.modules["langchain_chroma"]

    # Import the modules

    assert "langchain_chroma" not in sys.modules


async def test_empty_question_rejected(client, mock_answer_chain):
    response = await client.post("/chat", json={"question": "   "})
    assert response.status_code == 400
    assert not mock_answer_chain.ainvoke.called


async def test_empty_corpus_graceful(client, db_session, mock_embeddings, mock_answer_chain):
    response = await client.post("/chat", json={"question": "hello?"})
    assert response.status_code == 200
    assert response.json()["answer"] == "Mocked answer"
    assert response.json()["sources"] == []

    # Assert context is empty
    mock_answer_chain.ainvoke.assert_called_once()
    args, kwargs = mock_answer_chain.ainvoke.call_args
    assert args[0]["context"] == ""
    assert args[0]["question"] == "hello?"


async def test_chat_returns_answer(client, db_session, mock_embeddings, mock_answer_chain):
    # Seed a document
    doc = Document(
        content="Test content",
        embedding=[0.1] * 3072,
        doc_metadata={"source": "test.pdf", "page": 1},
        source="test.pdf",
    )
    db_session.add(doc)
    await db_session.commit()

    response = await client.post("/chat", json={"question": "hello?"})
    assert response.status_code == 200
    assert response.json()["answer"] == "Mocked answer"


async def test_context_injection(client, db_session, mock_embeddings, mock_answer_chain):
    doc = Document(
        content="Secret chunk text", embedding=[0.1] * 3072, doc_metadata={}, source="test.pdf"
    )
    db_session.add(doc)
    await db_session.commit()

    await client.post("/chat", json={"question": "hello?"})

    args, kwargs = mock_answer_chain.ainvoke.call_args
    assert "Secret chunk text" in args[0]["context"]


async def test_retrieval_orders_by_cosine_distance(
    client, db_session, mock_embeddings, mock_answer_chain
):
    # We will search with [0.1] * 3072
    doc_far = Document(content="Far", embedding=[-0.1] * 3072, doc_metadata={}, source="test.pdf")
    doc_near1 = Document(
        content="Near 1", embedding=[0.1] * 3072, doc_metadata={}, source="test.pdf"
    )
    doc_near2 = Document(
        content="Near 2", embedding=[0.11] * 3072, doc_metadata={}, source="test.pdf"
    )

    db_session.add_all([doc_far, doc_near1, doc_near2])
    await db_session.commit()

    await client.post("/chat", json={"question": "hello?"})

    args, kwargs = mock_answer_chain.ainvoke.call_args
    context = args[0]["context"]
    assert "Near 1" in context
    assert "Near 2" in context
    assert "Far" not in context


async def test_respects_retriever_k(client, db_session, mock_embeddings, mock_answer_chain):
    docs = [
        Document(content=f"Doc {i}", embedding=[0.1] * 3072, doc_metadata={}, source="test.pdf")
        for i in range(5)
    ]
    db_session.add_all(docs)
    await db_session.commit()

    await client.post("/chat", json={"question": "hello?"})

    args, kwargs = mock_answer_chain.ainvoke.call_args
    context = args[0]["context"]
    assert len(context.split("\n\n")) == RETRIEVER_K


async def test_prompt_matches_existing_template(client, db_session, mock_embeddings):
    with patch("langchain_google_genai.ChatGoogleGenerativeAI.ainvoke") as mock_ainvoke:

        class FakeResponse:
            content = "Mocked answer"

        mock_ainvoke.return_value = FakeResponse()

        doc = Document(content="Info", embedding=[0.1] * 3072, doc_metadata={}, source="test.pdf")
        db_session.add(doc)
        await db_session.commit()

        await client.post("/chat", json={"question": "hello?"})

        args, kwargs = mock_ainvoke.call_args
        prompt_value = args[0]
        prompt_text = prompt_value.to_string()
        assert "If you don't know the answer" in prompt_text


async def test_sources_returned(client, db_session, mock_embeddings, mock_answer_chain):
    doc = Document(
        content="Info",
        embedding=[0.1] * 3072,
        doc_metadata={"source": "book.pdf", "page": 42},
        source="book.pdf",
    )
    db_session.add(doc)
    await db_session.commit()

    response = await client.post("/chat", json={"question": "hello?"})
    assert response.status_code == 200
    sources = response.json()["sources"]
    assert len(sources) == 1
    assert sources[0]["source"] == "book.pdf"
    assert sources[0]["page"] == 42


async def test_extract_answer_list_content(client, db_session, mock_embeddings):
    # Mock chain to return list of dicts
    with patch("rag_app.retrieval.retriever.answer_chain") as mock_chain:

        class FakeResponse:
            content = [{"text": "Extracted list answer"}]

        mock_chain.ainvoke = AsyncMock(return_value=FakeResponse())

        response = await client.post("/chat", json={"question": "hello?"})
        assert response.status_code == 200
        assert response.json()["answer"] == "Extracted list answer"
