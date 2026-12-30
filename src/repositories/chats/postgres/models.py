from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Text,
    and_,
    column,
    false,
    func,
    literal,
    or_,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.repositories.chats.base.enums import StatusJobChat, TypeJobChat
from src.utils.postgres.database import Base


class Chat(Base):
    """Один независимый диалог и границы его переписки.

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
        {"comment": "Диалоги владельцев, версии переписки и границы серий сообщений."},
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
    error_last: Mapped[str | None] = mapped_column(
        Text,
        comment="Код ошибки после исчерпания попыток ответа. NULL означает отсутствие окончательной ошибки.",
    )


class JobChat(Base):
    """Запланированная операция над чатом с ограниченным сроком захвата."""

    __tablename__ = "jobs_chat"
    __table_args__ = (
        CheckConstraint(
            column("type_job").in_(list(TypeJobChat)),
            name="ck_jobs_chat_type",
        ),
        CheckConstraint(
            column("status").in_(list(StatusJobChat)),
            name="ck_jobs_chat_status",
        ),
        CheckConstraint(column("count_failures") >= 0, name="ck_jobs_chat_failures"),
        CheckConstraint(
            or_(
                and_(
                    column("status") == StatusJobChat.PROCESSING,
                    column("id_lease").is_not(None),
                    column("datetime_lease_until").is_not(None),
                ),
                and_(
                    column("status") != StatusJobChat.PROCESSING,
                    column("id_lease").is_(None),
                    column("datetime_lease_until").is_(None),
                ),
            ),
            name="ck_jobs_chat_lease",
        ),
        Index(
            "uq_jobs_chat_pending",
            "id_chat",
            "type_job",
            unique=True,
            postgresql_where=column("status") == StatusJobChat.PENDING,
        ),
        Index(
            "uq_jobs_chat_processing",
            "id_chat",
            unique=True,
            postgresql_where=column("status") == StatusJobChat.PROCESSING,
        ),
        Index(
            "ix_jobs_chat_pending",
            "datetime_scheduled",
            postgresql_where=column("status") == StatusJobChat.PENDING,
        ),
        Index(
            "ix_jobs_chat_expiry",
            "datetime_lease_until",
            postgresql_where=column("status") == StatusJobChat.PROCESSING,
        ),
        {
            "comment": "Очередь и история выполнения. Для чата допустима одна ожидающая операция каждого типа и только один выполняемый сценарий."
        },
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        comment="UUID задания. Сохраняется при переносе срока и повторных попытках.",
    )
    id_chat: Mapped[UUID] = mapped_column(
        ForeignKey("chats.id", ondelete="CASCADE"),
        comment="Диалог, к которому относится задание.",
    )
    type_job: Mapped[TypeJobChat] = mapped_column(
        Enum(
            TypeJobChat,
            native_enum=False,
            values_callable=lambda members: [item.value for item in members],
            validate_strings=True,
        ),
        comment="Сценарий генерации ответа или обновления памяти.",
    )
    status: Mapped[StatusJobChat] = mapped_column(
        Enum(
            StatusJobChat,
            native_enum=False,
            values_callable=lambda members: [item.value for item in members],
            validate_strings=True,
        ),
        comment="pending, processing, completed, cancelled или failed. Завершённые строки остаются в истории.",
    )
    version_chat: Mapped[int] = mapped_column(
        BigInteger,
        comment="Версия чата, для которой назначена работа. Более новая реплика делает прежний ответ неактуальным.",
    )
    is_summary_prioritized: Mapped[bool] = mapped_column(
        server_default=false(),
        comment="Сводка с повышенным приоритетом при заполнении от 85% или пропуске истории.",
    )
    datetime_scheduled: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        comment="Не брать задание раньше этого момента. Учитывает серию сообщений и повторы.",
    )
    datetime_started: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Начало последней попытки обработки."
    )
    datetime_finished: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment="Момент завершения, отмены либо исчерпания попыток.",
    )
    id_lease: Mapped[UUID | None] = mapped_column(
        comment="Уникальный идентификатор попытки. Защищает от записи результата старым воркером."
    )
    datetime_lease_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment="Срок захвата. После истечения допускается восстановление задания другим воркером.",
    )
    count_failures: Mapped[int] = mapped_column(
        Integer,
        server_default=literal(0),
        comment="Число ошибок текущей серии попыток. Для каждого задания учитывается независимо.",
    )
