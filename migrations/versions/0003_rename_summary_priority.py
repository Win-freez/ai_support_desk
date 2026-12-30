"""Уточнить название признака приоритета сводки перед ответом."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("jobs_chat", "is_urgent", new_column_name="is_summary_prioritized")


def downgrade() -> None:
    op.alter_column("jobs_chat", "is_summary_prioritized", new_column_name="is_urgent")
