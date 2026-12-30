from http import HTTPStatus

from fastapi import Request
from fastapi.responses import JSONResponse


async def handle_exception_chat_not_found(
    request: Request, exception: Exception
) -> JSONResponse:
    """Возвращает одинаковый ответ для отсутствующего чата и чата другого владельца."""
    return JSONResponse(
        status_code=HTTPStatus.NOT_FOUND,
        content={"detail": "Chat not found"},
    )


async def handle_exception_chat_conflict(
    request: Request, exception: Exception
) -> JSONResponse:
    """Передаёт клиенту причину конфликта при отправке сообщения."""
    return JSONResponse(
        status_code=HTTPStatus.CONFLICT,
        content={"detail": str(exception)},
    )


async def handle_exception_request_too_large(
    request: Request, exception: Exception
) -> JSONResponse:
    """Сообщает о превышении бюджета входных токенов без текста сообщения."""
    return JSONResponse(
        status_code=HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
        content={"detail": "Input token budget exceeded"},
    )


async def handle_exception_value_error(
    request: Request, exception: Exception
) -> JSONResponse:
    """Скрывает внутренние подробности остальных ошибок входных данных."""
    return JSONResponse(
        status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
        content={"detail": "Invalid chat input"},
    )
