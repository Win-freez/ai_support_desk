from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Text,
    column,
    func,
    literal,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.utils.postgres.database import Base


class MemoryChat(Base):
    """Последний успешно проверенный снимок памяти одного чата.

    Сводка и факты меняются одной операцией. Номер версии защищает снимок от
    конкурентной перезаписи, а seq_summarized отделяет архив от свежего диалога.
    """

    __tablename__ = "memory_chat"
    __table_args__ = (
        CheckConstraint(
            func.jsonb_typeof(column("facts")) == "array", name="ck_memory_chat_facts"
        ),
        {
            "comment": "Актуальная память чата. Создаётся при первой успешной суммаризации. Полная история остаётся в messages_chat."
        },
    )

    id_chat: Mapped[UUID] = mapped_column(
        ForeignKey("chats.id", ondelete="CASCADE"),
        primary_key=True,
        comment="Одновременно первичный и внешний ключ. Чат может иметь максимум один снимок памяти.",
    )
    summary: Mapped[str] = mapped_column(
        Text,
        server_default=literal(""),
        comment="Краткое содержание обработанной переписки, выполненные действия и нерешённые вопросы.",
    )
    facts: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        server_default=literal("[]"),
        comment="Массив проверенных фактов. У каждого указаны key, value, seq_source и datetime_source исходной реплики пользователя.",
    )
    seq_summarized: Mapped[int] = mapped_column(
        BigInteger,
        server_default=literal(0),
        comment="Номер последнего сообщения, включённого в сводку. Свежая история начинается со следующего номера.",
    )
    version: Mapped[int] = mapped_column(
        BigInteger,
        server_default=literal(0),
        comment="Версия снимка памяти. Растёт на единицу после успешной обработки всего фрагмента, независимо от версии чата.",
    )
