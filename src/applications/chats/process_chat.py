import asyncio
import logging

from src.applications.chats.generate_reply import ApplicationReplyGenerate
from src.applications.chats.summarize_chat import ApplicationChatSummarize
from src.repositories.chats.base.repository import RepositoryChatsBase
from src.utils.fastapi.application import Application

logger = logging.getLogger(__name__)


class ApplicationChatProcess(Application[None, bool]):
    TIMEOUT_RELEASE_SECONDS = 5.0

    def __init__(
        self,
        chats: RepositoryChatsBase,
        reply: ApplicationReplyGenerate,
        summary: ApplicationChatSummarize,
    ) -> None:
        self._chats = chats
        self._reply = reply
        self._summary = summary

    async def run(self, data: None = None) -> bool:
        job = await self._chats.claim_job()
        if job is None:
            return False
        try:
            async with asyncio.timeout(240):
                if job.is_summary:
                    has_more = await self._summary.run(job)
                    await self._chats.release_job(job, has_more=has_more)
                elif await self._reply.run(job) is None:
                    await self._chats.release_job(job)
        except asyncio.CancelledError:
            # При сбое PostgreSQL захват истечёт сам. Воркер должен завершиться.
            try:
                async with asyncio.timeout(self.TIMEOUT_RELEASE_SECONDS):
                    await self._chats.release_job(job, has_more=job.is_summary)
            except Exception as error:
                logger.warning(
                    "Job release failed during cancellation: summary=%s category=%s",
                    job.is_summary,
                    type(error).__name__,
                )
            raise
        except Exception as error:
            logger.warning(
                "Chat processing failed: summary=%s category=%s",
                job.is_summary,
                type(error).__name__,
            )
            await self._chats.release_job(job, is_failed=True)
        return True
