import asyncio
import signal
from collections.abc import Callable
from functools import partial
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.worker import run_worker


@pytest.fixture
async def handlers(
    monkeypatch: pytest.MonkeyPatch,
) -> dict[signal.Signals, Callable[[], None]]:
    """Подменяем регистрацию, чтобы сигналы теста не прерывали процесс pytest."""
    loop = asyncio.get_running_loop()
    registered: dict[signal.Signals, Callable[[], None]] = {}

    def add_handler(
        signum: signal.Signals, callback: Callable[..., None], *args: object
    ) -> None:
        registered[signum] = partial(callback, *args)

    monkeypatch.setattr(loop, "add_signal_handler", add_handler)
    monkeypatch.setattr(loop, "remove_signal_handler", registered.pop)
    return registered


@pytest.fixture
def container(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    root = MagicMock()
    root.get = AsyncMock()
    root.close = AsyncMock()
    monkeypatch.setattr("src.worker.create_container_configured", lambda settings: root)
    return root


async def test_partial_signal_setup_is_reverted(
    handlers: dict[signal.Signals, Callable[[], None]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loop = asyncio.get_running_loop()
    register = loop.add_signal_handler

    def fail_second(
        signum: signal.Signals, callback: Callable[..., None], *args: object
    ) -> None:
        if handlers:
            raise RuntimeError("signal registration failed")
        register(signum, callback, *args)

    monkeypatch.setattr(loop, "add_signal_handler", fail_second)
    with pytest.raises(RuntimeError, match="signal registration failed"):
        await run_worker()
    assert not handlers


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT])
async def test_signal_during_container_setup_prevents_start(
    handlers: dict[signal.Signals, Callable[[], None]],
    container: MagicMock,
    signum: signal.Signals,
) -> None:
    worker = AsyncMock()
    entered = asyncio.Event()
    resume = asyncio.Event()

    async def get_worker(typ: type) -> AsyncMock:
        entered.set()
        await resume.wait()
        return worker

    container.get.side_effect = get_worker
    task = asyncio.create_task(run_worker())
    await asyncio.wait_for(entered.wait(), 1)
    handlers[signum]()
    resume.set()
    await asyncio.wait_for(task, 1)
    worker.start.assert_not_awaited()
    container.close.assert_awaited_once()
    assert not handlers


async def test_signal_during_worker_start_cancels_setup_and_closes_in_order(
    handlers: dict[signal.Signals, Callable[[], None]],
    container: MagicMock,
) -> None:
    worker = AsyncMock()
    container.get.return_value = worker
    entered = asyncio.Event()
    events: list[str] = []

    async def start() -> None:
        entered.set()
        await asyncio.Event().wait()
        events.append("started")

    worker.start.side_effect = start
    worker.stop.side_effect = lambda: events.append("stopped")
    container.close.side_effect = lambda: events.append("closed")
    task = asyncio.create_task(run_worker())
    await asyncio.wait_for(entered.wait(), 1)
    handlers[signal.SIGTERM]()
    await asyncio.wait_for(task, 1)
    assert events == ["stopped", "closed"]
    assert not handlers


async def test_second_interrupt_escalates_during_cleanup(
    handlers: dict[signal.Signals, Callable[[], None]],
    container: MagicMock,
) -> None:
    worker = AsyncMock()
    container.get.return_value = worker
    running = asyncio.Event()
    stopping = asyncio.Event()
    resume = asyncio.Event()

    async def wait() -> None:
        running.set()
        await asyncio.Event().wait()

    async def stop() -> None:
        stopping.set()
        await resume.wait()

    worker.wait_shutdown.side_effect = wait
    worker.stop.side_effect = stop
    task = asyncio.create_task(run_worker())
    await asyncio.wait_for(running.wait(), 1)
    handlers[signal.SIGINT]()
    await asyncio.wait_for(stopping.wait(), 1)
    try:
        handlers[signal.SIGTERM]()
        with pytest.raises(KeyboardInterrupt):
            handlers[signal.SIGINT]()
    finally:
        resume.set()
        await asyncio.wait_for(task, 1)
    container.close.assert_awaited_once()
    assert not handlers


async def test_external_cancel_is_propagated(
    handlers: dict[signal.Signals, Callable[[], None]],
    container: MagicMock,
) -> None:
    running = asyncio.Event()
    worker = AsyncMock()
    container.get.return_value = worker

    async def wait() -> None:
        running.set()
        await asyncio.Event().wait()

    worker.wait_shutdown.side_effect = wait
    task = asyncio.create_task(run_worker())
    await asyncio.wait_for(running.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 1)
    worker.stop.assert_awaited_once()
    container.close.assert_awaited_once()
    assert not handlers
