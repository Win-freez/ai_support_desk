from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime

from sqlalchemy import DateTime, MetaData, func
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from src.utils.postgres.settings import SettingsPostgres

metadata = MetaData()
AsyncSessionLocal = async_sessionmaker(class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    """Общая база моделей. Время выставляет PostgreSQL, включая часовой пояс."""

    metadata = metadata
    datetime_created: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        comment="Время создания записи. При последующих изменениях сохраняется.",
    )
    datetime_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
        comment="Время последнего изменения содержимого записи. При создании совпадает с временем создания.",
    )


@asynccontextmanager
async def create_engine_db(
    settings_postgres: SettingsPostgres,
) -> AsyncIterator[AsyncEngine]:
    """Один пул на контейнер Dishka. Закрывается при завершении приложения."""
    engine = create_async_engine(
        settings_postgres.DB_URL,
        hide_parameters=True,
        pool_size=10,
        max_overflow=0,
        pool_pre_ping=True,
    )
    try:
        yield engine
    finally:
        await engine.dispose()


@asynccontextmanager
async def get_session_db(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Выдаёт отдельную сессию на операцию репозитория.

    Нормальный выход фиксирует транзакцию, исключение откатывает её целиком.
    Обработчик возвращает соединение в пул до обращения к языковой модели.
    """
    async with AsyncSessionLocal(bind=engine) as session_db, session_db.begin():
        yield session_db
