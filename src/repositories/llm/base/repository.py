from abc import ABC, abstractmethod

from src.repositories.llm.base.dtos import DTORequestLLM, DTOResponseLLM


class RepositoryLLMBase(ABC):
    @abstractmethod
    async def generate(self, request: DTORequestLLM) -> DTOResponseLLM: ...


class CounterTokensBase(ABC):
    @abstractmethod
    def count_tokens_request(self, request: DTORequestLLM) -> int: ...
