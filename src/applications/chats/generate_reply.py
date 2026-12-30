from src.applications.chats.send_message import PROMPT_SUPPORT
from src.applications.llm.generate_text import ApplicationTextGenerate
from src.domains.chats.builder_context import BuilderContext
from src.domains.chats.dtos import HistoryChat
from src.domains.chats.service import DomainChats
from src.repositories.chats.base.dtos import DTOJob
from src.repositories.llm.base.dtos import DTOMessageLLM
from src.repositories.memory_chat.base.repository import RepositoryMemoryChatBase
from src.repositories.messages_chat.base.dtos import DTOMessage
from src.utils.fastapi.application import Application


class ApplicationReplyGenerate(Application[DTOJob, DTOMessage | None]):
    def __init__(
        self,
        service: DomainChats,
        memory: RepositoryMemoryChatBase,
        generate: ApplicationTextGenerate,
    ) -> None:
        self._service = service
        self._memory = memory
        self._generate = generate
        self._builder = BuilderContext(service.policy.budget)

    @staticmethod
    def _build_history_llm(history: HistoryChat) -> tuple[DTOMessageLLM, ...]:
        return tuple(DTOMessageLLM(role, text) for role, text in history)

    def _measure(self, prompt: str, history: HistoryChat) -> int:
        return self._generate.count_tokens(
            prompt,
            prompt_system=PROMPT_SUPPORT,
            history=self._build_history_llm(history),
        )

    async def run(self, job: DTOJob) -> DTOMessage | None:
        chat = job.chat
        messages_pending = await self._service.get_messages_pending(chat)
        prompt = "\n".join(m.content for m in messages_pending)
        memory = await self._memory.get_memory(chat.id_user, chat.id)
        messages_recent = await self._service.messages.get_messages(
            chat.id_user,
            chat.id,
            after=memory.seq_summarized,
            through=chat.seq_answered,
            limit=self._service.policy.limit_history,
            is_recent=True,
        )
        is_truncated = bool(
            messages_recent and messages_recent[0].seq > memory.seq_summarized + 1
        )
        if is_truncated:
            # The first exchange may have been cut by the database page boundary.
            end_first = next(
                (i for i, m in enumerate(messages_recent) if m.role == "assistant"),
                len(messages_recent),
            )
            messages_recent = messages_recent[end_first + 1 :]
        context = self._builder.build(messages_recent, prompt, memory, self._measure)
        answer = await self._generate.run(
            prompt,
            prompt_system=PROMPT_SUPPORT,
            history=self._build_history_llm(context.history),
        )
        return await self._service.messages.add_reply(
            chat.id_user,
            chat.id,
            chat.version,
            job.id_lease,
            answer.content,
            answer.tokens_completion
            if answer.tokens_completion is not None
            else self._generate.count_tokens(answer.content),
            is_summary=is_truncated or context.is_compact,
            is_summary_prioritized=is_truncated or context.is_summary_prioritized,
        )
