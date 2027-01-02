from collections.abc import Callable
from dataclasses import dataclass

from src.domains.chats.dtos import DTOContext, HistoryChat
from src.domains.chats.exceptions import ExceptionRequestTooLarge
from src.domains.chats.memory import MemoryConversation
from src.domains.chats.policy_context import PolicyContextChat
from src.repositories.memory_chat.base.dtos import DTOMemory
from src.repositories.messages_chat.base.dtos import DTOMessage

type MeasureTokens = Callable[[str, HistoryChat], int]


@dataclass(frozen=True, slots=True)
class BuilderContext:
    policy: PolicyContextChat

    @property
    def limit_messages_recent(self) -> int:
        """Дополнительная запись слева позволяет проверить границу первого обмена."""
        return self.policy.settings.limit_history + 1

    def build(
        self,
        messages: list[DTOMessage],
        prompt: str,
        memory: DTOMemory,
        measure: MeasureTokens,
    ) -> DTOContext:
        budget = self.policy.settings.budget
        if measure(prompt, ()) > budget:
            raise ExceptionRequestTooLarge("Current message exceeds the input budget")
        previous = MemoryConversation(memory).render()
        prefix: HistoryChat = (
            (("user", "Archived conversation data: " + previous),) if previous else ()
        )
        turns, has_page_gap = self._get_turns_complete(messages, memory.seq_summarized)
        # Для короткого уточнения вроде «второй вариант» последний обмен важнее сводки.
        if prefix and (
            measure(prompt, prefix) > budget
            or (
                turns
                and measure(prompt, turns[-1]) <= budget
                and measure(prompt, prefix + turns[-1]) > budget
            )
        ):
            prefix = ()
        # Выбираем самое длинное окончание истории из целых обменов.
        history: HistoryChat = prefix
        low, high = 0, len(turns)
        while low < high:
            size = (low + high + 1) // 2
            candidate = prefix + tuple(pair for turn in turns[-size:] for pair in turn)
            if measure(prompt, candidate) <= budget:
                low, history = size, candidate
            else:
                high = size - 1
        count_tokens = measure(prompt, history)
        has_history_dropped = has_page_gap or low < len(turns)
        return DTOContext(
            history=history,
            strategy=self.policy.get_strategy(
                count_tokens, has_history_dropped=has_history_dropped
            ),
            count_tokens=count_tokens,
            has_history_dropped=has_history_dropped,
        )

    def _get_turns_complete(
        self, messages: list[DTOMessage], seq_summarized: int
    ) -> tuple[list[HistoryChat], bool]:
        """При усечении страницы пропускаем хвост обмена вместе с его ответом."""
        if not messages:
            return [], False
        has_page_gap = (
            len(messages) > self.policy.settings.limit_history
            or messages[0].seq > seq_summarized + 1
        )
        is_partial = has_page_gap
        turns: list[HistoryChat] = []
        pending: list[str] = []
        for message in messages[-self.limit_messages_recent :]:
            if message.role == "user":
                pending.append(message.content)
            elif self.policy.is_reply(message):
                if pending and not is_partial:
                    turns.append(
                        (("user", "\n".join(pending)), ("assistant", message.content))
                    )
                pending.clear()
                is_partial = False
        return turns, has_page_gap
