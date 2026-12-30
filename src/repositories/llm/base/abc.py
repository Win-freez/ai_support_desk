from abc import ABC, abstractmethod

from src.repositories.llm.base.dto import LLMRequest, LLMResponse


class LLMRepository(ABC):
    @abstractmethod
    async def generate(self, request: LLMRequest) -> LLMResponse: ...


class TokenCounter(ABC):
    @abstractmethod
    def count_request_tokens(self, request: LLMRequest) -> int: ...
