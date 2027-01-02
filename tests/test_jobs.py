import asyncio
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import MetaData, Table, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from src.applications.chats import (
    ApplicationChatCreate,
    ApplicationChatGet,
    ApplicationChatProcess,
    ApplicationMessageGetList,
    ApplicationMessageSend,
    DTOMessageIncoming,
)
from src.ioc.container import create_container_configured
from src.ioc.settings import SettingsChats
from src.main import create_application_chats
from src.repositories.chats.base.enums import StatusJobChat, TypeJobChat
from src.repositories.chats.base.repository import RepositoryJobsChatBase
from src.repositories.chats.postgres.models import JobChat
from src.repositories.chats.postgres.outbox import OutboxChatPostgres
from src.repositories.memory_chat.base.repository import RepositoryMemoryChatBase
from src.repositories.messages_chat.base.dtos import DTOSummarySchedule
from src.repositories.messages_chat.base.repository import RepositoryMessagesChatBase
from src.repositories.messages_chat.postgres.models import MessageChat
from src.utils.postgres.database import create_engine_db, get_session_db
from src.utils.postgres.settings import SettingsPostgres
from src.worker import create_worker

pytestmark = pytest.mark.usefixtures("database")


async def test_transactional_outbox_coalesces_new_messages_after_restart() -> None:
    settings = SettingsChats(debounce_seconds=0)
    async with create_application_chats(settings) as app, app() as scope:
        chat = await (await scope.get(ApplicationChatCreate)).run("alice")
        send = await scope.get(ApplicationMessageSend)
        data = DTOMessageIncoming("alice", chat.id, "first", str(uuid4()))
        await send.run(data)
        await send.run(data)
        await send.run(DTOMessageIncoming("alice", chat.id, "second"))

    async with create_application_chats(settings) as app, app() as scope:
        engine = await app.get(AsyncEngine)
        async with get_session_db(engine) as db:
            job = (await db.scalars(select(JobChat))).one()
            assert job.version_chat == 2
            assert job.status is StatusJobChat.PENDING
            assert job.type_job is TypeJobChat.GENERATE_REPLY
        process = await scope.get(ApplicationChatProcess)
        assert await process.run()
        assert not await process.run()
        await (await scope.get(ApplicationMessageSend)).run(
            DTOMessageIncoming("alice", chat.id, "next")
        )
        async with get_session_db(engine) as db:
            rows = list(
                await db.scalars(select(JobChat).order_by(JobChat.version_chat))
            )
            assert [r.status for r in rows] == [
                StatusJobChat.COMPLETED,
                StatusJobChat.PENDING,
            ]
            assert rows[0].id == job.id and rows[0].datetime_finished is not None
            assert rows[1].id != job.id and rows[1].version_chat == 4


async def test_outbox_failure_rolls_back_message_and_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fail_write(*args: object, **kwargs: object) -> None:
        raise RuntimeError("outbox failure")

    async with create_application_chats(SettingsChats()) as app, app() as scope:
        chat = await (await scope.get(ApplicationChatCreate)).run("alice")
        monkeypatch.setattr(OutboxChatPostgres, "schedule_reply", fail_write)
        with pytest.raises(RuntimeError, match="outbox failure"):
            await (await scope.get(ApplicationMessageSend)).run(
                DTOMessageIncoming("alice", chat.id, "question")
            )
        assert (
            await (await scope.get(ApplicationChatGet)).run(("alice", chat.id)) == chat
        )
        assert (
            await (await scope.get(ApplicationMessageGetList)).run(("alice", chat.id))
            == []
        )
        async with (await app.get(AsyncEngine)).connect() as db:
            assert await db.scalar(select(func.count()).select_from(JobChat)) == 0


async def test_reclaimed_lease_fences_old_result_and_release() -> None:
    async with (
        create_application_chats(SettingsChats(debounce_seconds=0)) as app,
        app() as scope,
    ):
        chat = await (await scope.get(ApplicationChatCreate)).run("alice")
        await (await scope.get(ApplicationMessageSend)).run(
            DTOMessageIncoming("alice", chat.id, "first")
        )
        jobs = await app.get(RepositoryJobsChatBase)
        messages = await app.get(RepositoryMessagesChatBase)
        first = await jobs.claim_job()
        assert first
        async with (await app.get(AsyncEngine)).begin() as db:
            await db.execute(
                update(JobChat).values(
                    datetime_lease_until=func.now() - timedelta(seconds=1)
                )
            )
        second = await jobs.claim_job()
        assert second and second.id == first.id and second.id_lease != first.id_lease
        await jobs.release_job(first, is_failed=True)
        assert (
            await messages.add_reply("alice", chat.id, 1, first.id_lease, "stale", 1)
            is None
        )
        assert await jobs.claim_job() is None
        assert await messages.add_reply(
            "alice", chat.id, 1, second.id_lease, "answer", 1
        )
        assert await jobs.claim_job() is None


@pytest.mark.parametrize("is_summary_prioritized", [False, True])
async def test_priority_during_debounce_and_after_expired_summary(
    is_summary_prioritized: bool,
) -> None:
    async with (
        create_application_chats(SettingsChats(debounce_seconds=0)) as app,
        app() as scope,
    ):
        chat = await (await scope.get(ApplicationChatCreate)).run("alice")
        jobs = await app.get(RepositoryJobsChatBase)
        messages = await app.get(RepositoryMessagesChatBase)
        await messages.add_message("alice", chat.id, 0, "first", 1, None, 0, 10)
        reply = await jobs.claim_job()
        assert reply
        assert await messages.add_reply(
            "alice",
            chat.id,
            1,
            reply.id_lease,
            "answer",
            1,
            summary=DTOSummarySchedule(is_prioritized=is_summary_prioritized),
        )
        summary = await jobs.claim_job()
        assert summary and summary.type_job == TypeJobChat.SUMMARIZE_CHAT
        await messages.add_message("alice", chat.id, 2, "next", 1, None, 60, 90)
        assert await jobs.claim_job() is None
        async with (await app.get(AsyncEngine)).begin() as db:
            await db.execute(
                update(JobChat)
                .where(JobChat.id == summary.id)
                .values(datetime_lease_until=func.now() - timedelta(seconds=1))
            )
        job = await jobs.claim_job()
        if is_summary_prioritized:
            assert job and job.id == summary.id and job.id_lease != summary.id_lease
            await jobs.release_job(job)
            assert await jobs.claim_job() is None
        else:
            assert job is None
        async with (await app.get(AsyncEngine)).begin() as db:
            await db.execute(
                update(JobChat)
                .where(JobChat.type_job == TypeJobChat.GENERATE_REPLY)
                .values(datetime_scheduled=func.now())
            )
        job = await jobs.claim_job()
        assert job and job.type_job == TypeJobChat.GENERATE_REPLY


async def test_migration_preserves_existing_schedules(
    database: SettingsPostgres,
) -> None:
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    await asyncio.to_thread(command.downgrade, config, "0001")
    id_chat = uuid4()
    async with create_engine_db(database) as engine:
        async with engine.begin() as conn:
            old = await conn.run_sync(
                lambda db: Table("chats", MetaData(), autoload_with=db)
            )
            await conn.execute(
                insert(old).values(
                    id=id_chat,
                    id_user="alice",
                    title="old",
                    version=9,
                    seq_answered=8,
                    datetime_reply_due=func.now(),
                    datetime_summary_due=func.now(),
                    is_summary_urgent=True,
                    count_failures_reply=1,
                    count_failures_summary=2,
                )
            )
    await asyncio.to_thread(command.upgrade, config, "head")
    async with create_engine_db(database) as engine, get_session_db(engine) as db:
        rows = list(
            await db.scalars(
                select(JobChat)
                .where(JobChat.id_chat == id_chat)
                .order_by(JobChat.type_job)
            )
        )
        assert [
            (row.type_job, row.count_failures, row.is_summary_prioritized)
            for row in rows
        ] == [
            (TypeJobChat.GENERATE_REPLY, 1, False),
            (TypeJobChat.SUMMARIZE_CHAT, 2, True),
        ]
        assert all(
            row.version_chat == 9 and row.status is StatusJobChat.PENDING
            for row in rows
        )


async def test_reply_and_summary_job_commit_together() -> None:
    from sqlalchemy.exc import IntegrityError

    async with (
        create_application_chats(SettingsChats(debounce_seconds=0)) as app,
        app() as scope,
    ):
        chat = await (await scope.get(ApplicationChatCreate)).run("alice")
        send = await scope.get(ApplicationMessageSend)
        await send.run(DTOMessageIncoming("alice", chat.id, "text"))
        jobs = await app.get(RepositoryJobsChatBase)
        messages = await app.get(RepositoryMessagesChatBase)
        job = await jobs.claim_job()
        assert job is not None
        with pytest.raises(IntegrityError):
            await messages.add_reply(
                "alice",
                chat.id,
                1,
                job.id_lease,
                "invalid",
                -1,
                summary=DTOSummarySchedule(is_prioritized=True),
            )
        engine = await app.get(AsyncEngine)
        async with get_session_db(engine) as db:
            unchanged = (await db.scalars(select(JobChat))).one()
            assert unchanged.status is StatusJobChat.PROCESSING
            assert unchanged.id_lease == job.id_lease
        assert await messages.add_reply(
            "alice",
            chat.id,
            1,
            job.id_lease,
            "ok",
            1,
            summary=DTOSummarySchedule(is_prioritized=True),
        )
        async with get_session_db(engine) as db:
            reply, summary = list(
                await db.scalars(select(JobChat).order_by(JobChat.version_chat))
            )
            assert reply.id == job.id and reply.status is StatusJobChat.COMPLETED
            assert (
                summary.type_job is TypeJobChat.SUMMARIZE_CHAT
                and summary.is_summary_prioritized
            )
            assert summary.version_chat == 2 and summary.status is StatusJobChat.PENDING


async def test_idle_worker_polls_and_observes_debounce(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DESK_POLL_INTERVAL_SECONDS", "0.05")
    settings = SettingsChats(debounce_seconds=0.15, workers=1)
    async with (
        create_worker(create_container_configured(settings)),
        create_application_chats(settings) as app,
        app() as scope,
    ):
        chat = await (await scope.get(ApplicationChatCreate)).run("alice")
        send = await scope.get(ApplicationMessageSend)
        get = await scope.get(ApplicationChatGet)
        await send.run(DTOMessageIncoming("alice", chat.id, "question"))
        async with asyncio.timeout(3):
            while (await get.run(("alice", chat.id))).status != "ready":
                await asyncio.sleep(0.05)
        async with get_session_db(await app.get(AsyncEngine)) as session:
            job = (await session.scalars(select(JobChat))).one()
            assert job.status is StatusJobChat.COMPLETED
            assert (
                job.datetime_started and job.datetime_started >= job.datetime_scheduled
            )


async def test_worker_drains_ready_jobs_before_waiting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Пауза длиннее таймаута теста выявит ожидание перед первым или вторым заданием.
    monkeypatch.setenv("DESK_POLL_INTERVAL_SECONDS", "60")
    settings = SettingsChats(debounce_seconds=0, workers=1)
    async with create_application_chats(settings) as app, app() as scope:
        create = await scope.get(ApplicationChatCreate)
        send = await scope.get(ApplicationMessageSend)
        for text in ("first", "second"):
            chat = await create.run("alice")
            await send.run(DTOMessageIncoming("alice", chat.id, text))

        engine = await app.get(AsyncEngine)
        completed = select(func.count()).where(
            JobChat.status == StatusJobChat.COMPLETED
        )
        async with (
            asyncio.timeout(3),
            create_worker(create_container_configured(settings)),
        ):
            while True:
                async with get_session_db(engine) as session:
                    if await session.scalar(completed) == 2:
                        break
                await asyncio.sleep(0.05)


@pytest.mark.parametrize("has_operator_replies", [False, True])
async def test_short_history_page_prioritizes_summary_and_keeps_latest_exchange(
    monkeypatch: pytest.MonkeyPatch,
    has_operator_replies: bool,
) -> None:
    monkeypatch.setenv("DESK_HISTORY_LIMIT", "2")
    async with (
        create_application_chats(SettingsChats(debounce_seconds=0)) as app,
        app() as scope,
    ):
        chat = await (await scope.get(ApplicationChatCreate)).run("alice")
        send = await scope.get(ApplicationMessageSend)
        process = await scope.get(ApplicationChatProcess)
        memory = await scope.get(RepositoryMemoryChatBase)
        history = await scope.get(ApplicationMessageGetList)
        for text in ("first", "second", "third"):
            await send.run(DTOMessageIncoming("alice", chat.id, text))
            assert await process.run()
        if has_operator_replies:
            # В HTTP пока нет отправки от оператора. Воспроизводим сохранённую историю.
            async with get_session_db(await app.get(AsyncEngine)) as session:
                await session.execute(
                    update(MessageChat)
                    .where(MessageChat.id_chat == chat.id, MessageChat.seq.in_([2, 4]))
                    .values(role="operator")
                )
        assert (await memory.get_memory("alice", chat.id)).seq_summarized == 0
        await send.run(DTOMessageIncoming("alice", chat.id, "fourth"))
        assert await process.run()
        assert (await memory.get_memory("alice", chat.id)).seq_summarized == 2
        assert len(await history.run(("alice", chat.id))) == 7
        assert await process.run()
        assert len(await history.run(("alice", chat.id))) == 8


async def test_memory_limit_blocks_oversized_snapshot_without_losing_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DESK_SUMMARY_THRESHOLD", "0.01")
    monkeypatch.setenv("DESK_MEMORY_BUDGET_RATIO", "0.001")
    async with (
        create_application_chats(SettingsChats(debounce_seconds=0)) as app,
        app() as scope,
    ):
        chat = await (await scope.get(ApplicationChatCreate)).run("alice")
        send = await scope.get(ApplicationMessageSend)
        process = await scope.get(ApplicationChatProcess)
        memory = await scope.get(RepositoryMemoryChatBase)
        for text in ("first", "next"):
            await send.run(DTOMessageIncoming("alice", chat.id, text))
            assert await process.run()
        assert await process.run()
        assert (await memory.get_memory("alice", chat.id)).seq_summarized == 0
        history = await scope.get(ApplicationMessageGetList)
        assert len(await history.run(("alice", chat.id))) == 4
        async with get_session_db(await app.get(AsyncEngine)) as session:
            summary = (
                await session.scalars(
                    select(JobChat).where(
                        JobChat.type_job == TypeJobChat.SUMMARIZE_CHAT
                    )
                )
            ).one()
            assert summary.count_failures == 1
            assert summary.status is StatusJobChat.PENDING


async def test_new_replies_preserve_summary_retry_time_and_highest_priority() -> None:
    async with (
        create_application_chats(SettingsChats(debounce_seconds=0)) as app,
        app() as scope,
    ):
        chat = await (await scope.get(ApplicationChatCreate)).run("alice")
        send = await scope.get(ApplicationMessageSend)
        jobs = await app.get(RepositoryJobsChatBase)
        messages = await app.get(RepositoryMessagesChatBase)
        engine = await app.get(AsyncEngine)
        await send.run(DTOMessageIncoming("alice", chat.id, "first"))
        reply = await jobs.claim_job()
        assert reply
        await messages.add_reply(
            "alice",
            chat.id,
            1,
            reply.id_lease,
            "answer",
            1,
            summary=DTOSummarySchedule(is_prioritized=False),
        )
        summary = await jobs.claim_job()
        assert summary and summary.type_job is TypeJobChat.SUMMARIZE_CHAT
        await jobs.release_job(summary, is_failed=True)
        async with get_session_db(engine) as db:
            retry = await db.get_one(JobChat, summary.id)
            assert not retry.is_summary_prioritized
            deadline = retry.datetime_scheduled
        for priority in (True, False):
            await send.run(DTOMessageIncoming("alice", chat.id, "more"))
            reply = await jobs.claim_job()
            assert reply and reply.type_job is TypeJobChat.GENERATE_REPLY
            await messages.add_reply(
                "alice",
                chat.id,
                reply.chat.version,
                reply.id_lease,
                "answer",
                1,
                summary=DTOSummarySchedule(is_prioritized=priority),
            )
        async with get_session_db(engine) as db:
            current = await db.get_one(JobChat, summary.id)
            assert current.datetime_scheduled == deadline
            assert current.is_summary_prioritized
            assert current.version_chat == 6 and current.count_failures == 1
        assert await jobs.claim_job() is None
