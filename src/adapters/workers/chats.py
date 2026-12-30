import asyncio
import logging

from dishka import AsyncContainer

from src.applications.chats import ApplicationChatProcess

logger = logging.getLogger(__name__)


class WorkerChats:
    """Управляет параллельной обработкой ответов и сводок чатов."""

    def __init__(self, container: AsyncContainer, count_workers: int) -> None:
        self._container = container
        self._count_workers = count_workers
        self._tasks: list[asyncio.Task[None]] = []
        self._is_stopping = False

    @property
    def is_running(self) -> bool:
        """Все обработчики запущены и продолжают работать."""
        return (
            not self._is_stopping
            and len(self._tasks) == self._count_workers
            and all(not task.done() for task in self._tasks)
        )

    async def start(self) -> None:
        """Проверяет зависимости до приёма запросов, затем запускает обработчики."""
        if self._tasks:
            raise RuntimeError("Chat workers already started")
        async with self._container() as scope:
            await scope.get(ApplicationChatProcess)
        self._is_stopping = False
        for index in range(self._count_workers):
            task = asyncio.create_task(self._run(), name=f"chat-worker-{index}")
            self._tasks.append(task)

    async def stop(self) -> None:
        """Дожидается освобождения заданий и закрытия областей всех обработчиков."""
        # Ошибка при закрытии сессии может подменить CancelledError.
        self._is_stopping = True
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

    async def wait_shutdown(self, shutdown: asyncio.Event) -> None:
        """Завершить процесс при неожиданной остановке задачи, чтобы его перезапустил Compose."""
        stop = asyncio.create_task(shutdown.wait())
        try:
            await asyncio.wait(
                [*self._tasks, stop], return_when=asyncio.FIRST_COMPLETED
            )
            if not shutdown.is_set():
                raise RuntimeError("Chat worker stopped unexpectedly")
        finally:
            stop.cancel()
            await asyncio.gather(stop, return_exceptions=True)

    async def _run(self) -> None:
        """Открывает собственную область REQUEST для каждой попытки взять задание."""
        delay = 0.0
        while not self._is_stopping:
            if delay:
                await asyncio.sleep(delay)
            try:
                async with self._container() as scope:
                    process = await scope.get(ApplicationChatProcess)
                    worked = await process.run()
                delay = 0.0 if worked else 0.25
            except Exception as error:
                logger.error("Worker unavailable: %s", type(error).__name__)
                delay = 2.0
