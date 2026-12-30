from src.repositories.llm.base.dtos import DTORequestLLM
from src.repositories.llm.base.repository import CounterTokensBase
from src.repositories.llm.online.settings import SettingsClientOpenAI
from src.utils.tokenization.tiktoken import TokenizerTiktoken


class CounterTokensOpenAI(CounterTokensBase):
    def __init__(
        self, tokenizer: TokenizerTiktoken, settings: SettingsClientOpenAI
    ) -> None:
        self._tokenizer = tokenizer
        self._role = settings.role_instruction_effective

    def count_tokens_request(self, request: DTORequestLLM) -> int:
        """Estimate framing overhead as three tokens plus four per message."""
        count = self._tokenizer.count_tokens
        total = 3 + sum(4 + count(m.role) + count(m.content) for m in request.messages)
        if request.prompt_system is not None:
            total += 4 + count(self._role) + count(request.prompt_system)
        return total
