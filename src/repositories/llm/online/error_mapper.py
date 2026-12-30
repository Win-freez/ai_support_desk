from openai import (
    APIConnectionError,
    APIError,
    APIStatusError,
    APITimeoutError,
    OpenAIError,
)

from src.repositories.llm.base.errors import (
    LLMAccessError,
    LLMBillingError,
    LLMConnectionError,
    LLMProviderError,
    LLMRateLimitError,
    LLMRequestError,
    LLMTimeoutError,
)

_BILLING_CODES = frozenset(
    {
        "api_key_spend_limit_exceeded",
        "credit_balance_exhausted",
        "insufficient_quota",
        "organization_spend_limit_exceeded",
        "organization_usage_limit_exceeded",
        "project_spend_limit_exceeded",
    }
)


def map_openai_error(error: OpenAIError) -> LLMProviderError:
    if isinstance(error, APITimeoutError):
        return LLMTimeoutError("Timed out waiting for the LLM provider")
    if isinstance(error, APIConnectionError):
        return LLMConnectionError("Could not connect to the LLM provider")
    if not isinstance(error, APIStatusError):
        return LLMProviderError(
            "LLM provider request failed",
            provider_code=error.code if isinstance(error, APIError) else None,
        )

    error_type: type[LLMProviderError]
    provider_error_type = error.type
    match error.status_code:
        case 401 | 403:
            error_type = LLMAccessError
            message = "LLM provider denied access"
        case 400 | 404 | 422:
            error_type = LLMRequestError
            message = "LLM provider rejected the request, model, or endpoint"
        case 429 if error.code not in _BILLING_CODES and (
            not isinstance(provider_error_type, str)
            or provider_error_type not in _BILLING_CODES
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
