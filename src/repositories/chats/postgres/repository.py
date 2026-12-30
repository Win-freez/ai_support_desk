from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import ColumnElement, and_, case, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from src.repositories.chats.base.dtos import DTOChat, DTOJob
from src.repositories.chats.base.repository import RepositoryChatsBase
from src.repositories.chats.postgres.models import Chat
from src.utils.postgres.database import get_session_db


class RepositoryChatsPostgres(RepositoryChatsBase):
    """Хранит диалоги и атомарно распределяет их фоновые задания."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def create_chat(self, id_user: str, title: str) -> DTOChat:
        query = (
            insert(Chat)
            .values(id=uuid4(), id_user=id_user, title=title)
            .returning(Chat)
        )
        async with get_session_db(self._engine) as session_db:
            chat = (await session_db.scalars(query)).one()
            return self._extract_dto_chat(chat)

    async def get_chat(self, id_user: str, id_chat: UUID) -> DTOChat | None:
        query = select(Chat).where(Chat.id_user == id_user, Chat.id == id_chat)
        async with get_session_db(self._engine) as session_db:
            chat = await session_db.scalar(query)
            return self._extract_dto_chat(chat) if chat is not None else None

    async def get_chats(self, id_user: str, limit: int, offset: int) -> list[DTOChat]:
        query = (
            select(Chat)
            .where(Chat.id_user == id_user)
            .order_by(Chat.datetime_updated.desc(), Chat.id)
            .limit(limit)
            .offset(offset)
        )
        async with get_session_db(self._engine) as session_db:
            return [
                self._extract_dto_chat(chat) for chat in await session_db.scalars(query)
            ]

    async def claim_job(self) -> DTOJob | None:
        """Выдать одно задание без ожидания строк, занятых другими обработчиками.

        Захват и возврат версии выполняются атомарно. После выхода из сессии
        блокировка снимается, а право записи остаётся у владельца id_lease.
        """
        now = func.now()
        compact = and_(
            Chat.datetime_summary_due <= now,
            or_(Chat.datetime_reply_due.is_(None), Chat.is_summary_urgent),
        )
        candidate = (
            select(Chat.id, compact.label("compact"))
            .where(
                or_(Chat.datetime_reply_due <= now, compact),
                or_(
                    Chat.datetime_lease_until.is_(None),
                    Chat.datetime_lease_until <= now,
                ),
            )
            .order_by(
                func.coalesce(Chat.datetime_reply_due, Chat.datetime_summary_due),
                Chat.id,
            )
            .limit(1)
            .with_for_update(skip_locked=True)
            .cte("candidate")
        )
        id_lease = uuid4()
        query = (
            update(Chat)
            .values(datetime_updated=Chat.datetime_updated)
            .execution_options(synchronize_session=False)
            .where(Chat.id == candidate.c.id)
            .values(id_lease=id_lease, datetime_lease_until=now + timedelta(minutes=5))
            .returning(Chat, candidate.c.compact)
        )
        async with get_session_db(self._engine) as session_db:
            row = (await session_db.execute(query)).one_or_none()
            if row is None:
                return None
            chat, is_compact = row
            return DTOJob(self._extract_dto_chat(chat), id_lease, bool(is_compact))

    async def release_job(
        self, job: DTOJob, *, is_failed: bool = False, has_more: bool = False
    ) -> None:
        query = (
            update(Chat)
            .values(datetime_updated=Chat.datetime_updated)
            .execution_options(synchronize_session=False)
            .where(
                Chat.id == job.chat.id,
                Chat.id_user == job.chat.id_user,
                Chat.id_lease == job.id_lease,
            )
            .values(id_lease=None, datetime_lease_until=None)
        )
        if job.is_summary:
            summary_next: ColumnElement[datetime] | None = (
                func.now() if has_more else None
            )
            if is_failed:
                summary_next = case(
                    (Chat.count_failures_summary < 2, func.now() + timedelta(minutes=1))
                )
            query = query.values(
                is_summary_urgent=False,
                count_failures_summary=Chat.count_failures_summary + 1
                if is_failed
                else 0,
                datetime_summary_due=summary_next,
            )
        elif is_failed:
            # При новой версии сохраняем срок ответа на последнюю серию реплик.
            current = Chat.version == job.chat.version
            exhausted = Chat.count_failures_reply >= 2
            delay = (Chat.count_failures_reply + 1) * timedelta(seconds=5)
            query = query.values(
                count_failures_reply=case(
                    (current, Chat.count_failures_reply + 1),
                    else_=Chat.count_failures_reply,
                ),
                datetime_reply_due=case(
                    (~current, Chat.datetime_reply_due),
                    (exhausted, None),
                    else_=func.now() + delay,
                ),
                error_last=case(
                    (and_(current, exhausted), "generation_failed"),
                    else_=Chat.error_last,
                ),
            )
        async with get_session_db(self._engine) as session_db:
            await session_db.execute(query)

    async def retry_reply(self, id_user: str, id_chat: UUID) -> bool:
        query = (
            update(Chat)
            .values(datetime_updated=Chat.datetime_updated)
            .execution_options(synchronize_session=False)
            .where(
                Chat.id_user == id_user,
                Chat.id == id_chat,
                Chat.error_last.is_not(None),
            )
            .values(
                datetime_reply_due=func.now(), count_failures_reply=0, error_last=None
            )
            .returning(Chat.id)
        )
        async with get_session_db(self._engine) as session_db:
            return await session_db.scalar(query) is not None

    @staticmethod
    def _extract_dto_chat(chat: Chat) -> DTOChat:
        return DTOChat(
            id=chat.id,
            id_user=chat.id_user,
            title=chat.title,
            version=chat.version,
            seq_answered=chat.seq_answered,
            error_last=chat.error_last,
            datetime_created=chat.datetime_created,
            datetime_updated=chat.datetime_updated,
        )
