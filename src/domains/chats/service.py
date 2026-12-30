from uuid import UUID

from src.domains.chats.builder_context import MeasureTokens
from src.domains.chats.dtos import DTOPolicyChat
from src.domains.chats.exceptions import (
    ExceptionChatConflict,
    ExceptionChatNotFound,
    ExceptionRequestTooLarge,
)
from src.repositories.chats.base.dtos import DTOChat
from src.repositories.chats.base.repository import RepositoryChatsBase
from src.repositories.messages_chat.base.dtos import DTOMessage
from src.repositories.messages_chat.base.repository import RepositoryMessagesChatBase


class DomainChats:
    def __init__(
        self,
        chats: RepositoryChatsBase,
        messages: RepositoryMessagesChatBase,
        policy: DTOPolicyChat,
    ) -> None:
        self.chats = chats
        self.messages = messages
        self.policy = policy

    async def get_chat_required(self, id_user: str, id_chat: UUID) -> DTOChat:
        chat = await self.chats.get_chat(id_user, id_chat)
        if not chat:
            raise ExceptionChatNotFound
        return chat

    async def get_messages_pending(self, chat: DTOChat) -> list[DTOMessage]:
        return await self.messages.get_messages(
            chat.id_user,
            chat.id,
            after=chat.seq_answered,
            through=chat.version,
            limit=self.policy.limit_batch,
        )

    async def send_message(
        self,
        id_user: str,
        id_chat: UUID,
        content: str,
        id_message_external: str | None,
        measure: MeasureTokens,
    ) -> DTOMessage:
        if not content.strip() or "\0" in content:
            raise ValueError("Empty or invalid message")
        if id_message_external is not None and (
            not id_message_external.strip()
            or len(id_message_external) > 128
            or "\0" in id_message_external
        ):
            raise ValueError("Invalid external id")
        for _ in range(8):
            chat = await self.get_chat_required(id_user, id_chat)
            if id_message_external is not None:
                existing = await self.messages.get_message_external(
                    id_user, id_chat, id_message_external
                )
                if existing:
                    if existing.content != content:
                        raise ExceptionChatConflict(
                            "Message ID already used for different content"
                        )
                    return existing
            pending = await self.get_messages_pending(chat)
            if len(pending) >= self.policy.limit_batch:
                raise ExceptionChatConflict("Wait until the current batch is answered")
            if (
                measure("\n".join([m.content for m in pending] + [content]), ())
                > self.policy.budget
            ):
                raise ExceptionRequestTooLarge("Message batch exceeds the input budget")
            saved = await self.messages.add_message(
                id_user,
                id_chat,
                chat.version,
                content,
                measure(content, ()),
                id_message_external,
                self.policy.debounce_seconds,
                self.policy.timeout_batch_seconds,
            )
            if saved:
                return saved
        raise ExceptionChatConflict("Chat updated concurrently, retry")
