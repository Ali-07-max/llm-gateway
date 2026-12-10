import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

import llm_gateway.db.models  # noqa: F401
from alembic import context
from llm_gateway.core.config import get_settings
from llm_gateway.db.base import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


# SQLAlchemy metadata used by Alembic.
#
# Currently only User is registered.
# We will import all ORM models before enabling autogeneration.
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """
    Run migrations without an active database connection.
    """

    database_url = get_settings().database_url.render_as_string(hide_password=False)

    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_sync(connection: Connection) -> None:
    """
    Execute Alembic migrations using a synchronous
    connection adapted from the asynchronous engine.
    """

    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """
    Create an asynchronous engine for Alembic.
    """

    settings = get_settings()

    connectable = create_async_engine(
        settings.database_url,
        poolclass=pool.NullPool,
    )

    try:
        async with connectable.connect() as connection:
            await connection.run_sync(run_migrations_sync)

    finally:
        await connectable.dispose()


def run_migrations_online() -> None:
    """
    Run migrations using an active database connection.
    """

    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
