class InputTokenLimitExceeded(ValueError):
    def __init__(self, actual_tokens: int, token_limit: int) -> None:
        self.actual_tokens = actual_tokens
        self.token_limit = token_limit
        super().__init__(
            f"Input contains {actual_tokens} tokens; the limit is {token_limit}"
        )


class EmptyLLMResponseError(RuntimeError):
    pass
