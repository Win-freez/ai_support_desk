import asyncio

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

router = APIRouter(route_class=DishkaRoute)


@router.get(
    "/healthcheck",
    summary="Проверить доступность API и PostgreSQL",
    response_description="API может обратиться к базе. Ответ содержит status=ok и режим demo или live.",
    responses={
        503: {
            "description": "Сервису не удалось выполнить проверочный запрос к PostgreSQL."
        }
    },
)
async def healthcheck(
    request: Request, engine: FromDishka[AsyncEngine]
) -> dict[str, str]:
    """Проверяет доступность базы данных без авторизации.

    Воркер запускается отдельно. Во время его остановки API продолжает принимать
    сообщения, а ответы остаются в очереди. Проверка не обращается к модели.
    """
    try:
        async with asyncio.timeout(3), engine.connect() as connection:
            await connection.execute(select(1))
    except (TimeoutError, OSError, SQLAlchemyError):
        raise HTTPException(503, "Database unavailable") from None
    return {"status": "ok", "mode": "demo" if request.app.state.is_demo else "live"}
