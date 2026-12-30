"""Создать чаты, историю сообщений и сводки с фактами."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "chats",
        sa.Column(
            "id",
            sa.Uuid(),
            nullable=False,
            comment="Постоянный UUID чата. Используется для привязки сообщений и единственной актуальной сводки.",
        ),
        sa.Column(
            "id_user",
            sa.Text(),
            nullable=False,
            comment="Идентификатор владельца из авторизации. Доступ к чату проверяется по паре id_user и id.",
        ),
        sa.Column(
            "title",
            sa.Text(),
            nullable=False,
            comment="Название в списке диалогов пользователя. Совпадающие названия допустимы.",
        ),
        sa.Column(
            "version",
            sa.BigInteger(),
            server_default=sa.literal(0),
            nullable=False,
            comment="Номер последней реплики. Увеличивается при каждой вставке сообщения и защищает от записи устаревшего ответа.",
        ),
        sa.Column(
            "seq_answered",
            sa.BigInteger(),
            server_default=sa.literal(0),
            nullable=False,
            comment="Номер последнего ответа ассистента. Реплики с большими номерами составляют ожидающую серию.",
        ),
        sa.Column(
            "datetime_pending_from",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Начало серии сообщений без ответа. От него рассчитывается предельный срок ожидания новых реплик.",
        ),
        sa.Column(
            "datetime_reply_due",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Момент, с которого разрешено формировать ответ. Учитывает паузу в переписке, максимум ожидания и повторные попытки.",
        ),
        sa.Column(
            "datetime_summary_due",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Время следующего обновления памяти. NULL означает отсутствие запланированной суммаризации.",
        ),
        sa.Column(
            "is_summary_urgent",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
            comment="Приоритет обновления памяти перед очередным ответом, если история приблизилась к лимиту контекста.",
        ),
        sa.Column(
            "id_lease",
            sa.Uuid(),
            nullable=True,
            comment="Идентификатор текущего захвата задания. Только его владелец может зафиксировать результат или освободить задание.",
        ),
        sa.Column(
            "datetime_lease_until",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Конец срока захвата. После него другой обработчик может забрать задание, если предыдущий не завершился.",
        ),
        sa.Column(
            "count_failures_reply",
            sa.Integer(),
            server_default=sa.literal(0),
            nullable=False,
            comment="Число неудачных попыток ответа на текущую серию. Сбрасывается при новом сообщении, успехе или ручном повторе.",
        ),
        sa.Column(
            "count_failures_summary",
            sa.Integer(),
            server_default=sa.literal(0),
            nullable=False,
            comment="Число неудачных обновлений сводки. Отдельный счётчик сохраняет возможность отвечать при сбое суммаризации.",
        ),
        sa.Column(
            "error_last",
            sa.Text(),
            nullable=True,
            comment="Код ошибки после исчерпания попыток ответа. NULL означает отсутствие окончательной ошибки.",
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
            sa.func.btrim(sa.column("id_user")) != "", name="ck_chats_id_user"
        ),
        sa.CheckConstraint(
            sa.column("seq_answered").between(0, sa.column("version")),
            name="ck_chats_seq_answered",
        ),
        sa.PrimaryKeyConstraint("id"),
        comment="Диалоги владельцев. Каждая строка задаёт границу истории, памяти и очереди обработки одного чата.",
    )
    op.create_index(
        "ix_chats_owner_updated",
        "chats",
        ["id_user", sa.column("datetime_updated").desc()],
        unique=False,
    )
    op.create_index(
        "ix_chats_reply_due",
        "chats",
        ["datetime_reply_due"],
        unique=False,
        postgresql_where=sa.column("datetime_reply_due").is_not(None),
    )
    op.create_index(
        "ix_chats_summary_due",
        "chats",
        ["datetime_summary_due"],
        unique=False,
        postgresql_where=sa.column("datetime_summary_due").is_not(None),
    )
    op.create_table(
        "memory_chat",
        sa.Column(
            "id_chat",
            sa.Uuid(),
            nullable=False,
            comment="Одновременно первичный и внешний ключ. Чат может иметь максимум один снимок памяти.",
        ),
        sa.Column(
            "summary",
            sa.Text(),
            server_default=sa.literal(""),
            nullable=False,
            comment="Краткое содержание обработанной переписки, выполненные действия и нерешённые вопросы.",
        ),
        sa.Column(
            "facts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.literal("[]"),
            nullable=False,
            comment="Массив проверенных фактов. У каждого указаны key, value, seq_source и datetime_source исходной реплики пользователя.",
        ),
        sa.Column(
            "seq_summarized",
            sa.BigInteger(),
            server_default=sa.literal(0),
            nullable=False,
            comment="Номер последнего сообщения, включённого в сводку. Свежая история начинается со следующего номера.",
        ),
        sa.Column(
            "version",
            sa.BigInteger(),
            server_default=sa.literal(0),
            nullable=False,
            comment="Версия снимка памяти. Растёт на единицу после успешной обработки всего фрагмента, независимо от версии чата.",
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
            sa.func.jsonb_typeof(sa.column("facts")) == "array",
            name="ck_memory_chat_facts",
        ),
        sa.ForeignKeyConstraint(["id_chat"], ["chats.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id_chat"),
        comment="Актуальная память чата. Создаётся при первой успешной суммаризации. Полная история остаётся в messages_chat.",
    )
    op.create_table(
        "messages_chat",
        sa.Column(
            "id",
            sa.Uuid(),
            nullable=False,
            comment="Внутренний UUID сообщения. Повторная доставка с тем же внешним ID возвращает исходную запись.",
        ),
        sa.Column(
            "id_chat",
            sa.Uuid(),
            nullable=False,
            comment="Диалог, в котором сохранена реплика. Номера сообщений и внешние ID уникальны только внутри него.",
        ),
        sa.Column(
            "seq",
            sa.BigInteger(),
            nullable=False,
            comment="Порядковый номер с единицы внутри чата. Используется для пагинации и ссылок из памяти.",
        ),
        sa.Column(
            "role",
            sa.Text(),
            nullable=False,
            comment="Источник текста. user — клиент, assistant — модель, operator — сотрудник, tool — инструмент.",
        ),
        sa.Column(
            "content",
            sa.Text(),
            nullable=False,
            comment="Полный текст сообщения до отбора контекста и суммаризации.",
        ),
        sa.Column(
            "count_tokens",
            sa.Integer(),
            nullable=False,
            comment="Локальная оценка размера реплики или расход токенов ответа по данным провайдера. Итоговый запрос пересчитывается отдельно.",
        ),
        sa.Column(
            "id_message_external",
            sa.Text(),
            nullable=True,
            comment="Идентификатор отправителя для защиты от дублей. Если отсутствует, одинаковые тексты сохраняются как отдельные сообщения.",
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
            sa.func.btrim(sa.column("content")) != "", name="ck_messages_chat_content"
        ),
        sa.CheckConstraint(
            sa.column("role").in_(("user", "assistant", "operator", "tool")),
            name="ck_messages_chat_role",
        ),
        sa.CheckConstraint(
            sa.column("count_tokens") >= 0, name="ck_messages_chat_count_tokens"
        ),
        sa.CheckConstraint(sa.column("seq") > 0, name="ck_messages_chat_seq"),
        sa.ForeignKeyConstraint(["id_chat"], ["chats.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "id_chat", "id_message_external", name="uq_messages_chat_external"
        ),
        sa.UniqueConstraint("id_chat", "seq", name="uq_messages_chat_seq"),
        comment="Полная история чатов в порядке сохранения. Удаление чата каскадно удаляет его сообщения.",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("messages_chat")
    op.drop_table("memory_chat")
    op.drop_index(
        "ix_chats_summary_due",
        table_name="chats",
        postgresql_where=sa.column("datetime_summary_due").is_not(None),
    )
    op.drop_index(
        "ix_chats_reply_due",
        table_name="chats",
        postgresql_where=sa.column("datetime_reply_due").is_not(None),
    )
    op.drop_index("ix_chats_owner_updated", table_name="chats")
    op.drop_table("chats")
