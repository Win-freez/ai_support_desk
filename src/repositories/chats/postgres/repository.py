from uuid import UUID, uuid4

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from src.repositories.chats.base.dtos import DTOChat
from src.repositories.chats.base.repository import RepositoryChatsBase
from src.repositories.chats.postgres.models import Chat
from src.repositories.chats.postgres.outbox import OutboxChatPostgres
from src.utils.postgres.database import get_session_db


class RepositoryChatsPostgres(RepositoryChatsBase):
    """Хранит диалоги и планирует ручной повтор ответа."""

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
            return self.extract_dto_chat(chat)

    async def get_chat(self, id_user: str, id_chat: UUID) -> DTOChat | None:
        query = select(Chat).where(Chat.id_user == id_user, Chat.id == id_chat)
        async with get_session_db(self._engine) as session_db:
            chat = await session_db.scalar(query)
            return self.extract_dto_chat(chat) if chat is not None else None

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
                self.extract_dto_chat(chat) for chat in await session_db.scalars(query)
            ]

    async def retry_reply(self, id_user: str, id_chat: UUID) -> bool:
        query = (
            update(Chat)
            .where(
                Chat.id == id_chat,
                Chat.id_user == id_user,
                Chat.error_last.is_not(None),
            )
            .values(datetime_updated=Chat.datetime_updated, error_last=None)
            .returning(Chat.version, func.now())
        )
        async with get_session_db(self._engine) as session:
            row = (await session.execute(query)).one_or_none()
            if row is None:
                return False
            await OutboxChatPostgres.schedule_reply(session, id_chat, row[0], row[1])
            return True

    @staticmethod
    def extract_dto_chat(chat: Chat) -> DTOChat:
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
