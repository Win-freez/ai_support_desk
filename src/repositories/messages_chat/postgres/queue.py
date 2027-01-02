from datetime import datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession


class QueueMessagesChat(Protocol):
    """Запись заданий через ту же сессию, которая сохраняет реплику."""

    async def schedule_reply(
        self, session: AsyncSession, id_chat: UUID, version: int, scheduled: datetime
    ) -> None: ...

    async def complete_reply(
        self,
        session: AsyncSession,
        id_chat: UUID,
        id_lease: UUID,
        version: int,
    ) -> bool: ...

    async def schedule_summary(
        self,
        session: AsyncSession,
        id_chat: UUID,
        version: int,
        *,
        is_prioritized: bool,
    ) -> None: ...
