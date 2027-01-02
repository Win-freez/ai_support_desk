from enum import StrEnum

from src.repositories.messages_chat.base.dtos import DTOSummarySchedule


class StrategyContextChat(StrEnum):
    """Что делать с памятью после сохранения текущего ответа."""

    CONTINUE = "continue"
    SUMMARIZE_AFTER_REPLY = "summarize_after_reply"
    # Приоритет перед следующим ответом этого чата.
    SUMMARIZE_BEFORE_REPLY = "summarize_before_reply"

    def get_schedule_summary(self) -> DTOSummarySchedule | None:
        if self is StrategyContextChat.CONTINUE:
            return None
        return DTOSummarySchedule(
            is_prioritized=self is StrategyContextChat.SUMMARIZE_BEFORE_REPLY
        )
