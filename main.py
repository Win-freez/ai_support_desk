from ai_support_desk.adapters.tiktoken_counter import TiktokenTokenCounter
from ai_support_desk.application.llm import GenerateTextUseCase
from ai_support_desk.application.ports import LLMProvider
from ai_support_desk.application.settings import LLMSettings


def build_llm_use_case(
    settings: LLMSettings,
    provider: LLMProvider,
) -> GenerateTextUseCase:
    token_counter = TiktokenTokenCounter(settings.model)
    return GenerateTextUseCase(provider, token_counter, settings)


if __name__ == "__main__":
    pass
