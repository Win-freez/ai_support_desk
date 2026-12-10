class InputTokenLimitExceeded(ValueError):
    def __init__(self, actual_tokens: int, token_limit: int) -> None:
        self.actual_tokens = actual_tokens
        self.token_limit = token_limit
        super().__init__(
            f"Input contains {actual_tokens} tokens; the limit is {token_limit}"
        )


class LLMProviderError(RuntimeError):
    """Provider failure with diagnostics. Retry-After retains its HTTP header value."""

    def __init__(
        self,
        message: str,
        *,
        request_id: str | None = None,
        status_code: int | None = None,
        provider_code: str | None = None,
        retry_after: str | None = None,
    ) -> None:
        super().__init__(message)
        self.request_id = request_id
        self.status_code = status_code
        self.provider_code = provider_code
        self.retry_after = retry_after


class LLMAccessError(LLMProviderError):
    pass


class LLMRequestError(LLMProviderError):
    pass


class LLMBillingError(LLMProviderError):
    pass


class LLMRateLimitError(LLMProviderError):
    pass


class LLMTimeoutError(LLMProviderError):
    pass


class LLMConnectionError(LLMProviderError):
    pass


class LLMInvalidResponseError(LLMProviderError):
    pass


class EmptyLLMResponseError(LLMInvalidResponseError):
    pass
