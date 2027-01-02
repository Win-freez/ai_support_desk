from abc import ABC, abstractmethod
from uuid import UUID

from src.repositories.messages_chat.base.dtos import DTOMessage, DTOSummarySchedule


class RepositoryMessagesChatBase(ABC):
    @abstractmethod
    async def get_messages(
        self,
        id_user: str,
        id_chat: UUID,
        *,
        after: int,
        through: int,
        limit: int,
        is_recent: bool = False,
    ) -> list[DTOMessage]: ...

    @abstractmethod
    async def get_message_external(
        self, id_user: str, id_chat: UUID, id_message_external: str
    ) -> DTOMessage | None: ...

    @abstractmethod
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
    ) -> DTOMessage | None: ...

    @abstractmethod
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
    ) -> DTOMessage | None: ...
