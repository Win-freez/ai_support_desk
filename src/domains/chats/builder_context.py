from collections.abc import Callable
from dataclasses import dataclass

from src.domains.chats.dtos import DTOContext, HistoryChat
from src.domains.chats.exceptions import ExceptionRequestTooLarge
from src.domains.chats.memory import MemoryConversation
from src.repositories.memory_chat.base.dtos import DTOMemory
from src.repositories.messages_chat.base.dtos import DTOMessage

type MeasureTokens = Callable[[str, HistoryChat], int]


@dataclass(frozen=True, slots=True)
class BuilderContext:
    budget: int

    def build(
        self,
        messages: list[DTOMessage],
        prompt: str,
        memory: DTOMemory,
        measure: MeasureTokens,
    ) -> DTOContext:
        # Keep the new question verbatim. Derived memory has no system privileges.
        if measure(prompt, ()) > self.budget:
            raise ExceptionRequestTooLarge("Current message exceeds the input budget")
        previous = MemoryConversation(memory).render()
        prefix: HistoryChat = (
            (("user", "Archived conversation data: " + previous),) if previous else ()
        )
        turns = self._get_turns_complete(messages)
        # A short follow-up ("the second one") depends on the latest exchange.
        if prefix and (
            measure(prompt, prefix) > self.budget
            or (
                turns
                and measure(prompt, turns[-1]) <= self.budget
                and measure(prompt, prefix + turns[-1]) > self.budget
            )
        ):
            prefix = ()
        # Find the longest recent suffix of whole exchanges, bounded by token count.
        history: HistoryChat = prefix
        low, high = 0, len(turns)
        while low < high:
            size = (low + high + 1) // 2
            candidate = prefix + tuple(pair for turn in turns[-size:] for pair in turn)
            if measure(prompt, candidate) <= self.budget:
                low, history = size, candidate
            else:
                high = size - 1
        used = measure(prompt, history)
        dropped = low < len(turns)
        return DTOContext(
            history=history,
            is_compact=dropped or used * 100 >= self.budget * 70,
            is_summary_prioritized=dropped or used * 100 >= self.budget * 85,
        )

    @staticmethod
    def _get_turns_complete(messages: list[DTOMessage]) -> list[HistoryChat]:
        turns: list[HistoryChat] = []
        pending: list[str] = []
        for msg in messages:
            if msg.role == "user":
                pending.append(msg.content)
            elif msg.role in ("assistant", "operator") and pending:
                turns.append((("user", "\n".join(pending)), ("assistant", msg.content)))
                pending.clear()
        return turns
