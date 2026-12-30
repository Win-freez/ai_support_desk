from src.repositories.llm.base.abc import TokenCounter
from src.repositories.llm.base.dto import LLMRequest
from src.repositories.llm.online.settings import OpenAIClientSettings
from src.utils.tokenization.tiktoken import TiktokenTokenizer


class OpenAITokenCounter(TokenCounter):
    def __init__(
        self, tokenizer: TiktokenTokenizer, settings: OpenAIClientSettings
    ) -> None:
        self._tokenizer = tokenizer
        self._role = settings.effective_instruction_role

    def count_request_tokens(self, request: LLMRequest) -> int:
        """Estimate framing overhead as three tokens plus four per message."""
        count = self._tokenizer.count_tokens
        total = 3 + 4 + count("user") + count(request.prompt)
        if request.system_prompt is not None:
            total += 4 + count(self._role) + count(request.system_prompt)
        return total
