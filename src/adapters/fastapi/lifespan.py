from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from dishka import AsyncContainer
from fastapi import FastAPI

from src.applications.chats import ApplicationMessageSend


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Проверить зависимости HTTP-сценариев. Очередь обслуживает отдельный процесс."""
    container: AsyncContainer = app.state.dishka_container
    try:
        async with container() as scope:
            await scope.get(ApplicationMessageSend)
        yield
    finally:
        await container.close()
