from typing import Annotated
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, HTTPException, Path, Query

from src.adapters.fastapi.dependencies import Owner
from src.adapters.fastapi.v1.chats.schemas import (
    BodyRequestChatCreate,
    BodyRequestMessageCreate,
    ResponseChat,
    ResponseMessage,
)
from src.applications.chats import (
    ApplicationChatCreate,
    ApplicationChatGet,
    ApplicationChatGetList,
    ApplicationMessageGetList,
    ApplicationMessageSend,
    ApplicationReplyRetry,
    DTOMessageIncoming,
)
from src.repositories.messages_chat.base.dtos import DTOMessage

router = APIRouter(
    prefix="/v1/chats",
    tags=["Chats"],
    route_class=DishkaRoute,
    responses={401: {"description": "Bearer-токен отсутствует или недействителен."}},
)

IdChat = Annotated[UUID, Path(description="Идентификатор чата из поля `id`.")]
CHAT_NOT_FOUND = {"description": "Чат не существует или принадлежит другому владельцу."}


@router.post(
    "",
    status_code=201,
    summary="Создать чат",
    response_description="Новый чат со статусом `ready` и версией 0.",
)
async def create_chat(
    owner: Owner, body: BodyRequestChatCreate, action: FromDishka[ApplicationChatCreate]
) -> ResponseChat:
    """Создаёт для владельца токена чат с пустой историей и отдельной памятью.

    Передайте `{}`, чтобы использовать название «Новый чат». Каждый вызов создаёт
    новый чат, даже при совпадении названий. Сохраните `id` для отправки сообщений.
    Если название пустое или состоит из пробелов, сервис вернёт 422.
    """
    return ResponseChat.create_from_chat(await action.run(owner, body.title))


@router.get(
    "",
    summary="Получить список своих чатов",
    response_description="Страница чатов в порядке убывания времени обновления.",
)
async def get_chats(
    owner: Owner,
    action: FromDishka[ApplicationChatGetList],
    limit: Annotated[
        int, Query(description="Число чатов на странице, от 1 до 100.")
    ] = 50,
    offset: Annotated[
        int,
        Query(description="Сколько чатов пропустить. Укажите 0 для первой страницы."),
    ] = 0,
) -> list[ResponseChat]:
    """Возвращает только чаты владельца токена, начиная с недавно обновлённых.

    Чтобы получить следующую страницу, увеличьте `offset` на число полученных
    чатов. Если на странице нет чатов, сервис вернёт пустой массив.
    Историю выбранного чата можно прочитать через `GET /v1/chats/{id_chat}/messages`.
    """
    return [
        ResponseChat.create_from_chat(chat)
        for chat in await action.run(owner, limit=limit, offset=offset)
    ]


@router.get(
    "/{id_chat}",
    summary="Проверить состояние чата",
    response_description="Название, состояние ответа, версия и время обновления чата.",
    responses={404: CHAT_NOT_FOUND},
)
async def get_chat(
    owner: Owner, id_chat: IdChat, action: FromDishka[ApplicationChatGet]
) -> ResponseChat:
    """Позволяет следить за обработкой сообщений без загрузки всей переписки.

    - `pending` — сервис собирает серию сообщений или готовит ответ.
    - `ready` — все сообщения обработаны либо чат ещё пуст.
    - `failed` — попытки исчерпаны. Повторите генерацию через `POST /v1/chats/{id_chat}/retry`.

    Когда `version` увеличится, запросите сообщения после последнего известного `seq`.
    """
    return ResponseChat.create_from_chat(await action.run((owner, id_chat)))


@router.get(
    "/{id_chat}/messages",
    response_model=list[ResponseMessage],
    summary="Прочитать историю чата",
    response_description="Сообщения по возрастанию `seq`. Если новых записей нет, вернётся `[]`.",
    responses={404: CHAT_NOT_FOUND},
)
async def get_messages(
    owner: Owner,
    id_chat: IdChat,
    action: FromDishka[ApplicationMessageGetList],
    after: Annotated[
        int,
        Query(
            description="Номер последней прочитанной записи. Укажите 0 для чтения с начала чата."
        ),
    ] = 0,
    limit: Annotated[
        int, Query(description="Число сообщений на странице, от 1 до 200.")
    ] = 100,
) -> list[DTOMessage]:
    """Возвращает исходные сообщения пользователя и ответы в порядке сохранения.

    Для следующей страницы передайте в `after` значение `seq` последней записи.
    Например, `after=12` вернёт сообщения с `seq` больше 12. Поле `role` указывает
    автора, а `content` содержит текст. Даже после создания сводки для модели
    в истории остаются исходные сообщения.
    """
    return await action.run((owner, id_chat), after=after, limit=limit)


@router.post(
    "/{id_chat}/messages",
    status_code=202,
    response_model=ResponseMessage,
    summary="Отправить сообщение в чат",
    response_description="Сохранённое сообщение пользователя с его `id` и порядковым номером `seq`.",
    responses={
        404: CHAT_NOT_FOUND,
        409: {
            "description": (
                "Внешний ID уже занят другим текстом, серия заполнена или чат изменился "
                "одновременно с отправкой. Проверьте историю перед повтором."
            )
        },
        413: {
            "description": "Сообщение или ожидающая серия превышает бюджет токенов. Сократите текст или дождитесь ответа."
        },
    },
)
async def send_message(
    owner: Owner,
    id_chat: IdChat,
    body: BodyRequestMessageCreate,
    action: FromDishka[ApplicationMessageSend],
) -> DTOMessage:
    """Сохраняет сообщение и планирует генерацию ответа в фоне.

    **202** подтверждает приём. Сервис объединяет до 32 быстрых реплик в один
    запрос к модели. По умолчанию он ждёт паузу в 2 секунды, максимум 10 секунд
    с начала серии. Каждая реплика остаётся отдельной записью в истории.

    Чтобы прочитать ответ, запросите `GET /v1/chats/{id_chat}/messages` с `after`,
    равным полученному `seq`. Ответ модели появится с ролью `assistant`.

    При повторе с тем же `id_message_external` и тем же текстом сервис вернёт
    исходную запись без повторной генерации. Без внешнего ID каждый вызов
    создаёт отдельное сообщение.
    """
    return await action.run(
        DTOMessageIncoming(owner, id_chat, body.content, body.id_message_external)
    )


@router.post(
    "/{id_chat}/retry",
    status_code=202,
    summary="Повторить генерацию после ошибки",
    response_description="Задание принято. В поле `status` возвращается `pending`.",
    responses={
        404: CHAT_NOT_FOUND,
        409: {"description": "У чата нет ответа в состоянии `failed`."},
    },
)
async def retry_reply(
    owner: Owner, id_chat: IdChat, action: FromDishka[ApplicationReplyRetry]
) -> dict[str, str]:
    """Заново ставит в очередь ответ на уже сохранённые сообщения чата со статусом `failed`.

    Повторно отправлять текст не нужно. Сервис сбрасывает счётчик попыток.
    Если повторить запрос, пока ответ готовится, сервис вернёт 409.
    Проверяйте состояние через `GET /v1/chats/{id_chat}`, затем прочитайте историю.
    """
    if not await action.run((owner, id_chat)):
        raise HTTPException(409, "No failed reply to retry")
    return {"status": "pending"}
