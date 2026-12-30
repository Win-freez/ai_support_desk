from dishka import AsyncContainer, make_async_container

from src.ioc.providers.applications import ApplicationProvider
from src.ioc.providers.domains import DomainProvider
from src.ioc.providers.repositories import RepositoryProvider
from src.ioc.settings import LLMSettings
from src.repositories.llm.online.settings import OpenAIClientSettings


def create_container(
    settings: LLMSettings, client_settings: OpenAIClientSettings
) -> AsyncContainer:
    return make_async_container(
        RepositoryProvider(),
        DomainProvider(),
        ApplicationProvider(),
        context={LLMSettings: settings, OpenAIClientSettings: client_settings},
    )
