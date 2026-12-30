from dataclasses import dataclass
from typing import Literal

type HistoryChat = tuple[tuple[Literal["user", "assistant"], str], ...]


@dataclass(frozen=True, slots=True)
class DTOContext:
    history: HistoryChat
    is_compact: bool
    is_summary_prioritized: bool


@dataclass(frozen=True, slots=True)
class DTOPolicyChat:
    budget: int
    debounce_seconds: float
    timeout_batch_seconds: float
    limit_batch: int = 32
    limit_history: int = 128
