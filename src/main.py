from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from dishka import AsyncContainer

from src.ioc.container import create_container
from src.ioc.settings import LLMSettings
from src.repositories.llm.online.settings import OpenAIClientSettings


@asynccontextmanager
async def application(
    settings: LLMSettings, client_settings: OpenAIClientSettings
) -> AsyncIterator[AsyncContainer]:
    """Keep one root container for the lifetime of the application."""
    container = create_container(settings, client_settings)
    try:
        yield container
    finally:
        await container.close()
