from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class DTOMessageLLM:
    role: Literal["user", "assistant"]
    content: str

    def __post_init__(self) -> None:
        if self.role not in ("user", "assistant") or not self.content.strip():
            raise ValueError("Invalid history message")


@dataclass(frozen=True, slots=True)
class DTORequestLLM:
    model: str
    prompt: str
    prompt_system: str | None
    limit_tokens_output: int
    temperature: float | None
    top_p: float | None
    history: tuple[DTOMessageLLM, ...] = ()

    @property
    def messages(self) -> tuple[DTOMessageLLM, ...]:
        return (*self.history, DTOMessageLLM("user", self.prompt))


@dataclass(frozen=True, slots=True)
class DTOResponseLLM:
    content: str
    model: str
    reason_finish: str | None
    tokens_prompt: int | None
    tokens_completion: int | None
    tokens_total: int | None
