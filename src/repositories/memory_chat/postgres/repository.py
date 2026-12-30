from datetime import datetime
from uuid import UUID

from sqlalchemy import Table, and_, func, literal, select
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncEngine

from src.repositories.memory_chat.base.dtos import DTOFact, DTOMemory
from src.repositories.memory_chat.base.repository import RepositoryMemoryChatBase
from src.repositories.memory_chat.postgres.models import MemoryChat
from src.utils.postgres.database import get_session_db


class RepositoryMemoryChatPostgres(RepositoryMemoryChatBase):
    def __init__(
        self, engine: AsyncEngine, table_chats: Table, table_jobs: Table
    ) -> None:
        self._table_jobs = table_jobs
        self._table_chats = table_chats
        self._engine = engine

    async def get_memory(self, id_user: str, id_chat: UUID) -> DTOMemory:
        query = (
            select(MemoryChat)
            .join(self._table_chats, self._table_chats.c.id == MemoryChat.id_chat)
            .where(
                self._table_chats.c.id == id_chat,
                self._table_chats.c.id_user == id_user,
            )
        )
        async with get_session_db(self._engine) as session_db:
            row = await session_db.scalar(query)
        if row is None:
            return DTOMemory()
        facts = tuple(
            DTOFact(
                f["key"],
                f["value"],
                f["seq_source"],
                datetime.fromisoformat(f["datetime_source"]),
            )
            for f in row.facts
        )
        return DTOMemory(row.summary, facts, row.seq_summarized, row.version)

    async def save_memory(
        self, id_user: str, id_chat: UUID, id_lease: UUID, memory: DTOMemory
    ) -> bool:
        facts = [
            {
                "key": f.key,
                "value": f.value,
                "seq_source": f.seq_source,
                "datetime_source": f.datetime_source.isoformat(),
            }
            for f in memory.facts
        ]
        source = select(
            self._table_chats.c.id,
            literal(memory.summary),
            literal(facts, type_=JSONB),
            literal(memory.seq_summarized),
            literal(memory.version),
        ).where(
            self._table_chats.c.id_user == id_user,
            self._table_chats.c.id == id_chat,
            self._table_chats.c.seq_answered >= memory.seq_summarized,
        )
        statement = insert(MemoryChat).from_select(
            ["id_chat", "summary", "facts", "seq_summarized", "version"], source
        )
        new = statement.excluded
        query = statement.on_conflict_do_update(
            index_elements=[MemoryChat.id_chat],
            set_={
                "summary": new.summary,
                "facts": new.facts,
                "seq_summarized": new.seq_summarized,
                "version": new.version,
                "datetime_updated": func.now(),
            },
            where=and_(
                MemoryChat.version == new.version - 1,
                MemoryChat.seq_summarized < new.seq_summarized,
            ),
        ).returning(MemoryChat.id_chat)
        async with get_session_db(self._engine) as session_db:
            jobs = self._table_jobs.c
            lease = (
                select(jobs.id)
                .where(
                    jobs.id_chat == id_chat,
                    jobs.id_lease == id_lease,
                    jobs.datetime_lease_until > func.now(),
                )
                .with_for_update()
            )
            if await session_db.scalar(lease) is None:
                return False
            return await session_db.scalar(query) is not None
