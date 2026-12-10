import asyncio
import logging
from dataclasses import dataclass, field
from types import TracebackType
from typing import Self

from openai import AsyncOpenAI
from openai.types.chat import ChatCompletion, ChatCompletionMessageParam

from ai_support_desk.application.errors import EmptyLLMResponseError
from ai_support_desk.domain.llm import LLMRequest, LLMResponse

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class OpenAIClientSettings:
    base_url: str
    api_key: str = field(repr=False)
    timeout_seconds: float = 60.0
    max_retries: int = 2
    max_concurrent_requests: int = 10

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


class OpenAILLMProvider:
    def __init__(self, settings: OpenAIClientSettings) -> None:
        self._client = AsyncOpenAI(
            base_url=settings.base_url,
            api_key=settings.api_key,
            timeout=settings.timeout_seconds,
            max_retries=settings.max_retries,
        )
        self._semaphore = asyncio.Semaphore(settings.max_concurrent_requests)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.close()

    async def close(self) -> None:
        await self._client.close()

    async def generate(self, request: LLMRequest) -> LLMResponse:
        messages: list[ChatCompletionMessageParam] = []
        if request.system_prompt is not None:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})

        async with self._semaphore:
            completion = await self._client.chat.completions.create(
                model=request.model,
                messages=messages,
                max_completion_tokens=request.max_output_tokens,
                temperature=request.temperature,
                top_p=request.top_p,
            )

        return self._build_response(completion)

    def _build_response(self, completion: ChatCompletion) -> LLMResponse:
        if not completion.choices:
            raise EmptyLLMResponseError("LLM returned no choices")

        content = completion.choices[0].message.content
        if not content:
            raise EmptyLLMResponseError("LLM returned an empty response")

        usage = completion.usage
        response = LLMResponse(
            content=content,
            model=completion.model,
            finish_reason=completion.choices[0].finish_reason,
            prompt_tokens=usage.prompt_tokens if usage else None,
            completion_tokens=usage.completion_tokens if usage else None,
            total_tokens=usage.total_tokens if usage else None,
        )
        logger.info(
            "LLM request completed: model=%s prompt_tokens=%s "
            "completion_tokens=%s total_tokens=%s",
            response.model,
            response.prompt_tokens,
            response.completion_tokens,
            response.total_tokens,
        )
        return response
