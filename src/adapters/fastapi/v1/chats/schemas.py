from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from src.repositories.chats.base.dtos import DTOChat


class BodyRequestChatCreate(BaseModel):
    title: str = Field(
        default="Новый чат",
        min_length=1,
        max_length=200,
        description="Название в списке чатов. Пробелы по краям удаляются.",
        examples=["Ошибка входа в аккаунт"],
    )


class ResponseChat(BaseModel):
    id: UUID = Field(description="Идентификатор чата для запросов к его истории.")
    title: str = Field(description="Название чата.")
    status: str = Field(
        description=(
            "Состояние ответа. `ready` — нет ожидающих сообщений, "
            "`pending` — ответ ожидается, `failed` — попытки генерации исчерпаны."
        )
    )
    version: int = Field(
        description="Номер последнего сообщения в чате. У пустого чата равен нулю."
    )
    datetime_updated: datetime = Field(
        description="Время последнего изменения чата с указанием часового пояса."
    )

    @classmethod
    def create_from_chat(cls, chat: DTOChat) -> "ResponseChat":
        return cls(
            id=chat.id,
            title=chat.title,
            status=chat.status,
            version=chat.version,
            datetime_updated=chat.datetime_updated,
        )


class BodyRequestMessageCreate(BaseModel):
    content: str = Field(
        min_length=1,
        max_length=65536,
        description=(
            "Текст пользователя. Строка из одних пробелов недопустима. "
            "Сервис также проверяет бюджет токенов всей серии сообщений."
        ),
        examples=["При входе вижу ошибку 403."],
    )
    id_message_external: str | None = Field(
        validation_alias=AliasChoices("id_message_external", "external_message_id"),
        default=None,
        min_length=1,
        max_length=128,
        description=(
            "Идентификатор сообщения у отправителя, уникальный внутри чата. "
            "При повторной доставке того же сообщения передайте прежнее значение."
        ),
    )


class ResponseMessage(BaseModel):
    """Отдельная запись истории. Одна серия реплик может получить один общий ответ."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(description="Уникальный идентификатор сохранённой записи.")
    id_chat: UUID = Field(description="Чат, в котором находится эта реплика.")
    seq: int = Field(
        description="Номер сообщения внутри чата, начиная с 1. Используйте как значение after при чтении следующей страницы."
    )
    role: Literal["user", "assistant", "operator", "tool"] = Field(
        description="Автор сообщения. user — клиент, assistant — модель, operator — сотрудник, tool — инструмент."
    )
    content: str = Field(
        description="Текст реплики в исходной истории до суммаризации."
    )
    count_tokens: int = Field(
        description="Оценка размера сообщения или число токенов ответа по данным провайдера."
    )
    id_message_external: str | None = Field(
        description="Идентификатор отправителя для защиты от повторной доставки. Может отсутствовать."
    )
    datetime_created: datetime = Field(
        description="Время сохранения сообщения с указанием часового пояса."
    )
