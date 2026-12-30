from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class LLMRequest:
    model: str
    prompt: str
    system_prompt: str | None
    max_output_tokens: int
    temperature: float | None
    top_p: float | None


@dataclass(frozen=True, slots=True)
class LLMResponse:
    content: str
    model: str
    finish_reason: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
