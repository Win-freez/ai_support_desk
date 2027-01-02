from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from src.domains.chats.enums import StrategyContextChat

type HistoryChat = tuple[tuple[Literal["user", "assistant"], str], ...]


@dataclass(frozen=True, slots=True)
class DTOContext:
    history: HistoryChat
    strategy: StrategyContextChat
    count_tokens: int
    has_history_dropped: bool


@dataclass(frozen=True, slots=True)
class DTOPolicyChat:
    budget: int
    debounce_seconds: float
    timeout_batch_seconds: float
    threshold_summary: Decimal
    threshold_summary_priority: Decimal
    ratio_budget_memory: Decimal
    limit_history: int
    limit_batch: int = 32
