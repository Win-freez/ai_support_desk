from src.domains.llm.exceptions import ExceptionLimitTokensInput
from src.repositories.llm.base.dtos import DTORequestLLM, DTOResponseLLM
from src.repositories.llm.base.repository import CounterTokensBase, RepositoryLLMBase


class DomainLLM:
    def __init__(
        self,
        repository: RepositoryLLMBase,
        counter_tokens: CounterTokensBase,
        *,
        limit_tokens_input: int,
        limit_tokens_output: int,
    ) -> None:
        self._repository = repository
        self._counter_tokens = counter_tokens
        self._limit_tokens_input = limit_tokens_input
        self._limit_tokens_output = limit_tokens_output

    @property
    def limit_tokens_output(self) -> int:
        return self._limit_tokens_output

    def count_tokens(self, request: DTORequestLLM) -> int:
        return self._counter_tokens.count_tokens_request(request)

    async def generate(self, request: DTORequestLLM) -> DTOResponseLLM:
        if not request.prompt.strip():
            raise ValueError("prompt must not be empty")
        if request.prompt_system is not None and not request.prompt_system.strip():
            raise ValueError("prompt_system must not be empty")
        if request.limit_tokens_output <= 0:
            raise ValueError("limit_tokens_output must be positive")
        if request.limit_tokens_output > self._limit_tokens_output:
            raise ValueError(
                "limit_tokens_output cannot exceed the configured output token limit"
            )

        count_tokens_input = self.count_tokens(request)
        if count_tokens_input > self._limit_tokens_input:
            raise ExceptionLimitTokensInput(
                count_tokens_input, self._limit_tokens_input
            )

        return await self._repository.generate(request)
