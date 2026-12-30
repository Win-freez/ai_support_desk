from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import ColumnElement, and_, case, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.orm import aliased

from src.repositories.chats.base.dtos import DTOJob
from src.repositories.chats.base.enums import StatusJobChat, TypeJobChat
from src.repositories.chats.base.repository import RepositoryJobsChatBase
from src.repositories.chats.postgres.models import Chat, JobChat
from src.repositories.chats.postgres.outbox import OutboxChatPostgres
from src.repositories.chats.postgres.repository import RepositoryChatsPostgres
from src.utils.postgres.database import get_session_db


class RepositoryJobsChatPostgres(RepositoryJobsChatBase):
    """Выдаёт задания из jobs_chat и следит за захватами и повторными попытками."""

    TIMEOUT_LEASE = timedelta(minutes=5)
    LIMIT_FAILURES = 3
    INTERVAL_RESCAN = 5.0

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    @staticmethod
    def _get_eligible() -> ColumnElement[bool]:
        """Обычная сводка ждёт всю серию, включая паузу и повторы ответа."""
        active = aliased(JobChat)
        busy = exists().where(
            active.id_chat == JobChat.id_chat,
            active.status == StatusJobChat.PROCESSING,
        )
        return or_(
            JobChat.status == StatusJobChat.PROCESSING,
            and_(
                JobChat.status == StatusJobChat.PENDING,
                ~busy,
                or_(
                    JobChat.type_job == TypeJobChat.GENERATE_REPLY,
                    JobChat.is_summary_prioritized,
                    Chat.version == Chat.seq_answered,
                    Chat.error_last.is_not(None),
                ),
            ),
        )

    @staticmethod
    def _get_due() -> ColumnElement[datetime]:
        return case(
            (JobChat.status == StatusJobChat.PROCESSING, JobChat.datetime_lease_until),
            else_=JobChat.datetime_scheduled,
        )

    async def get_delay(self) -> float:
        """Срок ближайшего запуска или восстановления. Резервный опрос страхует потерю NOTIFY."""
        query = (
            select(func.min(self._get_due()), func.now())
            .select_from(JobChat)
            .join(Chat, Chat.id == JobChat.id_chat)
            .where(self._get_eligible())
        )
        async with get_session_db(self._engine) as session:
            due, now = (await session.execute(query)).one()
        if due is None:
            return self.INTERVAL_RESCAN
        return min(self.INTERVAL_RESCAN, max(0.05, (due - now).total_seconds()))

    async def claim_job(self) -> DTOJob | None:
        """Заблокировать свободный чат, затем на свежем снимке выбрать его операцию.

        После блокировки снова читаем задания: другой воркер мог получить работу
        между началом запроса и блокировкой строки. Во время генерации блокировок нет.
        """
        due = self._get_due()
        eligible = self._get_eligible()
        query = (
            select(Chat)
            .join(JobChat, Chat.id == JobChat.id_chat)
            .where(eligible, due <= func.now())
            .order_by(due, JobChat.id)
            .limit(1)
            .with_for_update(of=Chat, skip_locked=True)
        )
        async with get_session_db(self._engine) as session:
            chat = await session.scalar(query)
            if chat is None:
                return None
            # Внутри одного чата срочная сводка опережает готовый ответ.
            choose = (
                select(JobChat, func.now())
                .join(Chat, Chat.id == JobChat.id_chat)
                .where(JobChat.id_chat == chat.id, eligible, due <= func.now())
                .order_by(JobChat.is_summary_prioritized.desc(), due, JobChat.id)
                .limit(1)
                .with_for_update(of=JobChat)
            )
            row = (await session.execute(choose)).one_or_none()
            if row is None:
                return None
            job, now = row
            stale = (
                job.type_job == TypeJobChat.GENERATE_REPLY
                and job.version_chat != chat.version
            )
            if job.status == StatusJobChat.PROCESSING or stale:
                # После истечения захвата заново сравниваем приоритеты. За время
                # простоя могли поступить уточнения или новый вопрос к обычной сводке.
                self._finish(
                    job,
                    StatusJobChat.CANCELLED if stale else StatusJobChat.PENDING,
                    now,
                )
                await session.flush()
                row = (await session.execute(choose)).one_or_none()
                if row is None:
                    return None
                job, now = row
            job.status = StatusJobChat.PROCESSING
            job.id_lease = uuid4()
            job.datetime_started = now
            job.datetime_lease_until = now + self.TIMEOUT_LEASE
            job.version_chat = chat.version
            return DTOJob(
                chat=RepositoryChatsPostgres.extract_dto_chat(chat),
                id_lease=job.id_lease,
                id=job.id,
                type_job=job.type_job,
            )

    @staticmethod
    def _finish(job: JobChat, status: StatusJobChat, now: datetime) -> None:
        job.id_lease = None
        job.datetime_lease_until = None
        job.status = status
        if status != StatusJobChat.PENDING:
            job.datetime_finished = now

    async def release_job(
        self,
        job: DTOJob,
        *,
        is_failed: bool = False,
        has_more: bool = False,
        is_cancelled: bool = False,
    ) -> None:
        """Освободить только собственный захват. Сбой старой версии не затрагивает новую."""
        async with get_session_db(self._engine) as session:
            chat = await session.scalar(
                select(Chat)
                .where(
                    Chat.id == job.chat.id,
                    Chat.id_user == job.chat.id_user,
                )
                .with_for_update()
            )
            if chat is None:
                return
            result = (
                await session.execute(
                    select(JobChat, func.now())
                    .where(
                        JobChat.id == job.id,
                        JobChat.id_chat == chat.id,
                        JobChat.id_lease == job.id_lease,
                        JobChat.status == StatusJobChat.PROCESSING,
                    )
                    .with_for_update()
                )
            ).one_or_none()
            if result is None:
                return
            current, now = result
            summary = current.type_job == TypeJobChat.SUMMARIZE_CHAT
            status = StatusJobChat.PENDING
            if not summary and chat.version != job.chat.version:
                status = StatusJobChat.CANCELLED
            elif is_cancelled:
                current.datetime_scheduled = now
            elif is_failed:
                current.count_failures += 1
                current.is_summary_prioritized = False
                if current.count_failures >= self.LIMIT_FAILURES:
                    status = StatusJobChat.FAILED
                    if not summary:
                        chat.error_last = "generation_failed"
                else:
                    delay = 60 if summary else 5 * current.count_failures
                    current.datetime_scheduled = now + timedelta(seconds=delay)
            elif summary:
                if has_more:
                    current.datetime_scheduled = now
                    current.is_summary_prioritized = False
                    current.count_failures = 0
                else:
                    status = StatusJobChat.COMPLETED
            else:
                current.datetime_scheduled = now
            self._finish(current, status, now)
            await OutboxChatPostgres.notify_workers(session)
