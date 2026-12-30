import asyncio
import os
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

import pytest
import tiktoken
from alembic import command
from alembic.config import Config
from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from src.utils.postgres.database import create_engine_db
from src.utils.postgres.settings import SettingsPostgres


class EncodingOffline:
    def encode(self, text: str, *, disallowed_special: tuple[()]) -> bytes:
        return text.encode()


@pytest.fixture
def offline_tokenizer(monkeypatch: pytest.MonkeyPatch) -> None:
    # No vocabulary downloads. One byte per token distinguishes system and developer.
    monkeypatch.setattr(tiktoken, "encoding_for_model", lambda model: EncodingOffline())


@pytest.fixture(autouse=True)
def clear_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in os.environ.copy():
        if name.upper().startswith(("LLM_", "DESK_", "POSTGRES_")):
            monkeypatch.delenv(name)


@pytest.fixture
async def database(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[SettingsPostgres]:
    dsn = os.getenv("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests")
    url = make_url(dsn)
    monkeypatch.setenv("POSTGRES_HOST", url.host or "localhost")
    monkeypatch.setenv("POSTGRES_PORT", str(url.port or 5432))
    monkeypatch.setenv("POSTGRES_USER", url.username or "")
    monkeypatch.setenv("POSTGRES_PASSWORD", url.password or "")
    monkeypatch.setenv("POSTGRES_DB", url.database or "")
    settings = SettingsPostgres()
    schema = "test_" + uuid4().hex

    def set_schema_test(
        dialect: object, record: object, args: object, params: dict[str, object]
    ) -> None:
        params["server_settings"] = {"search_path": schema}

    async with create_engine_db(settings) as engine:
        async with engine.begin() as db:
            await db.execute(CreateSchema(schema))
        # Alembic, API и обработчики открывают независимые соединения с одной схемой теста.
        dialect = type(engine.dialect)
        event.listen(dialect, "do_connect", set_schema_test)
        try:
            config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
            await asyncio.to_thread(command.upgrade, config, "head")
            yield settings
        finally:
            event.remove(dialect, "do_connect", set_schema_test)
            async with engine.begin() as db:
                await db.execute(DropSchema(schema, cascade=True))
