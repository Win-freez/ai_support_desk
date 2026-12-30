# AI Support Desk

Асинхронная генерация текста через OpenAI-совместимые Chat Completions и Responses.
Точка входа для Python — `src.main.create_application`. Пакеты FastAPI и Kafka зарезервированы
для входящего транспорта. HTTP-сервер и подписчики пока не запускаются.

## Установка и проверка

Запускайте команды из корня проекта с Python 3.12 и uv.

```sh
uv sync --frozen
uv run --frozen pytest
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen mypy .
```

Тесты поднимают временный сервер на `127.0.0.1` и используют локальную замену
словаря токенизатора. Для них не нужны ключ и доступ к внешнему API.

## Разовая генерация из Python без базы данных

Задайте `LLM_MODEL`, `OPENAI_BASE_URL` (включая путь API, например `/v1`) и
`OPENAI_API_KEY` в окружении. Пример отправляет реальный запрос выбранному провайдеру.

```python
import asyncio
import os

from src.applications.llm.generate_text import ApplicationTextGenerate
from src.ioc.settings import SettingsLLM
from src.main import create_application
from src.repositories.llm.online.settings import SettingsClientOpenAI


async def main() -> None:
    client = SettingsClientOpenAI(
        url_base=os.environ["OPENAI_BASE_URL"],
        key_api=os.environ["OPENAI_API_KEY"],
        mode_api="chat_completions",
    )
    async with create_application(SettingsLLM(), client) as container:
        async with container() as request:
            generate = await request.get(ApplicationTextGenerate)
            result = await generate.run("Как проверить статус обращения?")
            print(result.content)


if __name__ == "__main__":
    asyncio.run(main())
```

Открывайте `create_application(...)` один раз на время работы сервиса. Dishka разделяет
HTTP-клиент, репозиторий, семафор и токенизатор между запросами. Для каждого
запроса открывайте `container()`. В нём создаются доменный сервис и сценарий.
При выходе из `create_application(...)` контейнер закрывает клиент, в том числе при исключении.

[SettingsLLM](src/ioc/settings.py) читает переменные `LLM_*`.
По умолчанию вход ограничен 8192 токенами, ответ — 1024 токенами.
Значение `null` в `LLM_TEMPERATURE` или `LLM_TOP_P` исключает параметр из запроса.
[SettingsClientOpenAI](src/repositories/llm/online/settings.py) принимает параметры
подключения явно. Для Responses укажите `mode_api="responses"` и лимит ответа от 16 токенов.

## Где вносить изменения

| Задача | Модуль |
| --- | --- |
| Сборка запроса и вызов домена | [ApplicationTextGenerate.run](src/applications/llm/generate_text.py) |
| Проверка промптов и лимитов до HTTP | [DomainLLM](src/domains/llm/service.py) |
| Контракты, DTO и ошибки репозитория | [repositories/llm/base](src/repositories/llm/base/) |
| Отправка запроса, оценка токенов, разбор ответов и ошибок OpenAI | [repositories/llm/online](src/repositories/llm/online/) |
| Общая токенизация и базовый класс Application | [utils](src/utils/) |
| Сборка и время жизни зависимостей | [ioc](src/ioc/) |

Подсчёт входных токенов — локальная оценка. Для неизвестных моделей применяется
`o200k_base`. Фактический расход возвращается в `DTOResponseLLM`, если он есть в ответе.

## Переход со старой структуры

Код перенесён из `ai_support_desk` в `src`. Вместо `build_llm_use_case()` и
`GenerateTextUseCase.execute()` используйте `request.get(ApplicationTextGenerate)` и `run()`.
Типы `DTORequestLLM` и `DTOResponseLLM` находятся в `src.repositories.llm.base.dtos`,
ошибки провайдера — в `src.repositories.llm.base.exceptions`,
`ExceptionLimitTokensInput` — в `src.domains.llm.exceptions`.
Правила зависимостей описаны в [AGENTS.md](AGENTS.md) и проверяются
[архитектурными тестами](tests/test_architecture.py).
