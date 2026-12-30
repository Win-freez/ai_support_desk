import asyncio
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Connection, inspect

from src.utils.postgres.database import create_engine_db
from src.utils.postgres.settings import SettingsPostgres


async def test_migration_round_trip(database: SettingsPostgres) -> None:
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    await asyncio.to_thread(command.downgrade, config, "base")
    async with create_engine_db(database) as engine:
        async with engine.connect() as db:
            assert not await db.run_sync(lambda conn: inspect(conn).has_table("chats"))
        for _ in range(2):
            await asyncio.to_thread(command.upgrade, config, "head")
        await asyncio.to_thread(command.check, config)
        async with engine.connect() as db:
            revision = await db.run_sync(
                lambda conn: MigrationContext.configure(conn).get_current_revision()
            )
            assert revision == "0001"


async def test_schema_models_and_column_descriptions(
    database: SettingsPostgres,
) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.utils.postgres.database import Base, get_session_db

    tables_expected = {
        "chats": {"id_user", "id_lease", "seq_answered", "datetime_reply_due"},
        "messages_chat": {"id_chat", "count_tokens", "id_message_external"},
        "memory_chat": {"id_chat", "seq_summarized", "facts"},
    }
    assert set(Base.metadata.tables) == set(tables_expected)
    async with create_engine_db(database) as engine:
        async with get_session_db(engine) as first, get_session_db(engine) as second:
            assert isinstance(first, AsyncSession) and first is not second
            assert not first.sync_session.expire_on_commit
        async with engine.connect() as db:

            def check_columns(connection: Connection) -> None:
                inspector = inspect(connection)
                for name, fields in tables_expected.items():
                    columns = inspector.get_columns(name)
                    assert fields | {"datetime_created", "datetime_updated"} <= {
                        c["name"] for c in columns
                    }
                    assert all(c.get("comment") for c in columns)
                    assert inspector.get_table_comment(name)["text"]

            await db.run_sync(check_columns)
