from dishka import AsyncContainer, make_async_container

from src.ioc.providers.applications import ProviderApplications
from src.ioc.providers.chats import ProviderChats, ProviderDemo
from src.ioc.providers.domains import ProviderDomains
from src.ioc.providers.repositories import ProviderRepositories
from src.ioc.settings import SettingsChats, SettingsLLM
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


def create_container_chats(
    settings: SettingsChats,
    llm: SettingsLLM | None = None,
    client: SettingsClientOpenAI | None = None,
) -> AsyncContainer:
    if settings.is_demo:
        return make_async_container(
            ProviderDemo(),
            ProviderDomains(),
            ProviderApplications(),
            ProviderChats(),
            context={
                SettingsChats: settings,
                SettingsLLM: llm or SettingsLLM(model="demo"),
            },
        )
    if client is None or llm is None:
        raise ValueError(
            "OpenAI connection and model settings are required outside demo mode"
        )
    return make_async_container(
        ProviderRepositories(),
        ProviderDomains(),
        ProviderApplications(),
        ProviderChats(),
        context={
            SettingsChats: settings,
            SettingsLLM: llm,
            SettingsClientOpenAI: client,
        },
    )
