from collections.abc import AsyncIterator

from dishka import Provider, Scope, from_context, provide
from openai import AsyncOpenAI

from src.ioc.settings import LLMSettings
from src.repositories.llm.base.abc import LLMRepository, TokenCounter
from src.repositories.llm.online.openai import OpenAILLMRepository
from src.repositories.llm.online.settings import OpenAIClientSettings
from src.repositories.llm.online.token_counter import OpenAITokenCounter
from src.utils.tokenization.tiktoken import TiktokenTokenizer


class RepositoryProvider(Provider):
    scope = Scope.APP

    llm_settings = from_context(provides=LLMSettings)
    client_settings = from_context(provides=OpenAIClientSettings)

    @provide
    async def openai_client(
        self, settings: OpenAIClientSettings
    ) -> AsyncIterator[AsyncOpenAI]:
        client = AsyncOpenAI(
            base_url=settings.base_url,
            api_key=settings.api_key,
            timeout=settings.timeout_seconds,
            max_retries=settings.max_retries,
        )
        try:
            yield client
        finally:
            await client.close()

    @provide
    def tokenizer(self, settings: LLMSettings) -> TiktokenTokenizer:
        return TiktokenTokenizer(settings.model)

    repository = provide(OpenAILLMRepository, provides=LLMRepository)
    counter = provide(OpenAITokenCounter, provides=TokenCounter)
