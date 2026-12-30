from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.repositories.chats.base.enums import StatusJobChat, TypeJobChat
from src.repositories.chats.postgres.models import JobChat


class OutboxChatPostgres:
    """Очередь jobs_chat одновременно служит транзакционным outbox.

    Вызывающая операция уже заблокировала строку чата. Все изменения, включая
    сигнал PostgreSQL, фиксируются вместе с репликой. Воркер читает саму таблицу.
    """

    CHANNEL = "desk_jobs_chat"

    @classmethod
    async def notify_workers(cls, session: AsyncSession) -> None:
        await session.execute(select(func.pg_notify(cls.CHANNEL, "")))

    @classmethod
    async def schedule_reply(
        cls, session: AsyncSession, id_chat: UUID, version: int, scheduled: datetime
    ) -> None:
        await cls._schedule(
            session, id_chat, version, TypeJobChat.GENERATE_REPLY, scheduled
        )

    @classmethod
    async def complete_reply(
        cls,
        session: AsyncSession,
        id_chat: UUID,
        id_lease: UUID,
        version: int,
        is_summary: bool,
        is_summary_prioritized: bool,
    ) -> bool:
        """Завершить именно свою попытку и при необходимости поставить сводку."""
        query = (
            update(JobChat)
            .where(
                JobChat.id_chat == id_chat,
                JobChat.type_job == TypeJobChat.GENERATE_REPLY,
                JobChat.status == StatusJobChat.PROCESSING,
                JobChat.id_lease == id_lease,
                JobChat.version_chat == version,
                JobChat.datetime_lease_until > func.now(),
            )
            .values(
                status=StatusJobChat.COMPLETED,
                datetime_finished=func.now(),
                id_lease=None,
                datetime_lease_until=None,
            )
            .returning(JobChat.id)
        )
        if await session.scalar(query) is None:
            return False
        if is_summary:
            now = (await session.execute(select(func.now()))).scalar_one()
            await cls._schedule(
                session,
                id_chat,
                version + 1,
                TypeJobChat.SUMMARIZE_CHAT,
                now,
                is_summary_prioritized,
            )
        return True

    @classmethod
    async def _schedule(
        cls,
        session: AsyncSession,
        id_chat: UUID,
        version: int,
        type_job: TypeJobChat,
        scheduled: datetime,
        is_summary_prioritized: bool = False,
    ) -> None:
        """Объединить ожидающие задания. Выполняемая попытка сохраняет свою версию."""
        job = await session.scalar(
            select(JobChat)
            .where(
                JobChat.id_chat == id_chat,
                JobChat.type_job == type_job,
                JobChat.status == StatusJobChat.PENDING,
            )
            .with_for_update()
        )
        if job is None:
            session.add(
                JobChat(
                    id=uuid4(),
                    id_chat=id_chat,
                    type_job=type_job,
                    status=StatusJobChat.PENDING,
                    version_chat=version,
                    is_summary_prioritized=is_summary_prioritized,
                    datetime_scheduled=scheduled,
                )
            )
        elif type_job == TypeJobChat.GENERATE_REPLY:
            job.datetime_scheduled = scheduled
            job.version_chat = version
            job.count_failures = 0
        else:
            # Новый ответ не обходит задержку повтора после ошибки суммаризации.
            job.version_chat = version
            job.is_summary_prioritized |= is_summary_prioritized
        await cls.notify_workers(session)
