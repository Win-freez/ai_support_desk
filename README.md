# AI Support Desk

Асинхронный сервис чатов на FastAPI с PostgreSQL и OpenAI-совместимыми
Chat Completions и Responses. История, сводка и факты принадлежат конкретному чату.
Два чата одного владельца имеют независимую память.

## Запуск в Docker

Из корня проекта с запущенным Docker Engine и Docker Compose выполните

```sh
docker compose up --build --wait
curl -fsS http://127.0.0.1:8000/healthcheck
```

Compose запускает PostgreSQL 17, дожидается готовности базы, применяет
`alembic upgrade head` и запускает два независимых сервиса, `api` и `worker`. Завершение
контейнера `migrate` с кодом 0 означает успех. База доступна внутри сети Compose.
API слушает только `127.0.0.1` на хосте. Порт можно изменить через `DESK_PORT`.

По умолчанию включён **деморежим**. Он возвращает текст принятого запроса и
количество сообщений в контексте, формирует тестовые сводки и считает байты для
оценки размера. Вызовов внешней модели нет. После сборки для работы демо ключ
OpenAI не требуется.

Откройте [Swagger UI](http://127.0.0.1:8000/docs), нажмите **Authorize**, укажите
`local-demo` без префикса Bearer. Создайте чат через `POST /v1/chats` с телом
`{}` и скопируйте его `id`. Тот же сценарий в терминале с curl и Python 3

```sh
api=http://127.0.0.1:8000/v1/chats
auth="Authorization: Bearer local-demo"
chat=$(curl -fsS -H "$auth" -H 'Content-Type: application/json' \
  -d '{"title":"Доступ"}' "$api" | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
curl -fsS -H "$auth" -H 'Content-Type: application/json' \
  -d '{"content":"Не могу войти","id_message_external":"m1"}' "$api/$chat/messages"
curl -fsS -H "$auth" -H 'Content-Type: application/json' \
  -d '{"content":"Ошибка 403","id_message_external":"m2"}' "$api/$chat/messages"
sleep 3
curl -fsS -H "$auth" "$api/$chat/messages"
```

В демо ожидаются две реплики пользователя и один ответ. Сообщение сохраняется
сразу, HTTP 202 подтверждает приём. Время генерации зависит от провайдера.

| Метод и путь | Назначение |
|---|---|
| `POST /v1/chats` | Создать чат с необязательным полем `title` |
| `GET /v1/chats?limit=50&offset=0` | Открыть список своих чатов |
| `GET /v1/chats/{id_chat}` | Посмотреть статус `pending`, `ready` или `failed` |
| `POST /v1/chats/{id_chat}/messages` | Передать `content` и необязательный `id_message_external` |
| `GET /v1/chats/{id_chat}/messages?after=0&limit=100` | Получить сообщения после указанного `seq` |
| `POST /v1/chats/{id_chat}/retry` | Повторить обработку после статуса `failed` |

Повторная доставка с тем же внешним ID и текстом возвращает сохранённое
сообщение. Изменённый текст с тем же ID даёт 409. Неверный ключ даёт 401,
чужой чат — 404. При превышении бюджета новой реплики или всей ожидающей
серии API отвечает 413 без обрезки. В серии помещается до 32 сообщений.

```sh
docker compose logs -f api worker
docker compose down
```

Обычная остановка сохраняет том `desk_data` с перепиской. Флаг `-v` удаляет том.

## Подключение модели

Скопируйте [.env.example](.env.example) в `.env` для Compose и измените настройки.
Для живого провайдера используйте отдельное окружение с собственным томом, например
`docker compose -p desk-live up --build --wait`. Перед первым запуском задайте
уникальный `POSTGRES_PASSWORD`. При смене пароля в уже созданной базе потребуется
обновить его и в самой PostgreSQL.

- `DESK_DEMO=false` включает реальные запросы, в том числе для создания сводок.
- `DESK_API_KEYS` содержит JSON-объект, где ключ — стабильный идентификатор
  владельца, значение — индивидуальный случайный Bearer-токен от 32 символов.
  Для каждого токена можно использовать `openssl rand -hex 32`. Пример формата
  приведён в [.env.example](.env.example).
- Задайте `LLM_MODEL`, `OPENAI_BASE_URL`, `OPENAI_API_KEY` и `OPENAI_API_MODE`
  (`chat_completions` или `responses`).
- Укажите `DESK_CONTEXT_WINDOW` для выбранной модели. По умолчанию это 16384.
  Для первого запуска реального токенизатора может потребоваться загрузка словаря.

Полные сообщения сохраняются в PostgreSQL. Для генерации и суммаризации фрагменты
переписки передаются выбранному провайдеру. Не отправляйте пароли и секреты.
Статические ключи предназначены для управляемого доступа. Демо с общим ключом
оставляйте на локальном интерфейсе.

## Как работает контекст

1. Каждая реплика получает порядковый номер в пределах чата. Задачи хранятся в PostgreSQL.
   Обработчик ждёт паузу в 2 секунды, максимум 10 секунд с начала серии.
   Настройки — `DESK_DEBOUNCE_SECONDS` и `DESK_MAX_WAIT_SECONDS`.
2. В запрос входят инструкция, архивная сводка с фактами, последние целые обмены
   репликами и текущая серия. Бюджет равен меньшему из `LLM_MAX_INPUT_TOKENS`
   и `DESK_CONTEXT_WINDOW - LLM_MAX_OUTPUT_TOKENS` за вычетом
   `DESK_SAFETY_MARGIN`. По умолчанию остаётся 7680 входных токенов.
3. По умолчанию от 70% бюджета планируется фоновая суммаризация. При заполнении
   от 85% или пропуске части истории сводка получает приоритет перед следующим
   ответом этого чата. Она обновляет факты по старым сообщениям, оставляя
   последний обмен дословно. У фактов проверяются номера исходных реплик.
   Невалидная сводка сохраняет предыдущую версию памяти. История доступна целиком
   через постраничное чтение.
4. Обработчики забирают задания через `FOR UPDATE SKIP LOCKED`. На время вызова
   модели освобождают соединение с базой. Ответ публикуется при совпадении версии
   и идентификатора захвата. Если клиент дописал сообщение, ответ пересчитывается.
   Через 5 минут с момента захвата прерванное задание можно забрать повторно.
   После трёх неудачных попыток генерации чат получает статус `failed`.

### Настройки контекста

Параметры из [примера окружения](.env.example) передаются в API и воркер.
[Политика контекста](src/domains/chats/policy_context.py) сравнивает размер
подготовленного запроса с рабочим бюджетом. Текущий ответ сохраняется вместе
с заданием сводки, если оно требуется.

| Параметр | По умолчанию | Назначение |
|---|---:|---|
| `DESK_SUMMARY_THRESHOLD` | `0.70` | Доля бюджета, начиная с которой планируется обычная сводка |
| `DESK_SUMMARY_PRIORITY_THRESHOLD` | `0.85` | Доля бюджета, начиная с которой сводка опережает следующий ответ в чате |
| `DESK_MEMORY_BUDGET_RATIO` | `0.33` | Максимальная доля бюджета для сводки с фактами, округление вниз до целых токенов |
| `DESK_HISTORY_LIMIT` | `128` | Число сообщений в странице истории, целое положительное число |

Доли должны быть больше нуля и не больше единицы. Порог приоритетной сводки
должен быть строго выше порога обычной. При бюджете 7 680 токенов предел памяти
равен 2 534 токенам. До появления настройки использовалась точная треть (2 560).

## Как сообщение превращается в ответ

1. [API](src/main.py) проверяет владельца, внешний ID и размер серии. В одной
   транзакции PostgreSQL сохраняются реплика и задание ответа в `jobs_chat`.
   Клиент получает HTTP 202. Пока воркер выключен, сообщения остаются в очереди.
2. [Воркер](src/adapters/workers/chats.py) читает `jobs_chat` напрямую из PostgreSQL.
   При запуске и после обработки задания он сразу ищет следующее. Если готовых
   заданий нет, обработчик ждёт 0,5 секунды и повторяет поиск.
3. [Планировщик](src/repositories/chats/postgres/jobs.py) захватывает один чат.
   Если назначен ответ, обычная сводка ждёт. Готовая срочная сводка в этом чате
   опережает ответ. Уже начатый вызов модели новое задание не прерывает.
4. Ответ, завершение задания и при необходимости назначение сводки фиксируются
   совместно. Старый ответ отклоняется, если изменились версия чата или захват.
   Клиент читает результат через `GET /v1/chats/{id_chat}/messages?after=...`.

В [описании очереди](docs/database.md#jobs) разобраны сроки, приоритеты, повторные
попытки, состояния и история выполнения. Redis для этой схемы не требуется.

## Запуск и остановка воркера

`DESK_WORKERS` задаёт число параллельных обработчиков **в одном процессе worker**
(от 1 до 32, по умолчанию 2). Каждый процесс получает собственный контейнер Dishka,
пул PostgreSQL и в режиме live клиент модели. Каждая итерация использует отдельную
область `REQUEST`, которая закрывается до паузы между проверками.

`DESK_POLL_INTERVAL_SECONDS` задаёт паузу в секундах после пустой проверки очереди.
Укажите положительное число, например `0.5` (по умолчанию). Чем короче пауза,
тем быстрее свободный воркер обнаружит готовое задание и тем чаще будет обращаться
к базе в простое. При двух обработчиках и паузе 0,5 секунды это примерно четыре
проверки в секунду на процесс. Срок объединения реплик задаётся отдельно.

`GET /healthcheck` проверяет API и доступность PostgreSQL. HTTP 200 возможен
при остановленном воркере. Состояние воркера смотрите отдельно.

```sh
docker compose ps -a
docker compose logs --tail 100 worker
docker compose stop worker
docker compose start worker
docker compose up -d --no-deps --scale worker=2 worker
```

Первый SIGTERM или SIGINT отменяет основную задачу воркера. Во время запуска
это прерывает инициализацию, во время работы — останавливает обработчики.
На освобождение захвата каждого прерванного задания отводится до 5 секунд.
При невозможности освободить задание остаётся срок захвата 5 минут с момента выдачи.
После остановки задач закрывается контейнер Dishka. Повторный SIGTERM
не мешает очистке. Ctrl+C во время остановки прерывает её с кодом 130,
поэтому часть заданий может ждать истечения захвата. При неожиданном завершении
обработчика процесс выходит с ошибкой, политика Compose `on-failure` запускает его снова.

## Структура базы данных

В [описании PostgreSQL](docs/database.md) разобраны все поля и связи таблиц,
индексы, срок захвата заданий, повторная доставка и конкурирующие ответы.
Здесь же приведены команды просмотра комментариев через psql.

| Таблица | Модель | Назначение |
|---|---|---|
| `chats` | [Chat](src/repositories/chats/postgres/models.py) | Владелец, версия, границы серии и состояние ответа |
| `jobs_chat` | [JobChat](src/repositories/chats/postgres/models.py) | Транзакционный outbox, расписание, захваты, повторы и история заданий |
| `messages_chat` | [MessageChat](src/repositories/messages_chat/postgres/models.py) | Упорядоченная история каждого чата |
| `memory_chat` | [MemoryChat](src/repositories/memory_chat/postgres/models.py) | Сводка и факты с указанием источника |

Общие поля `datetime_created` и `datetime_updated` определены в
[Base](src/utils/postgres/database.py). Все модели зарегистрированы в общей
метаинформации Alembic. Приложение использует асинхронные сессии SQLAlchemy.

## Настройки PostgreSQL

API, фоновые обработчики и Alembic получают параметры из
[SettingsPostgres](src/utils/postgres/settings.py). Класс читает пять обязательных
переменных окружения и формирует `DB_URL` для SQLAlchemy с драйвером `asyncpg`.
Если у вас был задан `DESK_DATABASE_URL`, перенесите его значения в эти переменные.

| Переменная | По умолчанию в Compose | Назначение |
|---|---|---|
| `POSTGRES_HOST` | `db` | Имя хоста PostgreSQL в сети приложения |
| `POSTGRES_PORT` | `5432` | Порт сервера внутри сети Compose |
| `POSTGRES_USER` | `desk` | Имя пользователя PostgreSQL |
| `POSTGRES_PASSWORD` | `desk-local` | Пароль пользователя. Демозначение подходит только для локального запуска |
| `POSTGRES_DB` | `desk` | Имя базы с таблицами чатов |

Указывайте логин и пароль в исходном виде. При сборке URL спецсимволы
экранируются автоматически. Готовый `DB_URL` содержит пароль, его нельзя
выводить в логи. В Compose значения можно задать в `.env`. Порт PostgreSQL на
хост не публикуется. Разовая генерация текста работает без этих настроек.

## Миграции и тесты

При обновлении с `0001` или `0002` сначала остановите прежние процессы API и обработки,
затем выполните `docker compose up --build --wait`. Миграция
[0002](migrations/versions/0002_jobs_chat.py) переносит назначенные ответы и сводки
из `chats` в `jobs_chat`. Миграция [0003](migrations/versions/0003_rename_summary_priority.py)
переименовывает флаг приоритета сводки в `is_summary_prioritized`. Обе миграции сохраняют данные.

В Docker полный набор тестов работает с отдельной временной PostgreSQL в памяти.
Основная база и секреты провайдера ему не нужны.

```sh
docker compose --profile test run --build --rm test
docker compose --profile test stop test-db
docker compose exec api alembic current
```

Для запуска без Docker нужны Python 3.12, uv и доступная PostgreSQL.
Экспортируйте настройки в окружение. В примере база уже создана на локальном
сервере, а пароль берётся из переменной окружения.

```sh
export POSTGRES_HOST=localhost POSTGRES_PORT=5432
export POSTGRES_USER=desk POSTGRES_DB=desk
export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:?Задайте пароль PostgreSQL}"
uv sync --frozen
uv run --frozen alembic upgrade head
uv run --frozen uvicorn src.main:create_app --factory --host 127.0.0.1
```

В другом терминале с теми же настройками базы и модели запустите воркер.

```sh
uv run --frozen python -m src.worker
```

Для локальных интеграционных тестов задайте `TEST_DATABASE_URL` для отдельной
тестовой базы с правом создавать схемы. Формат строки подключения —
`postgresql://пользователь:пароль@хост:порт/база`. Фикстура подставляет эти
параметры в `POSTGRES_*` только на время теста. Каждый тест создаёт и удаляет
свою схему. Без `TEST_DATABASE_URL` тесты PostgreSQL пропускаются.

```sh
uv run --frozen pytest -q
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen mypy .
```

Файлы миграций находятся в [migrations/versions](migrations/versions).
Новую ревизию создавайте через `uv run alembic revision -m "описание"`.
Откат начальной миграции удаляет таблицы с данными.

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
| HTTP API | [adapters/fastapi](src/adapters/fastapi/) |
| Жизненный цикл воркера | [worker.py](src/worker.py) и [WorkerChats](src/adapters/workers/chats.py) |
| Постановка и выдача заданий | [OutboxChatPostgres](src/repositories/chats/postgres/outbox.py) и [RepositoryJobsChatPostgres](src/repositories/chats/postgres/jobs.py) |
| Сценарии чата и задания | [applications/chats](src/applications/chats/) |
| Бюджет, сводка и отбор истории | [domains/chats](src/domains/chats/) |
| Хранение чатов, сообщений и сводок | [repositories](src/repositories/) |
| Сборка запроса и вызов домена | [ApplicationTextGenerate.run](src/applications/llm/generate_text.py) |
| Проверка промптов и лимитов до HTTP | [DomainLLM](src/domains/llm/service.py) |
| Контракты, DTO и ошибки репозитория | [repositories/llm/base](src/repositories/llm/base/) |
| Отправка запроса, оценка токенов, разбор ответов и ошибок OpenAI | [repositories/llm/online](src/repositories/llm/online/) |
| Общая токенизация и базовый класс Application | [utils](src/utils/) |
| Сборка и время жизни зависимостей | [ioc](src/ioc/) |

Подсчёт входных токенов — локальная оценка. Для неизвестных моделей применяется
`o200k_base`. Фактический расход возвращается в `DTOResponseLLM`, если он есть в ответе.

## Изменения имён в API

Поле названия чата по-прежнему называется `title`. В JSON сообщений теперь
используются `id_chat`, `id_message_external`, `count_tokens` и `datetime_created`.
Время обновления чата доступно как `datetime_updated`. Для защиты от дублей
при отправке сообщения ещё принимается старое имя `external_message_id`.
В ответе и Swagger используется `id_message_external`.
Имена переменных OpenAI и поля внешнего протокола сохранены.

## Переход со старой структуры

Код перенесён из `ai_support_desk` в `src`. Вместо `build_llm_use_case()` и
`GenerateTextUseCase.execute()` используйте `request.get(ApplicationTextGenerate)` и `run()`.
Типы `DTORequestLLM` и `DTOResponseLLM` находятся в `src.repositories.llm.base.dtos`,
ошибки провайдера — в `src.repositories.llm.base.exceptions`,
`ExceptionLimitTokensInput` — в `src.domains.llm.exceptions`.
Доменные исключения чатов, включая `ExceptionRequestTooLarge`, находятся
в `src.domains.chats.exceptions`.

Правила зависимостей описаны в [AGENTS.md](AGENTS.md) и проверяются
[архитектурными тестами](tests/test_architecture.py).
