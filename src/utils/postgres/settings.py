from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class SettingsPostgres(BaseSettings):
    """Параметры подключения к PostgreSQL для API, обработчиков и Alembic."""

    model_config = SettingsConfigDict(frozen=True, hide_input_in_errors=True)

    POSTGRES_HOST: str = Field(min_length=1)
    POSTGRES_PORT: int = Field(ge=1, le=65535)
    POSTGRES_USER: str = Field(min_length=1)
    POSTGRES_PASSWORD: str = Field(min_length=1, repr=False, exclude=True)
    POSTGRES_DB: str = Field(min_length=1)

    @property
    def DB_URL(self) -> str:
        """URL для asyncpg. SQLAlchemy экранирует спецсимволы в логине и пароле."""
        return URL.create(
            "postgresql+asyncpg",
            username=self.POSTGRES_USER,
            password=self.POSTGRES_PASSWORD,
            host=self.POSTGRES_HOST,
            port=self.POSTGRES_PORT,
            database=self.POSTGRES_DB,
        ).render_as_string(hide_password=False)
