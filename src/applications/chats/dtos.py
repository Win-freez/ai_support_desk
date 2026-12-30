from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class DTOMessageIncoming:
    id_user: str
    id_chat: UUID
    content: str
    id_message_external: str | None = None
