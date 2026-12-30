"""Самостоятельная точка входа для выполнения заданий чатов."""

import asyncio
import logging
import signal
from collections.abc import AsyncIterator
from contextlib import ExitStack, asynccontextmanager

from dishka import AsyncContainer

from src.adapters.workers.chats import WorkerChats
from src.ioc.container import create_container_configured
from src.ioc.settings import SettingsChats


class WorkerSignals:
    """Первый сигнал отменяет запуск или работу, повторный Ctrl+C прерывает очистку."""

    def __init__(self, task: asyncio.Task[None]) -> None:
        self._task = task
        self.is_shutdown_requested = False

    def handle_signal(self, signum: signal.Signals) -> None:
        if self.is_shutdown_requested:
            if signum == signal.SIGINT:
                raise KeyboardInterrupt
            return
        self.is_shutdown_requested = True
        self._task.cancel()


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
    task = asyncio.current_task()
    if task is None:
        raise RuntimeError("Worker must run inside an asyncio task")
    signals = WorkerSignals(task)
    with ExitStack() as cleanup:
        for signum in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(signum, signals.handle_signal, signum)
            cleanup.callback(loop.remove_signal_handler, signum)

        try:
            container = create_container_configured(SettingsChats())
            async with create_worker(container) as worker:
                logging.info("Chat workers started")
                await worker.wait_shutdown()
        except asyncio.CancelledError:
            # Поглощаем только собственный запрос на штатную остановку.
            if not signals.is_shutdown_requested:
                raise
            if task.uncancel() > 0:
                raise


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        asyncio.run(run_worker())
    except KeyboardInterrupt:
        raise SystemExit(130) from None
