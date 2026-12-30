from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from dishka import AsyncContainer

from src.ioc.container import create_container
from src.ioc.settings import SettingsLLM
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
