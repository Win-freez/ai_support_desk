import tiktoken

from ai_support_desk.domain.llm import LLMRequest


class TiktokenTokenCounter:
    def __init__(self, model: str, *, instruction_role: str = "system") -> None:
        self._encoding = self._get_encoding(model)
        self._instruction_role = instruction_role

    @staticmethod
    def _get_encoding(model: str) -> tiktoken.Encoding:
        try:
            return tiktoken.encoding_for_model(model)
        except KeyError:
            return tiktoken.get_encoding("o200k_base")

    def count_tokens(self, text: str) -> int:
        return len(self._encoding.encode(text, disallowed_special=()))

    def count_request_tokens(self, request: LLMRequest) -> int:
        messages = [("user", request.prompt)]
        if request.system_prompt is not None:
            messages.insert(0, (self._instruction_role, request.system_prompt))

        token_count = 3
        for role, content in messages:
            token_count += 4 + self.count_tokens(role) + self.count_tokens(content)
        return token_count
