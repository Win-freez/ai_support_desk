from uuid import UUID

from src.domains.chats.service import DomainChats
from src.repositories.chats.base.dtos import DTOChat
from src.repositories.messages_chat.base.dtos import DTOMessage
from src.utils.fastapi.application import Application


class ApplicationChatCreate(Application[str, DTOChat]):
    def __init__(self, service: DomainChats) -> None:
        self._service = service

    async def run(self, id_user: str, title: str = "Новый чат") -> DTOChat:
        if (
            not id_user.strip()
            or not title.strip()
            or len(title) > 200
            or "\0" in title
        ):
            raise ValueError("Invalid user or title")
        return await self._service.chats.create_chat(id_user, title.strip())


class ApplicationChatGet(Application[tuple[str, UUID], DTOChat]):
    def __init__(self, service: DomainChats) -> None:
        self._service = service

    async def run(self, owner: tuple[str, UUID]) -> DTOChat:
        return await self._service.get_chat_required(*owner)


class ApplicationChatGetList(Application[str, list[DTOChat]]):
    def __init__(self, service: DomainChats) -> None:
        self._service = service

    async def run(
        self, id_user: str, *, limit: int = 50, offset: int = 0
    ) -> list[DTOChat]:
        if not 1 <= limit <= 100 or offset < 0:
            raise ValueError("Invalid pagination")
        return await self._service.chats.get_chats(id_user, limit, offset)


class ApplicationMessageGetList(Application[tuple[str, UUID], list[DTOMessage]]):
    def __init__(self, service: DomainChats) -> None:
        self._service = service

    async def run(
        self, owner: tuple[str, UUID], *, after: int = 0, limit: int = 100
    ) -> list[DTOMessage]:
        id_user, id_chat = owner
        chat = await self._service.get_chat_required(id_user, id_chat)
        if not 1 <= limit <= 200 or after < 0:
            raise ValueError("Invalid pagination")
        return await self._service.messages.get_messages(
            id_user, id_chat, after=after, through=chat.version, limit=limit
        )


class ApplicationReplyRetry(Application[tuple[str, UUID], bool]):
    def __init__(self, service: DomainChats) -> None:
        self._service = service

    async def run(self, owner: tuple[str, UUID]) -> bool:
        await self._service.get_chat_required(*owner)
        return await self._service.chats.retry_reply(*owner)
