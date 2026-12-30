from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from dishka import AsyncContainer
from fastapi import FastAPI

from src.adapters.workers.chats import WorkerChats


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Останавливает обработчики до закрытия пула PostgreSQL и клиента LLM."""
    container: AsyncContainer = app.state.dishka_container
    try:
        worker = await container.get(WorkerChats)
        try:
            await worker.start()
            app.state.worker = worker
            yield
        finally:
            await worker.stop()
    finally:
        await container.close()
