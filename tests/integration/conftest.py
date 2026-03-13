"""
Integration test fixtures.

Starts a real PostgreSQL container, creates the schema, and provides
an async session and HTTP client. Tables are truncated after each test.
"""

from collections.abc import AsyncGenerator
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from testcontainers.postgres import PostgresContainer

from app.database import Base, get_db
from app.main import app
from app.services.bank_api import AcquiringCheckResponse, AcquiringStartResponse, BankApiClient


@pytest.fixture(scope="session")
def postgres_container():
    with PostgresContainer("postgres:16-alpine") as pg:
        yield pg


@pytest.fixture(scope="session")
def db_url(postgres_container: PostgresContainer) -> str:
    host = postgres_container.get_container_host_ip()
    port = postgres_container.get_exposed_port(5432)
    user = postgres_container.username
    password = postgres_container.password
    db = postgres_container.dbname
    return f"postgresql+asyncpg://{user}:{password}@{host}:{port}/{db}"


@pytest_asyncio.fixture(scope="session")
async def db_engine(db_url: str):
    engine = create_async_engine(db_url, echo=False, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine) -> AsyncGenerator[AsyncSession, None]:
    """Async session for one test. Truncates all tables after each test."""
    session_factory = async_sessionmaker(bind=db_engine, expire_on_commit=False, autoflush=False)
    async with session_factory() as session:
        yield session
    async with db_engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE payments, orders RESTART IDENTITY CASCADE"))


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """AsyncClient wired to the real DB session (rolled back after test)."""

    async def override_get_db():
        yield db_session

    async def override_bank_client():
        bank = MagicMock(spec=BankApiClient)
        bank.acquiring_start = AsyncMock(
            return_value=AcquiringStartResponse(bank_payment_id="test-bank-id-001")
        )
        bank.acquiring_check = AsyncMock(
            return_value=AcquiringCheckResponse(
                bank_payment_id="test-bank-id-001",
                amount=Decimal("500.00"),
                status="paid",
                paid_at=None,
            )
        )
        yield bank

    from unittest.mock import patch

    from app.api.deps import get_bank_client
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_bank_client] = override_bank_client

    with patch("app.api.v1.payments.sync_acquiring_payment.apply_async"):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as ac:
            yield ac

    app.dependency_overrides.clear()
