import asyncio
import logging
from dataclasses import dataclass, field
from json import JSONDecodeError
from types import TracebackType
from typing import ClassVar, Literal, Protocol, Self

from openai import (
    APIConnectionError,
    APIError,
    APIResponseValidationError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    OpenAIError,
    omit,
)
from openai.types.chat import (
    ChatCompletion,
    ChatCompletionMessage,
    ChatCompletionMessageParam,
)
from openai.types.chat.chat_completion import Choice
from openai.types.completion_usage import CompletionUsage
from openai.types.responses import Response, ResponseUsage

from ai_support_desk.application.errors import (
    EmptyLLMResponseError,
    LLMAccessError,
    LLMBillingError,
    LLMConnectionError,
    LLMInvalidResponseError,
    LLMProviderError,
    LLMRateLimitError,
    LLMRequestError,
    LLMTimeoutError,
)
from ai_support_desk.domain.llm import LLMRequest, LLMResponse

logger = logging.getLogger(__name__)


class _RawResponse(Protocol):
    @property
    def request_id(self) -> str | None: ...

    @property
    def status_code(self) -> int: ...

    def parse(self) -> object: ...


@dataclass(frozen=True, slots=True)
class OpenAIClientSettings:
    base_url: str
    api_key: str = field(repr=False)
    timeout_seconds: float = 60.0
    max_retries: int = 2
    max_concurrent_requests: int = 10
    instruction_role: Literal["system", "developer"] = "system"
    api_mode: Literal["chat_completions", "responses"] = "chat_completions"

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
        if self.instruction_role not in ("system", "developer"):
            raise ValueError("instruction_role must be system or developer")
        if self.api_mode not in ("chat_completions", "responses"):
            raise ValueError("api_mode must be chat_completions or responses")


class OpenAILLMProvider:
    _BILLING_CODES: ClassVar[frozenset[str]] = frozenset(
        {
            "api_key_spend_limit_exceeded",
            "credit_balance_exhausted",
            "insufficient_quota",
            "organization_spend_limit_exceeded",
            "organization_usage_limit_exceeded",
            "project_spend_limit_exceeded",
        }
    )

    def __init__(self, settings: OpenAIClientSettings) -> None:
        self._settings = settings
        self._client = AsyncOpenAI(
            base_url=settings.base_url,
            api_key=settings.api_key,
            timeout=settings.timeout_seconds,
            max_retries=settings.max_retries,
        )
        self._semaphore = asyncio.Semaphore(settings.max_concurrent_requests)

    @property
    def instruction_role(self) -> Literal["system", "developer"]:
        """Role used to represent the instructions in the local token estimate."""
        if self._settings.api_mode == "responses":
            return "developer"
        return self._settings.instruction_role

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
        try:
            async with self._semaphore:
                raw_response = await self._send_request(request)
        except APITimeoutError as error:
            raise LLMTimeoutError("Timed out waiting for the LLM provider") from error
        except APIConnectionError as error:
            raise LLMConnectionError("Could not connect to the LLM provider") from error
        except APIStatusError as error:
            raise self._map_status_error(error) from error
        except OpenAIError as error:
            raise LLMProviderError(
                "LLM provider request failed",
                provider_code=error.code if isinstance(error, APIError) else None,
            ) from error

        try:
            completion = raw_response.parse()
        except (
            APIResponseValidationError,
            JSONDecodeError,
            UnicodeDecodeError,
        ) as error:
            raise LLMInvalidResponseError(
                "LLM provider returned a malformed response",
                request_id=raw_response.request_id,
                status_code=raw_response.status_code,
                provider_code=(
                    error.code
                    if isinstance(error, APIResponseValidationError)
                    else None
                ),
            ) from error

        request_id = raw_response.request_id
        status_code = raw_response.status_code
        if self._settings.api_mode == "responses":
            response = self._build_responses_result(
                completion, request_id=request_id, status_code=status_code
            )
        else:
            response = self._build_response(
                completion, request_id=request_id, status_code=status_code
            )

        if not response.content:
            raise EmptyLLMResponseError(
                "LLM returned an empty response",
                request_id=request_id,
                status_code=status_code,
            )
        if not all(
            value is None or (type(value) is int and value >= 0)
            for value in (
                response.prompt_tokens,
                response.completion_tokens,
                response.total_tokens,
            )
        ):
            raise LLMInvalidResponseError(
                "LLM provider returned invalid token usage",
                request_id=request_id,
                status_code=status_code,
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

    async def _send_request(self, request: LLMRequest) -> _RawResponse:
        temperature = request.temperature if request.temperature is not None else omit
        top_p = request.top_p if request.top_p is not None else omit
        if self._settings.api_mode == "responses":
            if request.max_output_tokens < 16:
                raise LLMRequestError("Responses requires at least 16 output tokens")
            return await self._client.responses.with_raw_response.create(
                model=request.model,
                instructions=request.system_prompt
                if request.system_prompt is not None
                else omit,
                input=request.prompt,
                max_output_tokens=request.max_output_tokens,
                temperature=temperature,
                top_p=top_p,
                store=False,
            )

        messages: list[ChatCompletionMessageParam] = []
        if request.system_prompt is not None:
            if self.instruction_role == "developer":
                messages.append({"role": "developer", "content": request.system_prompt})
            else:
                messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})
        return await self._client.chat.completions.with_raw_response.create(
            model=request.model,
            messages=messages,
            max_completion_tokens=request.max_output_tokens,
            temperature=temperature,
            top_p=top_p,
        )

    @classmethod
    def _map_status_error(cls, error: APIStatusError) -> LLMProviderError:
        error_type: type[LLMProviderError]
        provider_error_type = error.type
        match error.status_code:
            case 401 | 403:
                error_type = LLMAccessError
                message = "LLM provider denied access"
            case 400 | 404 | 422:
                error_type = LLMRequestError
                message = "LLM provider rejected the request, model, or endpoint"
            case 429 if error.code not in cls._BILLING_CODES and (
                not isinstance(provider_error_type, str)
                or provider_error_type not in cls._BILLING_CODES
            ):
                error_type = LLMRateLimitError
                message = "LLM provider rate limit reached"
            case 402 | 429:
                error_type = LLMBillingError
                message = "LLM provider balance, budget, or quota exhausted"
            case _:
                error_type = LLMProviderError
                message = f"LLM provider returned HTTP {error.status_code}"

        return error_type(
            message,
            request_id=error.request_id,
            status_code=error.status_code,
            provider_code=error.code,
            retry_after=error.response.headers.get("retry-after"),
        )

    def _build_response(
        self, completion: object, *, request_id: str | None, status_code: int
    ) -> LLMResponse:
        if not isinstance(completion, ChatCompletion) or not isinstance(
            completion.choices, list
        ):
            raise LLMInvalidResponseError(
                "LLM provider returned invalid choices",
                request_id=request_id,
                status_code=status_code,
            )
        if not completion.choices:
            raise EmptyLLMResponseError(
                "LLM returned no choices",
                request_id=request_id,
                status_code=status_code,
            )

        choice = completion.choices[0]
        usage = completion.usage
        if (
            not isinstance(choice, Choice)
            or not isinstance(choice.message, ChatCompletionMessage)
            or not isinstance(choice.message.content, str | None)
            or not isinstance(choice.finish_reason, str | None)
            or not isinstance(completion.model, str)
            or not isinstance(usage, CompletionUsage | None)
        ):
            raise LLMInvalidResponseError(
                "LLM provider returned an invalid completion",
                request_id=request_id,
                status_code=status_code,
            )

        return LLMResponse(
            content=choice.message.content or "",
            model=completion.model,
            finish_reason=choice.finish_reason,
            prompt_tokens=usage.prompt_tokens if usage else None,
            completion_tokens=usage.completion_tokens if usage else None,
            total_tokens=usage.total_tokens if usage else None,
        )

    def _build_responses_result(
        self, response: object, *, request_id: str | None, status_code: int
    ) -> LLMResponse:
        if (
            not isinstance(response, Response)
            or not isinstance(response.output, list)
            or not isinstance(response.model, str)
            or response.status
            not in (
                None,
                "completed",
                "incomplete",
                "failed",
                "cancelled",
                "in_progress",
                "queued",
            )
            or not isinstance(response.usage, ResponseUsage | None)
        ):
            raise LLMInvalidResponseError(
                "LLM provider returned an invalid Responses result",
                request_id=request_id,
                status_code=status_code,
            )
        if response.error is not None or response.status not in (
            None,
            "completed",
            "incomplete",
        ):
            provider_code = getattr(response.error, "code", None)
            raise LLMProviderError(
                "LLM provider did not produce a usable Responses result",
                request_id=request_id,
                status_code=status_code,
                provider_code=provider_code if isinstance(provider_code, str) else None,
            )

        try:
            content = response.output_text
        except (AttributeError, TypeError) as error:
            raise LLMInvalidResponseError(
                "LLM provider returned invalid Responses output",
                request_id=request_id,
                status_code=status_code,
            ) from error

        finish_reason: str | None = response.status
        if response.status == "completed":
            finish_reason = "stop"
        elif response.status == "incomplete":
            reason = getattr(response.incomplete_details, "reason", None)
            if reason == "max_output_tokens":
                finish_reason = "length"
            elif reason == "content_filter":
                finish_reason = "content_filter"

        usage = response.usage
        return LLMResponse(
            content=content,
            model=response.model,
            finish_reason=finish_reason,
            prompt_tokens=usage.input_tokens if usage else None,
            completion_tokens=usage.output_tokens if usage else None,
            total_tokens=usage.total_tokens if usage else None,
        )
