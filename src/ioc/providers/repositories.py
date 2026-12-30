import asyncio
from collections.abc import AsyncIterator

from dishka import Provider, Scope, from_context, provide
from openai import AsyncOpenAI

from src.ioc.settings import SettingsLLM
from src.repositories.llm.base.repository import CounterTokensBase, RepositoryLLMBase
from src.repositories.llm.online.counter_tokens import CounterTokensOpenAI
from src.repositories.llm.online.repository import RepositoryLLMOpenAI
from src.repositories.llm.online.settings import SettingsClientOpenAI
from src.utils.tokenization.tiktoken import TokenizerTiktoken


class ProviderRepositories(Provider):
    scope = Scope.APP

    settings_llm = from_context(provides=SettingsLLM)
    settings_client = from_context(provides=SettingsClientOpenAI)

    @provide
    async def get_client_openai(
        self, settings: SettingsClientOpenAI
    ) -> AsyncIterator[AsyncOpenAI]:
        client = AsyncOpenAI(
            base_url=settings.url_base,
            api_key=settings.key_api,
            timeout=settings.timeout_seconds,
            max_retries=settings.limit_retries,
        )
        try:
            yield client
        finally:
            await client.close()

    @provide
    async def get_tokenizer(self, settings: SettingsLLM) -> TokenizerTiktoken:
        return await asyncio.to_thread(TokenizerTiktoken, settings.model)

    repository = provide(RepositoryLLMOpenAI, provides=RepositoryLLMBase)
    counter = provide(CounterTokensOpenAI, provides=CounterTokensBase)
