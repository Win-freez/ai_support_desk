import asyncio

from alembic import context
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from src.repositories.chats.postgres.models import Chat, JobChat
from src.repositories.memory_chat.postgres.models import MemoryChat
from src.repositories.messages_chat.postgres.models import MessageChat
from src.utils.postgres.database import Base
from src.utils.postgres.settings import SettingsPostgres

# Import all mapped tables before comparing the database with Base.metadata.
target_metadata = Base.metadata
assert all(
    model.metadata is target_metadata
    for model in (Chat, MemoryChat, MessageChat, JobChat)
)


def run_migrations(connection: Connection | None = None) -> None:
    if connection is None:
        context.configure(
            dialect_name="postgresql",
            literal_binds=True,
            target_metadata=target_metadata,
        )
    else:
        context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    settings_postgres = SettingsPostgres()
    engine = create_async_engine(
        settings_postgres.DB_URL, poolclass=NullPool, hide_parameters=True
    )
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    run_migrations()
else:
    asyncio.run(run_migrations_online())
