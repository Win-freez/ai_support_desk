from dataclasses import dataclass, field
from typing import Literal

type ModeAPI = Literal["chat_completions", "responses"]
type RoleInstruction = Literal["system", "developer"]


@dataclass(frozen=True, slots=True)
class SettingsClientOpenAI:
    url_base: str
    key_api: str = field(repr=False)
    timeout_seconds: float = 60.0
    limit_retries: int = 2
    limit_requests_concurrent: int = 10
    role_instruction: RoleInstruction = "system"
    mode_api: ModeAPI = "chat_completions"

    def __post_init__(self) -> None:
        if not self.url_base.strip():
            raise ValueError("url_base must not be empty")
        if not self.key_api.strip():
            raise ValueError("key_api must not be empty")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if self.limit_retries < 0:
            raise ValueError("limit_retries must not be negative")
        if self.limit_requests_concurrent <= 0:
            raise ValueError("limit_requests_concurrent must be positive")
        if self.role_instruction not in ("system", "developer"):
            raise ValueError("role_instruction must be system or developer")
        if self.mode_api not in ("chat_completions", "responses"):
            raise ValueError("mode_api must be chat_completions or responses")

    @property
    def role_instruction_effective(self) -> RoleInstruction:
        # Responses sends instructions separately. Estimate them as developer input.
        return "developer" if self.mode_api == "responses" else self.role_instruction
