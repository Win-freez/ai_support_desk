from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    Text,
    column,
    false,
    func,
    literal,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.utils.postgres.database import Base


class Chat(Base):
    """Один независимый диалог и состояние его фоновых заданий.

    Версия чата совпадает с последним сохранённым номером сообщения. Пока
    version больше seq_answered, у пользователя есть реплики без ответа.
    Выдача задания и повторные попытки не меняют порядок чатов в списке.
    """

    __tablename__ = "chats"
    __table_args__ = (
        CheckConstraint(func.btrim(column("id_user")) != "", name="ck_chats_id_user"),
        CheckConstraint(
            column("seq_answered").between(0, column("version")),
            name="ck_chats_seq_answered",
        ),
        Index("ix_chats_owner_updated", "id_user", column("datetime_updated").desc()),
        Index(
            "ix_chats_reply_due",
            "datetime_reply_due",
            postgresql_where=column("datetime_reply_due").is_not(None),
        ),
        Index(
            "ix_chats_summary_due",
            "datetime_summary_due",
            postgresql_where=column("datetime_summary_due").is_not(None),
        ),
        {
            "comment": "Диалоги владельцев. Каждая строка задаёт границу истории, памяти и очереди обработки одного чата."
        },
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        comment="Постоянный UUID чата. Используется для привязки сообщений и единственной актуальной сводки.",
    )
    id_user: Mapped[str] = mapped_column(
        Text,
        comment="Идентификатор владельца из авторизации. Доступ к чату проверяется по паре id_user и id.",
    )
    title: Mapped[str] = mapped_column(
        Text,
        comment="Название в списке диалогов пользователя. Совпадающие названия допустимы.",
    )
    version: Mapped[int] = mapped_column(
        BigInteger,
        server_default=literal(0),
        comment="Номер последней реплики. Увеличивается при каждой вставке сообщения и защищает от записи устаревшего ответа.",
    )
    seq_answered: Mapped[int] = mapped_column(
        BigInteger,
        server_default=literal(0),
        comment="Номер последнего ответа ассистента. Реплики с большими номерами составляют ожидающую серию.",
    )
    datetime_pending_from: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment="Начало серии сообщений без ответа. От него рассчитывается предельный срок ожидания новых реплик.",
    )
    datetime_reply_due: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment="Момент, с которого разрешено формировать ответ. Учитывает паузу в переписке, максимум ожидания и повторные попытки.",
    )
    datetime_summary_due: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment="Время следующего обновления памяти. NULL означает отсутствие запланированной суммаризации.",
    )
    is_summary_urgent: Mapped[bool] = mapped_column(
        server_default=false(),
        comment="Приоритет обновления памяти перед очередным ответом, если история приблизилась к лимиту контекста.",
    )
    id_lease: Mapped[UUID | None] = mapped_column(
        comment="Идентификатор текущего захвата задания. Только его владелец может зафиксировать результат или освободить задание."
    )
    datetime_lease_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment="Конец срока захвата. После него другой обработчик может забрать задание, если предыдущий не завершился.",
    )
    count_failures_reply: Mapped[int] = mapped_column(
        Integer,
        server_default=literal(0),
        comment="Число неудачных попыток ответа на текущую серию. Сбрасывается при новом сообщении, успехе или ручном повторе.",
    )
    count_failures_summary: Mapped[int] = mapped_column(
        Integer,
        server_default=literal(0),
        comment="Число неудачных обновлений сводки. Отдельный счётчик сохраняет возможность отвечать при сбое суммаризации.",
    )
    error_last: Mapped[str | None] = mapped_column(
        Text,
        comment="Код ошибки после исчерпания попыток ответа. NULL означает отсутствие окончательной ошибки.",
    )
