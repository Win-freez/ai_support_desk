import asyncio
from unittest.mock import Mock, create_autospec
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from src.applications.chats import (
    ApplicationChatProcess,
    ApplicationChatSummarize,
    ApplicationReplyGenerate,
)
from src.ioc.container import create_container_configured
from src.ioc.settings import SettingsChats
from src.main import create_app
from src.repositories.chats.base.dtos import DTOChat, DTOJob
from src.repositories.chats.base.enums import TypeJobChat
from src.repositories.chats.base.repository import RepositoryJobsChatBase
from src.worker import create_worker


@pytest.mark.parametrize("is_summary", [False, True])
@pytest.mark.parametrize("result_release", ["success", "failure", "timeout"])
async def test_cancellation_survives_job_release(
    is_summary: bool, result_release: str
) -> None:
    job = DTOJob(
        chat=Mock(spec=DTOChat),
        id_lease=uuid4(),
        id=uuid4(),
        type_job=TypeJobChat.SUMMARIZE_CHAT
        if is_summary
        else TypeJobChat.GENERATE_REPLY,
    )
    jobs = create_autospec(RepositoryJobsChatBase, instance=True)
    jobs.claim_job.return_value = job
    if result_release == "failure":
        jobs.release_job.side_effect = ConnectionError("Database unavailable")
    elif result_release == "timeout":

        async def stall_release(job: DTOJob, *, is_cancelled: bool) -> None:
            await asyncio.Event().wait()

        jobs.release_job.side_effect = stall_release
    reply = create_autospec(ApplicationReplyGenerate, instance=True)
    summary = create_autospec(ApplicationChatSummarize, instance=True)
    started = asyncio.Event()

    async def wait_for_cancellation(job: DTOJob) -> None:
        started.set()
        await asyncio.Event().wait()

    (summary if is_summary else reply).run.side_effect = wait_for_cancellation
    process = ApplicationChatProcess(jobs, reply, summary)
    process.TIMEOUT_RELEASE_SECONDS = 0.01
    task = asyncio.create_task(process.run())
    await asyncio.wait_for(started.wait(), timeout=1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, timeout=1)
    jobs.release_job.assert_awaited_once_with(job, is_cancelled=True)


@pytest.mark.usefixtures("database")
@pytest.mark.parametrize("is_cleanup_failed", [False, True])
async def test_worker_stops_tasks_before_disposing_shared_engine(
    monkeypatch: pytest.MonkeyPatch,
    is_cleanup_failed: bool,
) -> None:
    monkeypatch.setenv("DESK_WORKERS", "2")
    started = asyncio.Event()
    processes: list[ApplicationChatProcess] = []
    stopped = []

    async def run_process(self: ApplicationChatProcess) -> bool:
        processes.append(self)
        if len(processes) == 1:
            return True
        if len(processes) > 3:
            # Не даём ошибочной повторной попытке заблокировать сам тест.
            raise asyncio.CancelledError
        if len(processes) == 3:
            started.set()
        try:
            await asyncio.Event().wait()
            return False
        finally:
            stopped.append(engine.pool)
            if is_cleanup_failed:
                raise ConnectionError("Connection lost while closing the session")

    monkeypatch.setattr(ApplicationChatProcess, "run", run_process)
    container = create_container_configured(SettingsChats())
    async with asyncio.timeout(3), create_worker(container) as worker:
        engine = await container.get(AsyncEngine)
        pool = engine.pool
        await asyncio.wait_for(started.wait(), timeout=2)
        assert len(set(processes)) == 3
        assert worker.is_running
    assert len(processes) == 3
    assert not worker.is_running
    assert stopped == [pool, pool]
    assert engine.pool is not pool


@pytest.mark.usefixtures("database")
async def test_worker_exits_when_consumer_stops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def exit_worker(self: ApplicationChatProcess) -> bool:
        raise asyncio.CancelledError

    monkeypatch.setattr(ApplicationChatProcess, "run", exit_worker)
    async with create_worker(create_container_configured(SettingsChats())) as worker:
        with pytest.raises(RuntimeError, match="stopped unexpectedly"):
            await asyncio.wait_for(worker.wait_shutdown(asyncio.Event()), timeout=3)


@pytest.mark.usefixtures("database")
async def test_lifespan_closes_container_when_policy_is_invalid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DESK_CONTEXT_WINDOW", "1")
    app = create_app()
    engine = await app.state.dishka_container.get(AsyncEngine)
    pool = engine.pool
    with pytest.raises(ValueError, match="No input budget"):
        async with app.router.lifespan_context(app):
            pytest.fail("Startup must validate the worker dependencies")
    assert engine.pool is not pool
