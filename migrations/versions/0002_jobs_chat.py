"""Перенос расписания и захватов в транзакционную очередь jobs_chat.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-30 16:35:53.517134

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

chats = sa.table(
    "chats",
    *(
        sa.column(name)
        for name in (
            "id",
            "version",
            "datetime_reply_due",
            "datetime_summary_due",
            "is_summary_urgent",
            "count_failures_reply",
            "count_failures_summary",
        )
    ),
)
jobs = sa.table(
    "jobs_chat",
    *(
        sa.column(name)
        for name in (
            "id",
            "id_chat",
            "type_job",
            "status",
            "version_chat",
            "is_urgent",
            "datetime_scheduled",
            "count_failures",
        )
    ),
)


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "jobs_chat",
        sa.Column(
            "id",
            sa.Uuid(),
            nullable=False,
            comment="UUID задания. Сохраняется при переносе срока и повторных попытках.",
        ),
        sa.Column(
            "id_chat",
            sa.Uuid(),
            nullable=False,
            comment="Диалог, к которому относится задание.",
        ),
        sa.Column(
            "type_job",
            sa.Enum("generate_reply", "summarize_chat", native_enum=False),
            nullable=False,
            comment="Сценарий генерации ответа или обновления памяти.",
        ),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "processing",
                "completed",
                "cancelled",
                "failed",
                native_enum=False,
            ),
            nullable=False,
            comment="pending, processing, completed, cancelled или failed. Завершённые строки остаются в истории.",
        ),
        sa.Column(
            "version_chat",
            sa.BigInteger(),
            nullable=False,
            comment="Версия чата, для которой назначена работа. Более новая реплика делает прежний ответ неактуальным.",
        ),
        sa.Column(
            "is_urgent",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
            comment="Сводка с повышенным приоритетом при заполнении от 85% или пропуске истории.",
        ),
        sa.Column(
            "datetime_scheduled",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="Не брать задание раньше этого момента. Учитывает серию сообщений и повторы.",
        ),
        sa.Column(
            "datetime_started",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Начало последней попытки обработки.",
        ),
        sa.Column(
            "datetime_finished",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Момент завершения, отмены либо исчерпания попыток.",
        ),
        sa.Column(
            "id_lease",
            sa.Uuid(),
            nullable=True,
            comment="Уникальный идентификатор попытки. Защищает от записи результата старым воркером.",
        ),
        sa.Column(
            "datetime_lease_until",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Срок захвата. После истечения допускается восстановление задания другим воркером.",
        ),
        sa.Column(
            "count_failures",
            sa.Integer(),
            server_default=sa.literal(0),
            nullable=False,
            comment="Число ошибок текущей серии попыток. Для каждого задания учитывается независимо.",
        ),
        sa.Column(
            "datetime_created",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
            comment="Время создания записи. При последующих изменениях сохраняется.",
        ),
        sa.Column(
            "datetime_updated",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
            comment="Время последнего изменения содержимого записи. При создании совпадает с временем создания.",
        ),
        sa.CheckConstraint(
            sa.or_(
                sa.and_(
                    sa.column("status") == "processing",
                    sa.column("id_lease").is_not(None),
                    sa.column("datetime_lease_until").is_not(None),
                ),
                sa.and_(
                    sa.column("status") != "processing",
                    sa.column("id_lease").is_(None),
                    sa.column("datetime_lease_until").is_(None),
                ),
            ),
            name="ck_jobs_chat_lease",
        ),
        sa.CheckConstraint(
            sa.column("status").in_(
                ("pending", "processing", "completed", "cancelled", "failed")
            ),
            name="ck_jobs_chat_status",
        ),
        sa.CheckConstraint(
            sa.column("type_job").in_(("generate_reply", "summarize_chat")),
            name="ck_jobs_chat_type",
        ),
        sa.CheckConstraint(
            sa.column("count_failures") >= 0, name="ck_jobs_chat_failures"
        ),
        sa.ForeignKeyConstraint(["id_chat"], ["chats.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        comment="Очередь и история выполнения. Для чата допустима одна ожидающая операция каждого типа и только один выполняемый сценарий.",
    )
    op.create_index(
        "ix_jobs_chat_expiry",
        "jobs_chat",
        ["datetime_lease_until"],
        unique=False,
        postgresql_where=sa.column("status") == "processing",
    )
    op.create_index(
        "ix_jobs_chat_pending",
        "jobs_chat",
        ["datetime_scheduled"],
        unique=False,
        postgresql_where=sa.column("status") == "pending",
    )
    op.create_index(
        "uq_jobs_chat_pending",
        "jobs_chat",
        ["id_chat", "type_job"],
        unique=True,
        postgresql_where=sa.column("status") == "pending",
    )
    op.create_index(
        "uq_jobs_chat_processing",
        "jobs_chat",
        ["id_chat"],
        unique=True,
        postgresql_where=sa.column("status") == "processing",
    )
    # Старые обработчики останавливают перед миграцией. Выданные задания
    # переносятся как ожидающие, прежние UUID захватов больше не действуют.
    for kind, due, failures, urgent in (
        (
            "generate_reply",
            chats.c.datetime_reply_due,
            chats.c.count_failures_reply,
            sa.false(),
        ),
        (
            "summarize_chat",
            chats.c.datetime_summary_due,
            chats.c.count_failures_summary,
            chats.c.is_summary_urgent,
        ),
    ):
        op.execute(
            jobs.insert().from_select(
                [
                    "id",
                    "id_chat",
                    "type_job",
                    "status",
                    "version_chat",
                    "is_urgent",
                    "datetime_scheduled",
                    "count_failures",
                ],
                sa.select(
                    sa.func.gen_random_uuid(),
                    chats.c.id,
                    sa.literal(kind),
                    sa.literal("pending"),
                    chats.c.version,
                    urgent,
                    due,
                    failures,
                ).where(due.is_not(None)),
            )
        )
    op.drop_index(
        op.f("ix_chats_reply_due"),
        table_name="chats",
        postgresql_where=sa.column("datetime_reply_due").is_not(None),
    )
    op.drop_index(
        op.f("ix_chats_summary_due"),
        table_name="chats",
        postgresql_where=sa.column("datetime_summary_due").is_not(None),
    )
    op.create_table_comment(
        "chats",
        "Диалоги владельцев, версии переписки и границы серий сообщений.",
        existing_comment="Диалоги владельцев. Каждая строка задаёт границу истории, памяти и очереди обработки одного чата.",
        schema=None,
    )
    op.drop_column("chats", "datetime_lease_until")
    op.drop_column("chats", "datetime_summary_due")
    op.drop_column("chats", "id_lease")
    op.drop_column("chats", "count_failures_summary")
    op.drop_column("chats", "datetime_reply_due")
    op.drop_column("chats", "count_failures_reply")
    op.drop_column("chats", "is_summary_urgent")


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column(
        "chats",
        sa.Column(
            "is_summary_urgent",
            sa.BOOLEAN(),
            server_default=sa.false(),
            autoincrement=False,
            nullable=False,
            comment="Приоритет обновления памяти перед очередным ответом, если история приблизилась к лимиту контекста.",
        ),
    )
    op.add_column(
        "chats",
        sa.Column(
            "count_failures_reply",
            sa.INTEGER(),
            server_default=sa.literal(0),
            autoincrement=False,
            nullable=False,
            comment="Число неудачных попыток ответа на текущую серию. Сбрасывается при новом сообщении, успехе или ручном повторе.",
        ),
    )
    op.add_column(
        "chats",
        sa.Column(
            "datetime_reply_due",
            postgresql.TIMESTAMP(timezone=True),
            autoincrement=False,
            nullable=True,
            comment="Момент, с которого разрешено формировать ответ. Учитывает паузу в переписке, максимум ожидания и повторные попытки.",
        ),
    )
    op.add_column(
        "chats",
        sa.Column(
            "count_failures_summary",
            sa.INTEGER(),
            server_default=sa.literal(0),
            autoincrement=False,
            nullable=False,
            comment="Число неудачных обновлений сводки. Отдельный счётчик сохраняет возможность отвечать при сбое суммаризации.",
        ),
    )
    op.add_column(
        "chats",
        sa.Column(
            "id_lease",
            sa.UUID(),
            autoincrement=False,
            nullable=True,
            comment="Идентификатор текущего захвата задания. Только его владелец может зафиксировать результат или освободить задание.",
        ),
    )
    op.add_column(
        "chats",
        sa.Column(
            "datetime_summary_due",
            postgresql.TIMESTAMP(timezone=True),
            autoincrement=False,
            nullable=True,
            comment="Время следующего обновления памяти. NULL означает отсутствие запланированной суммаризации.",
        ),
    )
    op.add_column(
        "chats",
        sa.Column(
            "datetime_lease_until",
            postgresql.TIMESTAMP(timezone=True),
            autoincrement=False,
            nullable=True,
            comment="Конец срока захвата. После него другой обработчик может забрать задание, если предыдущий не завершился.",
        ),
    )
    op.create_table_comment(
        "chats",
        "Диалоги владельцев. Каждая строка задаёт границу истории, памяти и очереди обработки одного чата.",
        existing_comment="Диалоги владельцев, версии переписки и границы серий сообщений.",
        schema=None,
    )
    op.create_index(
        op.f("ix_chats_summary_due"),
        "chats",
        ["datetime_summary_due"],
        unique=False,
        postgresql_where=sa.column("datetime_summary_due").is_not(None),
    )
    op.create_index(
        op.f("ix_chats_reply_due"),
        "chats",
        ["datetime_reply_due"],
        unique=False,
        postgresql_where=sa.column("datetime_reply_due").is_not(None),
    )
    # При откате незавершённые задания возвращаются в поля чата.
    for kind, due, failures in (
        ("generate_reply", "datetime_reply_due", "count_failures_reply"),
        ("summarize_chat", "datetime_summary_due", "count_failures_summary"),
    ):
        values = {due: jobs.c.datetime_scheduled, failures: jobs.c.count_failures}
        if kind == "summarize_chat":
            values["is_summary_urgent"] = jobs.c.is_urgent
        op.execute(
            chats.update()
            .where(
                jobs.c.id_chat == chats.c.id,
                jobs.c.type_job == kind,
                jobs.c.status.in_(("pending", "processing")),
                # Если поступило уточнение, прежняя попытка ответа устарела.
                sa.or_(
                    jobs.c.type_job == "summarize_chat",
                    jobs.c.version_chat == chats.c.version,
                ),
            )
            .values(**values)
        )
    op.drop_index(
        "uq_jobs_chat_processing",
        table_name="jobs_chat",
        postgresql_where=sa.column("status") == "processing",
    )
    op.drop_index(
        "uq_jobs_chat_pending",
        table_name="jobs_chat",
        postgresql_where=sa.column("status") == "pending",
    )
    op.drop_index(
        "ix_jobs_chat_pending",
        table_name="jobs_chat",
        postgresql_where=sa.column("status") == "pending",
    )
    op.drop_index(
        "ix_jobs_chat_expiry",
        table_name="jobs_chat",
        postgresql_where=sa.column("status") == "processing",
    )
    op.drop_table("jobs_chat")
