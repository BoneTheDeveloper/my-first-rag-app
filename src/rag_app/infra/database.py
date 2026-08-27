"""Async SQLAlchemy engine, session factory, and the per-request FastAPI dependency."""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from rag_app.config.settings import DATABASE_URL

# pool_pre_ping avoids handing out connections the DB closed while idle — common
# when the compose container is restarted between requests during development.
engine = create_async_engine(DATABASE_URL, echo=False, pool_pre_ping=True)

# expire_on_commit=False so ORM objects stay readable after the request's commit.
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding a session scoped to a single request.

    Deliberately not a module-level session: AsyncSession is not concurrency-safe,
    and a shared one would leak transaction state between requests.
    """
    async with AsyncSessionLocal() as session:
        yield session
