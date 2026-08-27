import asyncio
from typing import AsyncGenerator

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.sql import text

from rag_app.infra.models import Base
from rag_app.config.settings import DATABASE_URL

# Compute test database URL by replacing 'mydb' with 'mydb_test'
TEST_DATABASE_URL = DATABASE_URL.replace("/mydb", "/mydb_test")
MAINTENANCE_DATABASE_URL = DATABASE_URL.replace("/mydb", "/postgres")


@pytest_asyncio.fixture(scope="session")
async def setup_test_db():
    """Create the test database and run table creation once per session."""
    # Connect to maintenance db to drop/create the test db
    maintenance_engine = create_async_engine(MAINTENANCE_DATABASE_URL, isolation_level="AUTOCOMMIT")
    async with maintenance_engine.connect() as conn:
        # Terminate existing connections to test db
        await conn.execute(
            text(
                "SELECT pg_terminate_backend(pg_stat_activity.pid) "
                "FROM pg_stat_activity "
                "WHERE pg_stat_activity.datname = 'mydb_test' "
                "AND pid <> pg_backend_pid();"
            )
        )
        await conn.execute(text("DROP DATABASE IF EXISTS mydb_test"))
        await conn.execute(text("CREATE DATABASE mydb_test"))
    await maintenance_engine.dispose()

    # Now connect to the new test db
    test_engine = create_async_engine(TEST_DATABASE_URL)
    async with test_engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)
    await test_engine.dispose()

    yield

    # Teardown logic (optional, we recreate on startup anyway)
    # Could drop the database here if desired.


@pytest_asyncio.fixture
async def test_engine(setup_test_db):
    """Engine for the test database."""
    engine = create_async_engine(TEST_DATABASE_URL, pool_pre_ping=True)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(test_engine) -> AsyncGenerator[AsyncSession, None]:
    """Yields a database session that rolls back after each test."""
    connection = await test_engine.connect()
    transaction = await connection.begin()
    
    SessionLocal = async_sessionmaker(
        bind=connection, expire_on_commit=False, class_=AsyncSession
    )
    session = SessionLocal()
    
    yield session
    
    await session.close()
    await transaction.rollback()
    await connection.close()


@pytest_asyncio.fixture
async def client(db_session):
    """AsyncClient that uses the test database."""
    from httpx import AsyncClient, ASGITransport
    from rag_app.api.routes import app
    from rag_app.infra.database import get_session

    def override_get_session():
        yield db_session

    app.dependency_overrides[get_session] = override_get_session
    async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()
