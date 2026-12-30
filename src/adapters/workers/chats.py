import asyncio
import logging

from dishka import AsyncContainer

from src.applications.chats import ApplicationChatProcess
from src.repositories.chats.base.repository import RepositoryJobsChatBase
from src.utils.postgres.notifications import NotificationsPostgres

logger = logging.getLogger(__name__)


class WorkerChats:
    """Управляет параллельной обработкой ответов и сводок чатов."""

    def __init__(
        self,
        container: AsyncContainer,
        count_workers: int,
        jobs: RepositoryJobsChatBase,
        notifications: NotificationsPostgres,
    ) -> None:
        self._container = container
        self._count_workers = count_workers
        self._jobs = jobs
        self._notifications = notifications
        self._tasks: list[asyncio.Task[None]] = []
        self._is_stopping = False

    @property
    def is_running(self) -> bool:
        """Все обработчики запущены и продолжают работать."""
        return (
            not self._is_stopping
            and len(self._tasks) == self._count_workers + 1
            and all(not task.done() for task in self._tasks)
        )

    async def start(self) -> None:
        """Проверяет зависимости до запуска обработчиков и подписки на события."""
        if self._tasks:
            raise RuntimeError("Chat workers already started")
        async with self._container() as scope:
            await scope.get(ApplicationChatProcess)
        self._is_stopping = False
        self._tasks.append(
            asyncio.create_task(self._notifications.listen(), name="chat-listener")
        )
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
        """Одна область REQUEST на попытку. В простое ждём NOTIFY или ближайшего срока."""
        while not self._is_stopping:
            event = self._notifications.event
            try:
                async with self._container() as scope:
                    process = await scope.get(ApplicationChatProcess)
                    worked = await process.run()
                if not worked and not self._is_stopping:
                    delay = await self._jobs.get_delay()
                    try:
                        async with asyncio.timeout(delay):
                            await event.wait()
                    except TimeoutError:
                        pass
            except Exception as error:
                logger.error("Worker unavailable: %s", type(error).__name__)
                if not self._is_stopping:
                    await asyncio.sleep(2)
