from ai_support_desk.adapters.openai_llm import OpenAILLMProvider
from ai_support_desk.adapters.tiktoken_counter import TiktokenTokenCounter
from ai_support_desk.application.llm import GenerateTextUseCase
from ai_support_desk.application.ports import LLMProvider
from ai_support_desk.application.settings import LLMSettings


def build_llm_use_case(
    settings: LLMSettings,
    provider: LLMProvider,
) -> GenerateTextUseCase:
    instruction_role = (
        provider.instruction_role
        if isinstance(provider, OpenAILLMProvider)
        else "system"
    )
    token_counter = TiktokenTokenCounter(
        settings.model, instruction_role=instruction_role
    )
    return GenerateTextUseCase(provider, token_counter, settings)


if __name__ == "__main__":
    pass
