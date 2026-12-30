"""Самостоятельная точка входа для выполнения заданий чатов."""

import asyncio
import logging
import signal
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from dishka import AsyncContainer

from src.adapters.workers.chats import WorkerChats
from src.ioc.container import create_container_configured
from src.ioc.settings import SettingsChats


@asynccontextmanager
async def create_worker(container: AsyncContainer) -> AsyncIterator[WorkerChats]:
    """При любом выходе остановить обработчики до закрытия общих ресурсов."""
    try:
        worker = await container.get(WorkerChats)
        try:
            await worker.start()
            yield worker
        finally:
            await worker.stop()
    finally:
        await container.close()


async def run_worker() -> None:
    loop = asyncio.get_running_loop()
    shutdown = asyncio.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(signum, shutdown.set)
    try:
        async with create_worker(
            create_container_configured(SettingsChats())
        ) as worker:
            logging.info("Chat workers started")
            await worker.wait_shutdown(shutdown)
    finally:
        for signum in (signal.SIGINT, signal.SIGTERM):
            loop.remove_signal_handler(signum)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_worker())
