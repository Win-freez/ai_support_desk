import asyncio
from datetime import timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Connection, func, inspect, update
from sqlalchemy.ext.asyncio import AsyncEngine

from src.repositories.chats.base.enums import StatusJobChat, TypeJobChat
from src.repositories.chats.base.repository import RepositoryJobsChatBase
from src.repositories.chats.postgres.models import Chat as ModelChat
from src.repositories.chats.postgres.models import JobChat
from src.utils.postgres.database import create_engine_db
from src.utils.postgres.settings import SettingsPostgres


@pytest.mark.usefixtures("database")
async def test_chat_ownership_dedup_and_restart() -> None:
    from src.applications.chats import (
        ApplicationChatCreate,
        ApplicationChatProcess,
        ApplicationMessageGetList,
        ApplicationMessageSend,
        DTOMessageIncoming,
    )
    from src.domains.chats.exceptions import ExceptionChatNotFound
    from src.ioc.settings import SettingsChats
    from src.main import create_application_chats

    settings = SettingsChats(debounce_seconds=0)
    async with create_application_chats(settings) as app, app() as scope:
        create = await scope.get(ApplicationChatCreate)
        send = await scope.get(ApplicationMessageSend)
        get = await scope.get(ApplicationMessageGetList)
        chat = await create.run("alice")
        other = await create.run("alice")
        with pytest.raises(ExceptionChatNotFound):
            await send.run(DTOMessageIncoming("bob", chat.id, "hi"))
        with pytest.raises(ExceptionChatNotFound):
            await get.run(("bob", chat.id))
        first, retry = await asyncio.gather(
            *[
                send.run(
                    DTOMessageIncoming(
                        "alice", chat.id, "one", id_message_external="m1"
                    )
                )
                for _ in range(2)
            ]
        )
        assert first.id == retry.id
        await send.run(DTOMessageIncoming("alice", chat.id, "two"))
        process = await scope.get(ApplicationChatProcess)
        assert await process.run()
        assert not await process.run()
        assert await get.run(("alice", other.id)) == []
    async with create_application_chats(settings) as app, app() as scope:
        get = await scope.get(ApplicationMessageGetList)
        messages = await get.run(("alice", chat.id))
        assert [m.seq for m in messages] == [1, 2, 3]
        assert [m.role for m in messages] == ["user", "user", "assistant"]
        assert "one\ntwo" in messages[2].content
        assert await get.run(("alice", chat.id), after=1, limit=1) == [messages[1]]


@pytest.mark.usefixtures("database")
async def test_lease_and_stale_reply() -> None:
    from src.applications.chats import (
        ApplicationChatCreate,
        ApplicationMessageSend,
        DTOMessageIncoming,
    )
    from src.ioc.settings import SettingsChats
    from src.main import create_application_chats
    from src.repositories.messages_chat.base.repository import (
        RepositoryMessagesChatBase,
    )

    async with (
        create_application_chats(SettingsChats(debounce_seconds=0)) as app,
        app() as scope,
    ):
        create = await scope.get(ApplicationChatCreate)
        send = await scope.get(ApplicationMessageSend)
        chat = await create.run("alice")
        await send.run(DTOMessageIncoming("alice", chat.id, "old"))
        jobs = await scope.get(RepositoryJobsChatBase)
        messages = await scope.get(RepositoryMessagesChatBase)
        job = await jobs.claim_job()
        assert job is not None
        assert await jobs.claim_job() is None
        await send.run(DTOMessageIncoming("alice", chat.id, "correction"))
        assert (
            await messages.add_reply(
                "alice", chat.id, job.chat.version, job.id_lease, "stale", 1, False
            )
            is None
        )
        await jobs.release_job(job)
        new = await jobs.claim_job()
        assert new and new.chat.version == 2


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
            assert revision == "0003"


@pytest.mark.usefixtures("database")
async def test_http_api(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    from src.applications.chats import ApplicationChatProcess
    from src.ioc.settings import SettingsChats
    from src.main import create_app, create_application_chats

    monkeypatch.setenv("DESK_DEMO", "true")
    monkeypatch.setenv("DESK_DEBOUNCE_SECONDS", "0")
    monkeypatch.setenv("DESK_API_KEYS", '{"alice":"alice-test","bob":"bob-test"}')
    with TestClient(create_app()) as client:
        assert client.get("/healthcheck").status_code == 200
        assert client.get("/v1/chats").status_code == 401
        client.headers["Authorization"] = "Bearer alice-test"
        created = client.post("/v1/chats", json={"title": "Test"})
        assert created.status_code == 201
        path = "/v1/chats/" + created.json()["id"]
        assert client.get(path).json()["status"] == "ready"
        assert len(client.get("/v1/chats").json()) == 1
        invalid = client.post(path + "/messages", json={"content": "   "})
        assert invalid.status_code == 422
        assert invalid.json() == {"detail": "Invalid chat input"}
        oversized = client.post(path + "/messages", json={"content": "x" * 10000})
        assert oversized.status_code == 413
        assert oversized.json() == {"detail": "Input token budget exceeded"}
        sent = client.post(
            path + "/messages", json={"content": "Hi", "id_message_external": "m1"}
        )
        assert sent.status_code == 202
        assert sent.json()["id_chat"] == created.json()["id"]
        assert sent.json()["id_message_external"] == "m1"
        repeated = client.post(
            path + "/messages", json={"content": "Hi", "external_message_id": "m1"}
        )
        assert repeated.json()["id"] == sent.json()["id"]
        conflict = client.post(
            path + "/messages", json={"content": "Other", "id_message_external": "m1"}
        )
        assert conflict.status_code == 409
        assert conflict.json() == {
            "detail": "Message ID already used for different content"
        }
        # В API нет встроенных воркеров. Второй контейнер исполняет задание.
        await asyncio.sleep(0.35)
        assert client.get(path).json()["status"] == "pending"
        async with create_application_chats(SettingsChats()) as app, app() as scope:
            assert await (await scope.get(ApplicationChatProcess)).run()
        assert client.get(path).json()["status"] == "ready"
        history = client.get(path + "/messages").json()
        assert [m["role"] for m in history] == ["user", "assistant"]
        client.headers["Authorization"] = "Bearer bob-test"
        missing = client.get(path + "/messages")
        assert missing.status_code == 404
        assert missing.json() == {"detail": "Chat not found"}
        assert client.get("/v1/chats").json() == []


@pytest.mark.usefixtures("database")
async def test_long_chat_memory_is_local_and_continues() -> None:
    from src.applications.chats import (
        ApplicationChatCreate,
        ApplicationChatProcess,
        ApplicationMessageGetList,
        ApplicationMessageSend,
        DTOMessageIncoming,
    )
    from src.ioc.settings import SettingsChats, SettingsLLM
    from src.main import create_application_chats
    from src.repositories.memory_chat.base.repository import RepositoryMemoryChatBase

    settings = SettingsChats(debounce_seconds=0)
    async with (
        create_application_chats(
            settings, SettingsLLM(model="demo", limit_tokens_input=3000)
        ) as container,
        container() as scope,
    ):
        create = await scope.get(ApplicationChatCreate)
        send = await scope.get(ApplicationMessageSend)
        process = await scope.get(ApplicationChatProcess)
        memory = await scope.get(RepositoryMemoryChatBase)
        history = await scope.get(ApplicationMessageGetList)
        chat = await create.run("alice")
        other = await create.run("alice")
        for i in range(18):
            await send.run(DTOMessageIncoming("alice", chat.id, str(i) + "x" * 160))
            assert await process.run()
            for _ in range(5):
                if not await process.run():
                    break
        stored = await memory.get_memory("alice", chat.id)
        assert stored.version >= 2
        assert 0 < stored.seq_summarized < 36
        assert (await memory.get_memory("alice", other.id)).version == 0
        assert (await memory.get_memory("bob", chat.id)).version == 0
        assert len(await history.run(("alice", chat.id))) == 36


@pytest.mark.usefixtures("database")
async def test_large_exchange_does_not_stop_future_summaries() -> None:
    from src.applications.chats import (
        ApplicationChatCreate,
        ApplicationChatProcess,
        ApplicationMessageSend,
        DTOMessageIncoming,
    )
    from src.ioc.settings import SettingsChats, SettingsLLM
    from src.main import create_application_chats
    from src.repositories.memory_chat.base.repository import RepositoryMemoryChatBase

    settings = SettingsChats(debounce_seconds=0)
    async with (
        create_application_chats(
            settings, SettingsLLM(model="demo", limit_tokens_input=3000)
        ) as container,
        container() as scope,
    ):
        chat = await (await scope.get(ApplicationChatCreate)).run("alice")
        send = await scope.get(ApplicationMessageSend)
        process = await scope.get(ApplicationChatProcess)
        for text in ("x" * 1900, "Follow up"):
            await send.run(DTOMessageIncoming("alice", chat.id, text))
            assert await process.run()
            await process.run()
        memory = await scope.get(RepositoryMemoryChatBase)
        assert (await memory.get_memory("alice", chat.id)).seq_summarized == 2


@pytest.mark.usefixtures("database")
async def test_retry_limit_and_manual_recovery() -> None:
    from src.applications.chats import (
        ApplicationChatCreate,
        ApplicationMessageSend,
        ApplicationReplyRetry,
        DTOMessageIncoming,
    )
    from src.ioc.settings import SettingsChats
    from src.main import create_application_chats
    from src.repositories.chats.base.repository import RepositoryChatsBase

    async with (
        create_application_chats(SettingsChats(debounce_seconds=0)) as app,
        app() as scope,
    ):
        chats = await scope.get(RepositoryChatsBase)
        jobs = await scope.get(RepositoryJobsChatBase)
        chat = await (await scope.get(ApplicationChatCreate)).run("alice")
        await (await scope.get(ApplicationMessageSend)).run(
            DTOMessageIncoming("alice", chat.id, "question")
        )
        for _ in range(3):
            job = await jobs.claim_job()
            assert job is not None
            await jobs.release_job(job, is_failed=True)
            async with (await app.get(AsyncEngine)).begin() as db:
                await db.execute(
                    update(JobChat)
                    .where(
                        JobChat.id_chat == chat.id,
                        JobChat.type_job == TypeJobChat.GENERATE_REPLY,
                        JobChat.status == StatusJobChat.PENDING,
                    )
                    .values(datetime_scheduled=func.now())
                )
        assert await jobs.claim_job() is None
        failed = await chats.get_chat("alice", chat.id)
        assert failed and failed.status == "failed"
        assert await (await scope.get(ApplicationReplyRetry)).run(("alice", chat.id))
        assert await jobs.claim_job()


@pytest.mark.usefixtures("database")
async def test_invalid_summary_stops_retrying_without_losing_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.applications.chats import (
        ApplicationChatCreate,
        ApplicationChatProcess,
        ApplicationMessageGetList,
        ApplicationMessageSend,
        DTOMessageIncoming,
    )
    from src.ioc.settings import SettingsChats, SettingsLLM
    from src.main import create_application_chats
    from src.repositories.llm.base.dtos import DTORequestLLM, DTOResponseLLM
    from src.repositories.llm.online.demo import RepositoryLLMDemo
    from src.repositories.memory_chat.base.repository import RepositoryMemoryChatBase

    async def generate_invalid_response(
        self: RepositoryLLMDemo, request: DTORequestLLM
    ) -> DTOResponseLLM:
        return DTOResponseLLM("bad json", request.model, "stop", None, None, None)

    monkeypatch.setattr(RepositoryLLMDemo, "generate", generate_invalid_response)
    settings = SettingsChats(debounce_seconds=0)
    async with (
        create_application_chats(
            settings, SettingsLLM(model="demo", limit_tokens_input=3000)
        ) as container,
        container() as scope,
    ):
        chat = await (await scope.get(ApplicationChatCreate)).run("alice")
        send = await scope.get(ApplicationMessageSend)
        process = await scope.get(ApplicationChatProcess)
        for text in ("x" * 800, "y" * 800):
            await send.run(DTOMessageIncoming("alice", chat.id, text))
            assert await process.run()
        for _ in range(3):
            assert await process.run()
            async with (await container.get(AsyncEngine)).begin() as db:
                await db.execute(
                    update(JobChat)
                    .where(
                        JobChat.id_chat == chat.id,
                        JobChat.type_job == TypeJobChat.SUMMARIZE_CHAT,
                        JobChat.status == StatusJobChat.PENDING,
                    )
                    .values(datetime_scheduled=func.now())
                )
        assert not await process.run()
        memory = await scope.get(RepositoryMemoryChatBase)
        assert (await memory.get_memory("alice", chat.id)).version == 0
        assert (
            len(
                await (await scope.get(ApplicationMessageGetList)).run(
                    ("alice", chat.id)
                )
            )
            == 4
        )


@pytest.mark.usefixtures("database")
async def test_batch_uses_max_wait_and_does_not_extend_on_retry() -> None:
    from src.applications.chats import (
        ApplicationChatCreate,
        ApplicationMessageSend,
        DTOMessageIncoming,
    )
    from src.domains.chats.exceptions import ExceptionChatConflict
    from src.ioc.settings import SettingsChats
    from src.main import create_application_chats

    settings = SettingsChats(debounce_seconds=60, timeout_batch_seconds=120)
    async with create_application_chats(settings) as app, app() as scope:
        jobs = await scope.get(RepositoryJobsChatBase)
        chat = await (await scope.get(ApplicationChatCreate)).run("alice")
        send = await scope.get(ApplicationMessageSend)
        data = DTOMessageIncoming("alice", chat.id, "start", "m1")
        first = await send.run(data)
        assert not await jobs.claim_job()
        async with (await app.get(AsyncEngine)).begin() as db:
            await db.execute(
                update(ModelChat)
                .where(ModelChat.id == chat.id)
                .values(datetime_pending_from=func.now() - timedelta(seconds=121))
            )
        assert (await send.run(data)).id == first.id
        assert not await jobs.claim_job()
        with pytest.raises(ExceptionChatConflict):
            await send.run(DTOMessageIncoming("alice", chat.id, "changed", "m1"))
        await send.run(DTOMessageIncoming("alice", chat.id, "more", "m2"))
        job = await jobs.claim_job()
        assert job and job.chat.version == 2


def test_live_mode_requires_custom_access_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ioc.settings import SettingsChats

    settings = SettingsChats(is_demo=False)

    with pytest.raises(ValueError):
        settings.get_keys_api()
    monkeypatch.setenv("DESK_API_KEYS", '{"alice":"local-demo"}')
    with pytest.raises(ValueError):
        settings.get_keys_api()


@pytest.mark.parametrize("is_summary_prioritized", [False, True])
@pytest.mark.usefixtures("database")
async def test_compaction_priority_when_new_message_arrives(
    is_summary_prioritized: bool,
) -> None:
    from src.applications.chats import (
        ApplicationChatCreate,
        ApplicationMessageSend,
        DTOMessageIncoming,
    )
    from src.ioc.settings import SettingsChats
    from src.main import create_application_chats
    from src.repositories.messages_chat.base.repository import (
        RepositoryMessagesChatBase,
    )

    async with (
        create_application_chats(SettingsChats(debounce_seconds=0)) as app,
        app() as scope,
    ):
        jobs = await scope.get(RepositoryJobsChatBase)
        messages = await scope.get(RepositoryMessagesChatBase)
        chat = await (await scope.get(ApplicationChatCreate)).run("alice")
        send = await scope.get(ApplicationMessageSend)
        await send.run(DTOMessageIncoming("alice", chat.id, "question"))
        job = await jobs.claim_job()
        assert job is not None
        await messages.add_reply(
            "alice",
            chat.id,
            job.chat.version,
            job.id_lease,
            "answer",
            1,
            True,
            is_summary_prioritized=is_summary_prioritized,
        )
        await send.run(DTOMessageIncoming("alice", chat.id, "next"))
        next_job = await jobs.claim_job()
        assert next_job and next_job.type_job is (
            TypeJobChat.SUMMARIZE_CHAT
            if is_summary_prioritized
            else TypeJobChat.GENERATE_REPLY
        )


@pytest.mark.usefixtures("database")
async def test_message_insert_rollback_and_concurrent_claim() -> None:
    from sqlalchemy.exc import IntegrityError

    from src.ioc.settings import SettingsChats
    from src.main import create_application_chats
    from src.repositories.chats.base.repository import RepositoryChatsBase
    from src.repositories.messages_chat.base.repository import (
        RepositoryMessagesChatBase,
    )

    async with create_application_chats(SettingsChats()) as container:
        engine = await container.get(AsyncEngine)
        chats = await container.get(RepositoryChatsBase)
        jobs = await container.get(RepositoryJobsChatBase)
        messages = await container.get(RepositoryMessagesChatBase)
        chat = await chats.create_chat("alice", "Atomic writes")
        # A failed insert must also roll back the new version and the queued reply.
        with pytest.raises(IntegrityError):
            await messages.add_message(
                "alice", chat.id, 0, "question", -1, "id-1", 0, 10
            )
        assert await chats.get_chat("alice", chat.id) == chat
        assert await jobs.claim_job() is None

        first = await messages.add_message(
            "alice", chat.id, 0, "question", 1, "id-1", 0, 10
        )
        assert first and first.seq == 1
        second = await messages.add_message("alice", chat.id, 1, "more", 1, None, 0, 10)
        assert second and second.seq == 2
        assert await messages.get_messages(
            "alice", chat.id, after=0, through=2, limit=1, is_recent=True
        ) == [second]
        assert (
            await messages.get_messages("bob", chat.id, after=0, through=2, limit=10)
            == []
        )
        claims = await asyncio.gather(jobs.claim_job(), jobs.claim_job())
        assert sum(job is not None for job in claims) == 1
        assert engine.dialect.is_async


async def test_schema_models_and_column_descriptions(
    database: SettingsPostgres,
) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.utils.postgres.database import Base, get_session_db

    tables_expected = {
        "chats": {"id_user", "datetime_pending_from", "seq_answered", "version"},
        "jobs_chat": {
            "id_chat",
            "is_summary_prioritized",
            "type_job",
            "status",
            "id_lease",
            "version_chat",
            "datetime_scheduled",
        },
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
