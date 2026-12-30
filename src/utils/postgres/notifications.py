import asyncio
import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncEngine

logger = logging.getLogger(__name__)


class NotificationsPostgres:
    """Одно соединение LISTEN на процесс. Потеря сигнала не теряет запись в БД."""

    def __init__(self, engine: AsyncEngine, channel: str) -> None:
        self._engine = engine
        self._channel = channel
        self.event = asyncio.Event()

    def _wake_waiters(self, *_: object) -> None:
        # Каждый цикл запоминает событие перед чтением БД. Полученный между
        # запросом и ожиданием сигнал сохранится для всех текущих потребителей.
        previous = self.event
        self.event = asyncio.Event()
        previous.set()

    async def listen(self) -> None:
        while True:
            try:
                await self._listen_once()
            except Exception as error:
                # При обрыве соединения ошибка отписки может подменить отмену.
                task = asyncio.current_task()
                if task is not None and task.cancelling():
                    return
                logger.warning(
                    "PostgreSQL listener disconnected: %s", type(error).__name__
                )
            await asyncio.sleep(2)

    async def _listen_once(self) -> None:
        async with self._engine.connect() as connection:
            raw = await connection.get_raw_connection()
            driver: Any = raw.driver_connection
            disconnected = asyncio.Event()

            def notify_disconnect(*_: object) -> None:
                disconnected.set()

            driver.add_termination_listener(notify_disconnect)
            try:
                await driver.add_listener(self._channel, self._wake_waiters)
                self._wake_waiters()
                await disconnected.wait()
            finally:
                driver.remove_termination_listener(notify_disconnect)
                if not driver.is_closed():
                    await driver.remove_listener(self._channel, self._wake_waiters)
