from typing import Literal
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Integer,
    Text,
    UniqueConstraint,
    column,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.utils.postgres.database import Base


class MessageChat(Base):
    """Исходная реплика. Объединение серии и суммаризация сохраняют все строки.

    Уникальная пара id_chat и seq задаёт порядок чтения. Второе ограничение
    уникальности защищает от повторной доставки в пределах конкретного чата.
    """

    __tablename__ = "messages_chat"
    __table_args__ = (
        CheckConstraint(column("seq") > 0, name="ck_messages_chat_seq"),
        CheckConstraint(
            column("role").in_(("user", "assistant", "operator", "tool")),
            name="ck_messages_chat_role",
        ),
        CheckConstraint(
            func.btrim(column("content")) != "", name="ck_messages_chat_content"
        ),
        CheckConstraint(
            column("count_tokens") >= 0, name="ck_messages_chat_count_tokens"
        ),
        UniqueConstraint("id_chat", "seq", name="uq_messages_chat_seq"),
        UniqueConstraint(
            "id_chat", "id_message_external", name="uq_messages_chat_external"
        ),
        {
            "comment": "Полная история чатов в порядке сохранения. Удаление чата каскадно удаляет его сообщения."
        },
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        comment="Внутренний UUID сообщения. Повторная доставка с тем же внешним ID возвращает исходную запись.",
    )
    id_chat: Mapped[UUID] = mapped_column(
        ForeignKey("chats.id", ondelete="CASCADE"),
        comment="Диалог, в котором сохранена реплика. Номера сообщений и внешние ID уникальны только внутри него.",
    )
    seq: Mapped[int] = mapped_column(
        BigInteger,
        comment="Порядковый номер с единицы внутри чата. Используется для пагинации и ссылок из памяти.",
    )
    role: Mapped[Literal["user", "assistant", "operator", "tool"]] = mapped_column(
        Text,
        comment="Источник текста. user — клиент, assistant — модель, operator — сотрудник, tool — инструмент.",
    )
    content: Mapped[str] = mapped_column(
        Text, comment="Полный текст сообщения до отбора контекста и суммаризации."
    )
    count_tokens: Mapped[int] = mapped_column(
        Integer,
        comment="Локальная оценка размера реплики или расход токенов ответа по данным провайдера. Итоговый запрос пересчитывается отдельно.",
    )
    id_message_external: Mapped[str | None] = mapped_column(
        Text,
        comment="Идентификатор отправителя для защиты от дублей. Если отсутствует, одинаковые тексты сохраняются как отдельные сообщения.",
    )
