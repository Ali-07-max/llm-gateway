from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from llm_gateway.core.config import get_settings

settings = get_settings()


# Create the asynchronous SQLAlchemy engine.
engine = create_async_engine(
    settings.database_url,
    echo=settings.database_echo,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=5,
)


# Factory for creating independent database sessions.
SessionFactory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """
    FastAPI dependency that provides one database session
    per request and closes it after use.
    """

    async with SessionFactory() as session:
        yield session
