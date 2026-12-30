from json import JSONDecodeError
from typing import Protocol

from openai import APIResponseValidationError
from openai.types.chat import ChatCompletion, ChatCompletionMessage
from openai.types.chat.chat_completion import Choice
from openai.types.completion_usage import CompletionUsage
from openai.types.responses import Response, ResponseUsage

from src.repositories.llm.base.dtos import DTOResponseLLM
from src.repositories.llm.base.exceptions import (
    ExceptionLLMProvider,
    ExceptionLLMResponseEmpty,
    ExceptionLLMResponseInvalid,
)
from src.repositories.llm.online.settings import ModeAPI


class ResponseRaw(Protocol):
    @property
    def request_id(self) -> str | None: ...

    @property
    def status_code(self) -> int: ...

    def parse(self) -> object: ...


class MapperResponseOpenAI:
    def __init__(self, raw: ResponseRaw) -> None:
        self._raw = raw

    def map(self, mode_api: ModeAPI) -> DTOResponseLLM:
        try:
            completion = self._raw.parse()
        except (
            APIResponseValidationError,
            JSONDecodeError,
            UnicodeDecodeError,
        ) as error:
            raise ExceptionLLMResponseInvalid(
                "LLM provider returned a malformed response",
                id_request=self._raw.request_id,
                status_code=self._raw.status_code,
                code_provider=(
                    error.code
                    if isinstance(error, APIResponseValidationError)
                    else None
                ),
            ) from error

        if mode_api == "responses":
            response = self._map_responses(completion)
        else:
            response = self._map_chat(completion)

        if not response.content:
            raise ExceptionLLMResponseEmpty(
                "LLM returned an empty response",
                id_request=self._raw.request_id,
                status_code=self._raw.status_code,
            )
        if not all(
            value is None or (type(value) is int and value >= 0)
            for value in (
                response.tokens_prompt,
                response.tokens_completion,
                response.tokens_total,
            )
        ):
            raise ExceptionLLMResponseInvalid(
                "LLM provider returned invalid token usage",
                id_request=self._raw.request_id,
                status_code=self._raw.status_code,
            )

        return response

    def _map_chat(self, completion: object) -> DTOResponseLLM:
        if not isinstance(completion, ChatCompletion) or not isinstance(
            completion.choices, list
        ):
            raise ExceptionLLMResponseInvalid(
                "LLM provider returned invalid choices",
                id_request=self._raw.request_id,
                status_code=self._raw.status_code,
            )
        if not completion.choices:
            raise ExceptionLLMResponseEmpty(
                "LLM returned no choices",
                id_request=self._raw.request_id,
                status_code=self._raw.status_code,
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
            raise ExceptionLLMResponseInvalid(
                "LLM provider returned an invalid completion",
                id_request=self._raw.request_id,
                status_code=self._raw.status_code,
            )

        return DTOResponseLLM(
            content=choice.message.content or "",
            model=completion.model,
            reason_finish=choice.finish_reason,
            tokens_prompt=usage.prompt_tokens if usage else None,
            tokens_completion=usage.completion_tokens if usage else None,
            tokens_total=usage.total_tokens if usage else None,
        )

    def _map_responses(self, response: object) -> DTOResponseLLM:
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
            raise ExceptionLLMResponseInvalid(
                "LLM provider returned an invalid Responses result",
                id_request=self._raw.request_id,
                status_code=self._raw.status_code,
            )
        if response.error is not None or response.status not in (
            None,
            "completed",
            "incomplete",
        ):
            code_provider = getattr(response.error, "code", None)
            raise ExceptionLLMProvider(
                "LLM provider did not produce a usable Responses result",
                id_request=self._raw.request_id,
                status_code=self._raw.status_code,
                code_provider=code_provider if isinstance(code_provider, str) else None,
            )

        try:
            content = response.output_text
        except (AttributeError, TypeError) as error:
            raise ExceptionLLMResponseInvalid(
                "LLM provider returned invalid Responses output",
                id_request=self._raw.request_id,
                status_code=self._raw.status_code,
            ) from error

        reason_finish: str | None = response.status
        if response.status == "completed":
            reason_finish = "stop"
        elif response.status == "incomplete":
            reason = getattr(response.incomplete_details, "reason", None)
            if reason == "max_output_tokens":
                reason_finish = "length"
            elif reason == "content_filter":
                reason_finish = "content_filter"

        usage = response.usage
        return DTOResponseLLM(
            content=content,
            model=response.model,
            reason_finish=reason_finish,
            tokens_prompt=usage.input_tokens if usage else None,
            tokens_completion=usage.output_tokens if usage else None,
            tokens_total=usage.total_tokens if usage else None,
        )
