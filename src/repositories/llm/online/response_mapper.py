from json import JSONDecodeError
from typing import Protocol

from openai import APIResponseValidationError
from openai.types.chat import ChatCompletion, ChatCompletionMessage
from openai.types.chat.chat_completion import Choice
from openai.types.completion_usage import CompletionUsage
from openai.types.responses import Response, ResponseUsage

from src.repositories.llm.base.dto import LLMResponse
from src.repositories.llm.base.errors import (
    EmptyLLMResponseError,
    LLMInvalidResponseError,
    LLMProviderError,
)
from src.repositories.llm.online.settings import ApiMode


class RawResponse(Protocol):
    @property
    def request_id(self) -> str | None: ...

    @property
    def status_code(self) -> int: ...

    def parse(self) -> object: ...


def map_response(raw_response: RawResponse, api_mode: ApiMode) -> LLMResponse:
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
                error.code if isinstance(error, APIResponseValidationError) else None
            ),
        ) from error

    request_id = raw_response.request_id
    status_code = raw_response.status_code
    if api_mode == "responses":
        response = _map_responses(
            completion, request_id=request_id, status_code=status_code
        )
    else:
        response = _map_chat(completion, request_id=request_id, status_code=status_code)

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

    return response


def _map_chat(
    completion: object, *, request_id: str | None, status_code: int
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


def _map_responses(
    response: object, *, request_id: str | None, status_code: int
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
