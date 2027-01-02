from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID


@dataclass(frozen=True, slots=True)
class DTOSummarySchedule:
    """Запрос на постановку сводки в одной транзакции с ответом."""

    is_prioritized: bool


@dataclass(frozen=True, slots=True)
class DTOMessage:
    id: UUID
    id_chat: UUID
    seq: int
    role: Literal["user", "assistant", "operator", "tool"]
    content: str
    count_tokens: int
    id_message_external: str | None
    datetime_created: datetime
