from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from src.repositories.chats.base.enums import TypeJobChat


@dataclass(frozen=True, slots=True)
class DTOChat:
    id: UUID
    id_user: str
    title: str
    version: int
    seq_answered: int
    error_last: str | None
    datetime_created: datetime
    datetime_updated: datetime

    @property
    def status(self) -> str:
        if self.error_last:
            return "failed"
        return "pending" if self.version > self.seq_answered else "ready"


@dataclass(frozen=True, slots=True)
class DTOJob:
    chat: DTOChat
    id_lease: UUID
    id: UUID
    type_job: TypeJobChat
