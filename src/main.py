from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from dishka import AsyncContainer

from src.ioc.container import create_container, create_container_chats
from src.ioc.settings import SettingsChats, SettingsLLM
from src.repositories.llm.online.settings import SettingsClientOpenAI


@asynccontextmanager
async def create_application(
    settings: SettingsLLM, settings_client: SettingsClientOpenAI
) -> AsyncIterator[AsyncContainer]:
    """Keep one root container for the lifetime of the application."""
    container = create_container(settings, settings_client)
    try:
        yield container
    finally:
        await container.close()


@asynccontextmanager
async def create_application_chats(
    settings: SettingsChats,
    llm: SettingsLLM | None = None,
    client: SettingsClientOpenAI | None = None,
) -> AsyncIterator[AsyncContainer]:
    container = create_container_chats(settings, llm, client)
    try:
        yield container
    finally:
        await container.close()
