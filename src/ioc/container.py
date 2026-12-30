from dishka import AsyncContainer, make_async_container

from src.ioc.providers.applications import ProviderApplications
from src.ioc.providers.domains import ProviderDomains
from src.ioc.providers.repositories import ProviderRepositories
from src.ioc.settings import SettingsLLM
from src.repositories.llm.online.settings import SettingsClientOpenAI


def create_container(
    settings: SettingsLLM, settings_client: SettingsClientOpenAI
) -> AsyncContainer:
    return make_async_container(
        ProviderRepositories(),
        ProviderDomains(),
        ProviderApplications(),
        context={SettingsLLM: settings, SettingsClientOpenAI: settings_client},
    )
