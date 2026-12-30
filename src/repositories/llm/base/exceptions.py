class ExceptionLLMProvider(RuntimeError):
    """Provider failure with diagnostics. Retry-After retains its HTTP header value."""

    def __init__(
        self,
        message: str,
        *,
        id_request: str | None = None,
        status_code: int | None = None,
        code_provider: str | None = None,
        retry_after: str | None = None,
    ) -> None:
        super().__init__(message)
        self.id_request = id_request
        self.status_code = status_code
        self.code_provider = code_provider
        self.retry_after = retry_after


class ExceptionLLMAccess(ExceptionLLMProvider):
    pass


class ExceptionLLMRequest(ExceptionLLMProvider):
    pass


class ExceptionLLMBilling(ExceptionLLMProvider):
    pass


class ExceptionLLMRateLimit(ExceptionLLMProvider):
    pass


class ExceptionLLMTimeout(ExceptionLLMProvider):
    pass


class ExceptionLLMConnection(ExceptionLLMProvider):
    pass


class ExceptionLLMResponseInvalid(ExceptionLLMProvider):
    pass


class ExceptionLLMResponseEmpty(ExceptionLLMResponseInvalid):
    pass
