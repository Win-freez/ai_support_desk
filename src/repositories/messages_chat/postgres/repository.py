from datetime import timedelta
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import Table, exists, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.repositories.messages_chat.base.dtos import DTOMessage, DTOSummarySchedule
from src.repositories.messages_chat.base.repository import RepositoryMessagesChatBase
from src.repositories.messages_chat.postgres.models import MessageChat
from src.repositories.messages_chat.postgres.queue import QueueMessagesChat
from src.utils.postgres.database import get_session_db


class RepositoryMessagesChatPostgres(RepositoryMessagesChatBase):
    def __init__(
        self, engine: AsyncEngine, table_chats: Table, queue: QueueMessagesChat
    ) -> None:
        self._queue = queue
        self._table_chats = table_chats
        self._engine = engine

    async def get_messages(
        self,
        id_user: str,
        id_chat: UUID,
        *,
        after: int,
        through: int,
        limit: int,
        is_recent: bool = False,
    ) -> list[DTOMessage]:
        seq = MessageChat.seq
        query = (
            select(MessageChat)
            .join(self._table_chats, self._table_chats.c.id == MessageChat.id_chat)
            .where(
                self._table_chats.c.id_user == id_user,
                self._table_chats.c.id == id_chat,
                seq > after,
                seq <= through,
            )
            .order_by(seq.desc() if is_recent else seq.asc())
            .limit(limit)
        )
        async with get_session_db(self._engine) as session_db:
            messages = [
                self._extract_dto_message(row)
                for row in await session_db.scalars(query)
            ]
            return messages[::-1] if is_recent else messages

    async def get_message_external(
        self, id_user: str, id_chat: UUID, id_message_external: str
    ) -> DTOMessage | None:
        query = (
            select(MessageChat)
            .join(self._table_chats, self._table_chats.c.id == MessageChat.id_chat)
            .where(
                self._table_chats.c.id_user == id_user,
                self._table_chats.c.id == id_chat,
                MessageChat.id_message_external == id_message_external,
            )
        )
        async with get_session_db(self._engine) as session_db:
            row = await session_db.scalar(query)
            return self._extract_dto_message(row) if row is not None else None

    async def add_message(
        self,
        id_user: str,
        id_chat: UUID,
        version: int,
        content: str,
        tokens: int,
        id_message_external: str | None,
        debounce: float,
        timeout_batch: float,
    ) -> DTOMessage | None:
        now = func.now()
        datetime_pending_from = func.coalesce(
            self._table_chats.c.datetime_pending_from, now
        )
        query = (
            update(self._table_chats)
            .where(
                self._table_chats.c.id_user == id_user,
                self._table_chats.c.id == id_chat,
                self._table_chats.c.version == version,
            )
            .values(
                version=self._table_chats.c.version + 1,
                datetime_updated=now,
                datetime_pending_from=datetime_pending_from,
                error_last=None,
            )
            .returning(
                self._table_chats.c.version,
                func.least(
                    now + timedelta(seconds=debounce),
                    self._table_chats.c.datetime_pending_from
                    + timedelta(seconds=timeout_batch),
                ),
            )
        )
        if id_message_external is not None:
            query = query.where(
                ~exists().where(
                    MessageChat.id_chat == id_chat,
                    MessageChat.id_message_external == id_message_external,
                )
            )
        async with get_session_db(self._engine) as session_db:
            row = (await session_db.execute(query)).one_or_none()
            if row is None:
                return None
            seq, scheduled = row
            message = await self._insert(
                session_db, id_chat, seq, "user", content, tokens, id_message_external
            )
            await self._queue.schedule_reply(session_db, id_chat, seq, scheduled)
            return message

    async def add_reply(
        self,
        id_user: str,
        id_chat: UUID,
        version: int,
        id_lease: UUID,
        content: str,
        tokens: int,
        *,
        summary: DTOSummarySchedule | None = None,
    ) -> DTOMessage | None:
        chat = self._table_chats
        # Единый порядок блокировок для всех команд: сначала чат, затем задание.
        current = (
            select(chat.c.id)
            .where(
                chat.c.id_user == id_user,
                chat.c.id == id_chat,
                chat.c.version == version,
                chat.c.version > chat.c.seq_answered,
            )
            .with_for_update()
        )
        async with get_session_db(self._engine) as session_db:
            if await session_db.scalar(current) is None:
                return None
            if not await self._queue.complete_reply(
                session_db,
                id_chat,
                id_lease,
                version,
            ):
                return None
            seq = version + 1
            if summary is not None:
                await self._queue.schedule_summary(
                    session_db, id_chat, seq, is_prioritized=summary.is_prioritized
                )
            await session_db.execute(
                update(chat)
                .where(chat.c.id == id_chat)
                .values(
                    version=seq,
                    seq_answered=seq,
                    datetime_updated=func.now(),
                    datetime_pending_from=None,
                    error_last=None,
                )
            )
            return await self._insert(
                session_db, id_chat, seq, "assistant", content, tokens, None
            )

    @classmethod
    async def _insert(
        cls,
        session_db: AsyncSession,
        id_chat: UUID,
        seq: int,
        role: Literal["user", "assistant"],
        content: str,
        tokens: int,
        id_message_external: str | None,
    ) -> DTOMessage:
        query = (
            insert(MessageChat)
            .values(
                id=uuid4(),
                id_chat=id_chat,
                seq=seq,
                role=role,
                content=content,
                count_tokens=tokens,
                id_message_external=id_message_external,
            )
            .returning(MessageChat)
        )
        message = (await session_db.scalars(query)).one()
        return cls._extract_dto_message(message)

    @staticmethod
    def _extract_dto_message(message: MessageChat) -> DTOMessage:
        return DTOMessage(
            id=message.id,
            id_chat=message.id_chat,
            seq=message.seq,
            role=message.role,
            content=message.content,
            count_tokens=message.count_tokens,
            id_message_external=message.id_message_external,
            datetime_created=message.datetime_created,
        )
