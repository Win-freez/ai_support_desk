from fastapi import APIRouter, HTTPException, Request

router = APIRouter()


@router.get(
    "/healthcheck",
    summary="Проверить работу фоновых обработчиков",
    response_description="Обработчики запущены. Ответ содержит `status=ok` и текущий `mode`.",
    responses={
        503: {"description": "Хотя бы один фоновый обработчик завершил работу."}
    },
)
async def healthcheck(request: Request) -> dict[str, str]:
    """Проверяет, что задачи обработки чатов продолжают работать. Авторизация не требуется.

    Поле `mode` принимает значение `demo` для локальной имитации ответов
    или `live` для подключённой модели. Проверка не обращается к PostgreSQL
    или провайдеру модели и не подтверждает их доступность.
    """
    if not request.app.state.worker.is_running:
        raise HTTPException(503, "Worker unavailable")
    return {"status": "ok", "mode": "demo" if request.app.state.is_demo else "live"}
