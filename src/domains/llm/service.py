from src.repositories.llm.base.abc import LLMRepository, TokenCounter
from src.repositories.llm.base.dto import LLMRequest, LLMResponse


class InputTokenLimitExceeded(ValueError):
    def __init__(self, actual_tokens: int, token_limit: int) -> None:
        self.actual_tokens = actual_tokens
        self.token_limit = token_limit
        super().__init__(
            f"Input contains {actual_tokens} tokens; the limit is {token_limit}"
        )


class LLMService:
    def __init__(
        self,
        repository: LLMRepository,
        token_counter: TokenCounter,
        *,
        max_input_tokens: int,
        max_output_tokens: int,
    ) -> None:
        self._repository = repository
        self._token_counter = token_counter
        self._max_input_tokens = max_input_tokens
        self._max_output_tokens = max_output_tokens

    @property
    def max_output_tokens(self) -> int:
        return self._max_output_tokens

    async def generate(self, request: LLMRequest) -> LLMResponse:
        if not request.prompt.strip():
            raise ValueError("prompt must not be empty")
        if request.system_prompt is not None and not request.system_prompt.strip():
            raise ValueError("system_prompt must not be empty")
        if request.max_output_tokens <= 0:
            raise ValueError("max_output_tokens must be positive")
        if request.max_output_tokens > self._max_output_tokens:
            raise ValueError(
                "max_output_tokens cannot exceed the configured output token limit"
            )

        input_tokens = self._token_counter.count_request_tokens(request)
        if input_tokens > self._max_input_tokens:
            raise InputTokenLimitExceeded(input_tokens, self._max_input_tokens)

        return await self._repository.generate(request)
