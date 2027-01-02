from dataclasses import dataclass

from src.domains.chats.dtos import DTOPolicyChat
from src.domains.chats.enums import StrategyContextChat
from src.repositories.messages_chat.base.dtos import DTOMessage


@dataclass(frozen=True, slots=True)
class PolicyContextChat:
    """Определяет необходимость и приоритет обновления памяти по готовому входу."""

    settings: DTOPolicyChat

    @staticmethod
    def is_reply(message: DTOMessage) -> bool:
        """Ответ модели или оператора завершает обмен в истории и архиве."""
        return message.role in ("assistant", "operator")

    @property
    def limit_memory(self) -> int:
        """Максимальное целое число токенов для сводки вместе с фактами."""
        return int(self.settings.budget * self.settings.ratio_budget_memory)

    def get_strategy(
        self, count_tokens: int, *, has_history_dropped: bool
    ) -> StrategyContextChat:
        """Пропуск истории важнее заполнения оставшейся части контекста."""
        budget = self.settings.budget
        if (
            has_history_dropped
            or count_tokens >= budget * self.settings.threshold_summary_priority
        ):
            return StrategyContextChat.SUMMARIZE_BEFORE_REPLY
        if count_tokens >= budget * self.settings.threshold_summary:
            return StrategyContextChat.SUMMARIZE_AFTER_REPLY
        return StrategyContextChat.CONTINUE
