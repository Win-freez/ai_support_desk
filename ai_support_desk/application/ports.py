from typing import Protocol

from ai_support_desk.domain.llm import LLMRequest, LLMResponse


class LLMProvider(Protocol):
    async def generate(self, request: LLMRequest) -> LLMResponse: ...


class TokenCounter(Protocol):
    def count_request_tokens(self, request: LLMRequest) -> int: ...
