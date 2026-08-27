"""SQLAlchemy ORM models: the app's vector table plus Chainlit's data-layer tables.

Two independent groups share one database:

* ``documents`` is ours — chunk text and its embedding, written by ingestion and
  read by retrieval.
* ``users``/``threads``/``steps``/``elements``/``feedbacks`` belong to Chainlit at
  runtime. Chainlit's ``SQLAlchemyDataLayer`` issues raw SQL against these exact
  table names using quoted camelCase column identifiers, so every column below is
  declared with an explicit name and the Python attribute stays snake_case.
  Alembic owns the DDL; Chainlit only reads and writes rows.

Do not "improve" the Chainlit column types — its data layer writes ISO-8601
timestamp *strings*, not native timestamps, and string UUIDs rather than objects.
"""

from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TIMESTAMP, Boolean

from rag_app.config.settings import EMBEDDING_DIM


class Base(DeclarativeBase):
    """Declarative base. Lives here (not in database.py) so alembic/env.py can
    import metadata without pulling in the engine, and vice versa."""


# --------------------------------------------------------------------------- #
# Vector group — owned by this app
# --------------------------------------------------------------------------- #


class Document(Base):
    """One embedded chunk of a source PDF.

    Mirrors a LangChain ``Document``: ``content`` is its ``page_content`` and
    ``doc_metadata`` its ``metadata``. The attribute cannot be called ``metadata``
    — that name is reserved on SQLAlchemy declarative classes.
    """

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    doc_metadata: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # Uploaded filename, indexed so a re-upload can replace that file's prior rows.
    source: Mapped[str] = mapped_column(String(1024), nullable=False, index=True)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )


# --------------------------------------------------------------------------- #
# Relational group — Chainlit's data layer. Column names are its contract.
# --------------------------------------------------------------------------- #


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True)
    identifier: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    user_metadata: Mapped[dict] = mapped_column("metadata", JSONB, nullable=False)
    created_at: Mapped[str | None] = mapped_column("createdAt", Text)


class Thread(Base):
    __tablename__ = "threads"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True)
    created_at: Mapped[str | None] = mapped_column("createdAt", Text)
    name: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[str | None] = mapped_column(
        "userId", UUID(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE")
    )
    user_identifier: Mapped[str | None] = mapped_column("userIdentifier", Text)
    tags: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    thread_metadata: Mapped[dict | None] = mapped_column("metadata", JSONB)


class Step(Base):
    """One user or assistant message. This is the roadmap's "ChatMessage" — see
    plan AD-1. Chainlit inserts every non-None key of ``Step.to_dict()``, so a
    missing column here is a hard INSERT failure at runtime, not a silent no-op.
    """

    __tablename__ = "steps"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    thread_id: Mapped[str] = mapped_column(
        "threadId",
        UUID(as_uuid=False),
        ForeignKey("threads.id", ondelete="CASCADE"),
        nullable=False,
    )
    parent_id: Mapped[str | None] = mapped_column("parentId", UUID(as_uuid=False))
    streaming: Mapped[bool] = mapped_column(Boolean, nullable=False)
    wait_for_answer: Mapped[bool | None] = mapped_column("waitForAnswer", Boolean)
    is_error: Mapped[bool | None] = mapped_column("isError", Boolean)
    step_metadata: Mapped[dict | None] = mapped_column("metadata", JSONB)
    tags: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    input: Mapped[str | None] = mapped_column(Text)
    output: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str | None] = mapped_column("createdAt", Text)
    command: Mapped[str | None] = mapped_column(Text)
    start: Mapped[str | None] = mapped_column(Text)
    end: Mapped[str | None] = mapped_column(Text)
    generation: Mapped[dict | None] = mapped_column(JSONB)
    # TEXT, not BOOLEAN: create_step writes str(showInput).lower().
    show_input: Mapped[str | None] = mapped_column("showInput", Text)
    language: Mapped[str | None] = mapped_column(Text)
    indent: Mapped[int | None] = mapped_column(Integer)
    default_open: Mapped[bool | None] = mapped_column("defaultOpen", Boolean)
    # Not in Chainlit's published DDL, but Step.to_dict() emits it with a False
    # default, so 2.12.0 always includes it in the INSERT column list.
    auto_collapse: Mapped[bool | None] = mapped_column("autoCollapse", Boolean)
    modes: Mapped[dict | None] = mapped_column(JSONB)


class Element(Base):
    __tablename__ = "elements"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True)
    thread_id: Mapped[str | None] = mapped_column(
        "threadId", UUID(as_uuid=False), ForeignKey("threads.id", ondelete="CASCADE")
    )
    type: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    chainlit_key: Mapped[str | None] = mapped_column("chainlitKey", Text)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    display: Mapped[str | None] = mapped_column(Text)
    object_key: Mapped[str | None] = mapped_column("objectKey", Text)
    size: Mapped[str | None] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer)
    language: Mapped[str | None] = mapped_column(Text)
    for_id: Mapped[str | None] = mapped_column("forId", UUID(as_uuid=False))
    mime: Mapped[str | None] = mapped_column(Text)
    props: Mapped[dict | None] = mapped_column(JSONB)
    # Emitted by Element.to_dict() for audio/video elements; absent from the
    # published DDL. Nullable, so unused by this MVP's text-only flow.
    auto_play: Mapped[bool | None] = mapped_column("autoPlay", Boolean)
    player_config: Mapped[dict | None] = mapped_column("playerConfig", JSONB)


class Feedback(Base):
    __tablename__ = "feedbacks"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True)
    for_id: Mapped[str] = mapped_column("forId", UUID(as_uuid=False), nullable=False)
    thread_id: Mapped[str] = mapped_column(
        "threadId",
        UUID(as_uuid=False),
        ForeignKey("threads.id", ondelete="CASCADE"),
        nullable=False,
    )
    value: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
