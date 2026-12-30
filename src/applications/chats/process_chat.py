import asyncio
import logging

from src.applications.chats.generate_reply import ApplicationReplyGenerate
from src.applications.chats.summarize_chat import ApplicationChatSummarize
from src.repositories.chats.base.enums import TypeJobChat
from src.repositories.chats.base.repository import RepositoryJobsChatBase
from src.utils.fastapi.application import Application

logger = logging.getLogger(__name__)


class ApplicationChatProcess(Application[None, bool]):
    TIMEOUT_RELEASE_SECONDS = 5.0

    def __init__(
        self,
        jobs: RepositoryJobsChatBase,
        reply: ApplicationReplyGenerate,
        summary: ApplicationChatSummarize,
    ) -> None:
        self._jobs = jobs
        self._reply = reply
        self._summary = summary

    async def run(self, data: None = None) -> bool:
        job = await self._jobs.claim_job()
        if job is None:
            return False
        try:
            async with asyncio.timeout(240):
                match job.type_job:
                    case TypeJobChat.GENERATE_REPLY:
                        saved = await self._reply.run(job)
                        if saved is None:
                            await self._jobs.release_job(job)
                    case TypeJobChat.SUMMARIZE_CHAT:
                        has_more = await self._summary.run(job)
                        await self._jobs.release_job(job, has_more=has_more)
        except asyncio.CancelledError:
            # При сбое PostgreSQL захват истечёт сам. Воркер должен завершиться.
            try:
                async with asyncio.timeout(self.TIMEOUT_RELEASE_SECONDS):
                    await self._jobs.release_job(job, is_cancelled=True)
            except Exception as error:
                logger.warning(
                    "Job release failed during cancellation: type_job=%s category=%s",
                    job.type_job,
                    type(error).__name__,
                )
            raise
        except Exception as error:
            logger.warning(
                "Chat processing failed: type_job=%s category=%s",
                job.type_job,
                type(error).__name__,
            )
            await self._jobs.release_job(job, is_failed=True)
        return True
