import asyncio
from unittest.mock import Mock, create_autospec
from uuid import uuid4

import pytest

from src.applications.chats import (
    ApplicationChatProcess,
    ApplicationChatSummarize,
    ApplicationReplyGenerate,
)
from src.repositories.chats.base.dtos import DTOChat, DTOJob
from src.repositories.chats.base.repository import RepositoryChatsBase


@pytest.mark.parametrize("is_summary", [False, True])
@pytest.mark.parametrize("result_release", ["success", "failure", "timeout"])
async def test_cancellation_survives_job_release(
    is_summary: bool, result_release: str
) -> None:
    job = DTOJob(chat=Mock(spec=DTOChat), id_lease=uuid4(), is_summary=is_summary)
    chats = create_autospec(RepositoryChatsBase, instance=True)
    chats.claim_job.return_value = job
    if result_release == "failure":
        chats.release_job.side_effect = ConnectionError("Database unavailable")
    elif result_release == "timeout":

        async def stall_release(job: DTOJob, *, has_more: bool) -> None:
            await asyncio.Event().wait()

        chats.release_job.side_effect = stall_release
    reply = create_autospec(ApplicationReplyGenerate, instance=True)
    summary = create_autospec(ApplicationChatSummarize, instance=True)
    started = asyncio.Event()

    async def wait_for_cancellation(job: DTOJob) -> None:
        started.set()
        await asyncio.Event().wait()

    (summary if is_summary else reply).run.side_effect = wait_for_cancellation
    process = ApplicationChatProcess(chats, reply, summary)
    process.TIMEOUT_RELEASE_SECONDS = 0.01
    task = asyncio.create_task(process.run())
    await asyncio.wait_for(started.wait(), timeout=1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, timeout=1)
    chats.release_job.assert_awaited_once_with(job, has_more=is_summary)
