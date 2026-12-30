from dataclasses import dataclass, field
from typing import Literal

type ApiMode = Literal["chat_completions", "responses"]
type InstructionRole = Literal["system", "developer"]


@dataclass(frozen=True, slots=True)
class OpenAIClientSettings:
    base_url: str
    api_key: str = field(repr=False)
    timeout_seconds: float = 60.0
    max_retries: int = 2
    max_concurrent_requests: int = 10
    instruction_role: InstructionRole = "system"
    api_mode: ApiMode = "chat_completions"

    def __post_init__(self) -> None:
        if not self.base_url.strip():
            raise ValueError("base_url must not be empty")
        if not self.api_key.strip():
            raise ValueError("api_key must not be empty")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if self.max_retries < 0:
            raise ValueError("max_retries must not be negative")
        if self.max_concurrent_requests <= 0:
            raise ValueError("max_concurrent_requests must be positive")
        if self.instruction_role not in ("system", "developer"):
            raise ValueError("instruction_role must be system or developer")
        if self.api_mode not in ("chat_completions", "responses"):
            raise ValueError("api_mode must be chat_completions or responses")

    @property
    def effective_instruction_role(self) -> InstructionRole:
        # Responses sends instructions separately. Estimate them as developer input.
        return "developer" if self.api_mode == "responses" else self.instruction_role
