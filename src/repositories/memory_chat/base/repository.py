from abc import ABC, abstractmethod
from uuid import UUID

from src.repositories.memory_chat.base.dtos import DTOMemory


class RepositoryMemoryChatBase(ABC):
    @abstractmethod
    async def get_memory(self, id_user: str, id_chat: UUID) -> DTOMemory: ...

    @abstractmethod
    async def save_memory(
        self, id_user: str, id_chat: UUID, id_lease: UUID, memory: DTOMemory
    ) -> bool: ...
