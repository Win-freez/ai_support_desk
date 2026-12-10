from ai_support_desk.application.errors import InputTokenLimitExceeded
from ai_support_desk.application.ports import LLMProvider, TokenCounter
from ai_support_desk.application.settings import LLMSettings
from ai_support_desk.domain.llm import LLMRequest, LLMResponse


class GenerateTextUseCase:
    def __init__(
        self,
        provider: LLMProvider,
        token_counter: TokenCounter,
        settings: LLMSettings,
    ) -> None:
        self._provider = provider
        self._token_counter = token_counter
        self._settings = settings

    async def execute(
        self,
        prompt: str,
        *,
        system_prompt: str | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        if not prompt.strip():
            raise ValueError("prompt must not be empty")
        if system_prompt is not None and not system_prompt.strip():
            raise ValueError("system_prompt must not be empty")

        output_limit = (
            self._settings.max_output_tokens
            if max_output_tokens is None
            else max_output_tokens
        )
        if output_limit <= 0:
            raise ValueError("max_output_tokens must be positive")
        if output_limit > self._settings.max_output_tokens:
            raise ValueError(
                "max_output_tokens cannot exceed the configured output token limit"
            )

        request = LLMRequest(
            model=self._settings.model,
            prompt=prompt,
            system_prompt=system_prompt,
            max_output_tokens=output_limit,
            temperature=self._settings.temperature,
            top_p=self._settings.top_p,
        )
        input_tokens = self._token_counter.count_request_tokens(request)
        if input_tokens > self._settings.max_input_tokens:
            raise InputTokenLimitExceeded(input_tokens, self._settings.max_input_tokens)

        return await self._provider.generate(request)
