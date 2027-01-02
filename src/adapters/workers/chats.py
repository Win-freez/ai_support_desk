import asyncio
import logging

from dishka import AsyncContainer

from src.applications.chats import ApplicationChatProcess

logger = logging.getLogger(__name__)


class WorkerChats:
    """Управляет параллельной обработкой ответов и сводок чатов."""

    def __init__(
        self,
        container: AsyncContainer,
        count_workers: int,
        interval_poll_seconds: float,
    ) -> None:
        self._container = container
        self._count_workers = count_workers
        self._interval_poll_seconds = interval_poll_seconds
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
        """Проверяет зависимости перед запуском обработчиков очереди."""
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

    async def wait_shutdown(self) -> None:
        """При штатной остановке отменяется вызывающая задача. Выход дочерней — сбой."""
        await asyncio.wait(self._tasks, return_when=asyncio.FIRST_COMPLETED)
        raise RuntimeError("Chat worker stopped unexpectedly")

    async def _run(self) -> None:
        """Закрывает REQUEST после каждой попытки. Пауза нужна только в простое."""
        while not self._is_stopping:
            try:
                async with self._container() as scope:
                    process = await scope.get(ApplicationChatProcess)
                    has_job = await process.run()
                if not has_job and not self._is_stopping:
                    await asyncio.sleep(self._interval_poll_seconds)
            except Exception as error:
                logger.error("Worker unavailable: %s", type(error).__name__)
                if not self._is_stopping:
                    await asyncio.sleep(2)
