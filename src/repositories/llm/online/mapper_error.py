from openai import (
    APIConnectionError,
    APIError,
    APIStatusError,
    APITimeoutError,
    OpenAIError,
)

from src.repositories.llm.base.exceptions import (
    ExceptionLLMAccess,
    ExceptionLLMBilling,
    ExceptionLLMConnection,
    ExceptionLLMProvider,
    ExceptionLLMRateLimit,
    ExceptionLLMRequest,
    ExceptionLLMTimeout,
)


class MapperErrorOpenAI:
    _CODES_BILLING = frozenset(
        {
            "api_key_spend_limit_exceeded",
            "credit_balance_exhausted",
            "insufficient_quota",
            "organization_spend_limit_exceeded",
            "organization_usage_limit_exceeded",
            "project_spend_limit_exceeded",
        }
    )

    @classmethod
    def map(cls, error: OpenAIError) -> ExceptionLLMProvider:
        if isinstance(error, APITimeoutError):
            return ExceptionLLMTimeout("Timed out waiting for the LLM provider")
        if isinstance(error, APIConnectionError):
            return ExceptionLLMConnection("Could not connect to the LLM provider")
        if not isinstance(error, APIStatusError):
            return ExceptionLLMProvider(
                "LLM provider request failed",
                code_provider=error.code if isinstance(error, APIError) else None,
            )

        type_error, message = cls._get_details_status(error)
        return type_error(
            message,
            id_request=error.request_id,
            status_code=error.status_code,
            code_provider=error.code,
            retry_after=error.response.headers.get("retry-after"),
        )

    @classmethod
    def _get_details_status(
        cls, error: APIStatusError
    ) -> tuple[type[ExceptionLLMProvider], str]:
        type_error_provider = error.type
        match error.status_code:
            case 401 | 403:
                return ExceptionLLMAccess, "LLM provider denied access"
            case 400 | 404 | 422:
                return (
                    ExceptionLLMRequest,
                    "LLM provider rejected the request, model, or endpoint",
                )
            case 429 if error.code not in cls._CODES_BILLING and (
                not isinstance(type_error_provider, str)
                or type_error_provider not in cls._CODES_BILLING
            ):
                return ExceptionLLMRateLimit, "LLM provider rate limit reached"
            case 402 | 429:
                return (
                    ExceptionLLMBilling,
                    "LLM provider balance, budget, or quota exhausted",
                )
            case _:
                return (
                    ExceptionLLMProvider,
                    f"LLM provider returned HTTP {error.status_code}",
                )
