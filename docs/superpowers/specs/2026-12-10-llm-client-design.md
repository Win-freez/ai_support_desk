# Асинхронный LLM-клиент

## Назначение

Асинхронный клиент для OpenAI-compatible Chat Completions API с ограничением стоимости и потребления ресурсов, разделённый по правилам чистой архитектуры.

## Слои

- `ai_support_desk/domain` содержит неизменяемые `LLMRequest` и `LLMResponse`; внешние зависимости отсутствуют.
- `ai_support_desk/application` содержит `LLMSettings` в `settings.py`, ошибки, порты `LLMProvider` и `TokenCounter`, а также `GenerateTextUseCase`. Настройки используют `pydantic-settings`, поддерживают переменные окружения с префиксом `LLM_` и неизменяемы после создания. Сценарий проверяет аргументы и входной лимит до вызова провайдера.
- `ai_support_desk/adapters` содержит `OpenAILLMProvider`, `OpenAIClientSettings` и `TiktokenTokenCounter`. Адаптеры зависят от внутренних слоёв и реализуют их порты.
- `main.py` является композиционным корнем: собирает сценарий из настроек, провайдера и счётчика токенов.

Зависимости направлены внутрь. Домен ничего не знает о приложении и адаптерах; приложение не импортирует OpenAI SDK или `tiktoken`.

## Поведение

- `GenerateTextUseCase.execute` принимает prompt, необязательный system prompt и per-call лимит ответа.
- Входной лимит проверяется через порт `TokenCounter` до сетевого запроса; превышение вызывает `InputTokenLimitExceeded`.
- `OpenAILLMProvider` передаёт `max_completion_tokens`, temperature/top_p, ограничивает параллелизм семафором и использует timeout/retry официального SDK.
- `OpenAIClientSettings.api_key` исключён из repr. Логируются только модель и количество токенов.
- Пустой ответ вызывает `EmptyLLMResponseError` на границе адаптера.
- `OpenAILLMProvider` поддерживает `close` и асинхронный контекстный менеджер.

## Ограничения

- Для неизвестных моделей `TiktokenTokenCounter` использует `o200k_base`; для сторонних провайдеров результат является оценкой.
- Streaming, function calling, кеширование, circuit breaker и внешние метрики не входят в текущую итерацию.
- Постоянные тестовые файлы не создаются, поскольку в проекте нет существующего тестового набора.

## Проверка

Одноразовые сценарии проверяют валидацию, запрет обратных зависимостей, отказ до HTTP при превышении лимита и полный запрос через локальный OpenAI-compatible mock-сервер. Затем запускаются Ruff, mypy и pre-commit.
