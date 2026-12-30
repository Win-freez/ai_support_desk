class ExceptionLimitTokensInput(ValueError):
    """Число входных токенов запроса превышает настроенный лимит модели."""

    def __init__(self, count_tokens_actual: int, limit_tokens: int) -> None:
        self.count_tokens_actual = count_tokens_actual
        self.limit_tokens = limit_tokens
        super().__init__(
            f"Input contains {count_tokens_actual} tokens; the limit is {limit_tokens}"
        )
