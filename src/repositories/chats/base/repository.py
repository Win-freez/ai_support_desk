from abc import ABC, abstractmethod
from uuid import UUID

from src.repositories.chats.base.dtos import DTOChat, DTOJob


class RepositoryChatsBase(ABC):
    @abstractmethod
    async def create_chat(self, id_user: str, title: str) -> DTOChat: ...

    @abstractmethod
    async def get_chat(self, id_user: str, id_chat: UUID) -> DTOChat | None: ...

    @abstractmethod
    async def get_chats(
        self, id_user: str, limit: int, offset: int
    ) -> list[DTOChat]: ...

    @abstractmethod
    async def retry_reply(self, id_user: str, id_chat: UUID) -> bool: ...


class RepositoryJobsChatBase(ABC):
    @abstractmethod
    async def claim_job(self) -> DTOJob | None: ...

    @abstractmethod
    async def release_job(
        self,
        job: DTOJob,
        *,
        is_failed: bool = False,
        has_more: bool = False,
        is_cancelled: bool = False,
    ) -> None: ...

    @abstractmethod
    async def get_delay(self) -> float: ...
