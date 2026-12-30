# LLM Client Implementation Plan

> Архивный документ о первой версии LLM-клиента. Текущая структура и пример вызова описаны в [README](../../../README.md).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Создать асинхронный OpenAI-compatible LLM-клиент с предварительным ограничением входных токенов, лимитом ответа и производственными настройками HTTP.

**Architecture:** `llm_client.py` содержит настройки, результат, ошибки и обёртку над `AsyncOpenAI.chat.completions`. `tiktoken` проверяет длину запроса до сети, SDK обеспечивает retry/timeout, семафор ограничивает параллельные вызовы.

**Tech Stack:** Python 3.12, openai 3.66+, tiktoken, Ruff, mypy, pre-commit.

**Spec:** `docs/superpowers/specs/2026-12-10-llm-client-design.md`

## Global Constraints

- Сохранить асинхронный подход и настраиваемый `base_url` из текущего `main.py`.
- Не логировать API-ключ, prompt или содержимое ответа.
- Не создавать постоянные тестовые файлы: в проекте нет существующих тестов.
- Не выполнять Git-коммиты без отдельного запроса пользователя.

## Review Focus

- Пустые prompt, model, base_url и API key должны отклоняться до HTTP; сценарий валидации в Task 1.
- Превышение входного лимита должно вызывать `InputTokenLimitExceeded` без HTTP; сценарий с локальным счётчиком запросов в Task 1.
- Per-call лимит ответа должен быть положительным и не превышать `settings.max_output_tokens`; сценарий валидации в Task 1.
- Пустой `choices` или `content=None` должен вызывать `EmptyLLMResponseError`; mock-сценарий в Task 1.
- Сетевые ошибки и retry остаются ошибками официального SDK; успешный mock-запрос должен подтвердить передачу timeout/retry/limits и корректное закрытие клиента.

---

### Task 1: Асинхронный LLM-клиент

**Files:**
- Create: `llm_client.py`
- Modify: `main.py`
- Modify: `pyproject.toml`
- Modify: `uv.lock`

**Interfaces:**
- Consumes: `AsyncOpenAI`, Chat Completions API, `tiktoken.Encoding`.
- Produces: `LLMSettings(model: str, max_input_tokens: int = 8192, max_output_tokens: int = 1024, temperature: float = 0.2, top_p: float = 1.0, timeout_seconds: float = 60.0, max_retries: int = 2, max_concurrent_requests: int = 10)`.
- Produces: `LLMResponse` с полями `content`, `model`, `finish_reason`, `prompt_tokens`, `completion_tokens`, `total_tokens`.
- Produces: `LLMClient(base_url: str, api_key: str, settings: LLMSettings)` с `count_tokens(text: str) -> int`, `generate(prompt: str, *, system_prompt: str | None = None, max_output_tokens: int | None = None) -> LLMResponse`, `close() -> None` и async context manager.
- Produces: `InputTokenLimitExceeded` и `EmptyLLMResponseError`.

- [x] **Step 1: Зафиксировать failing check**

Выполнить одноразовый `uv run python -c 'from llm_client import LLMClient'` и подтвердить `ModuleNotFoundError`, поскольку модуль ещё не создан.

- [x] **Step 2: Добавить токенизатор**

Выполнить `uv add tiktoken`; отдельная зависимость нужна для проверки входного лимита до оплачиваемого HTTP-запроса.

- [x] **Step 3: Реализовать настройки и публичные типы**

Создать frozen/slots dataclass `LLMSettings` с валидацией диапазонов в `__post_init__`, frozen/slots `LLMResponse` и две специальные ошибки. Значения по умолчанию зафиксированы в Interfaces.

- [x] **Step 4: Реализовать клиент**

В `LLMClient` проверить `base_url` и `api_key`, создать `AsyncOpenAI(timeout=settings.timeout_seconds, max_retries=settings.max_retries)`, выбрать encoding модели с fallback `o200k_base` и создать семафор. Подсчёт chat-токенов включает служебные overhead-токены; special tokens в пользовательском тексте разрешены как текст.

`generate` валидирует аргументы, проверяет входной лимит, вызывает не-streaming `chat.completions.create` с `max_completion_tokens`, temperature/top_p и семафором. Возвращает usage без логирования содержимого. `close` и `__aexit__` закрывают HTTP-клиент.

Упростить `main.py` до точки входа без дублирования класса и недопустимого `await` в `__init__`.

- [x] **Step 5: Проверить валидацию и предельные случаи**

Запустить одноразовые Python assertions: невалидные настройки, пустой prompt, лимит per-call, превышение input limit без HTTP, пустой ответ через mock SDK. Ожидание: все assertions проходят.

- [x] **Step 6: Проверить реальный HTTP-вызов локально**

Поднять в одноразовом сценарии локальный HTTP-сервер, принять `POST /v1/chat/completions`, проверить JSON с model/messages/max_completion_tokens и вернуть OpenAI-compatible JSON с usage. Выполнить `LLMClient.generate` через `AsyncOpenAI`, проверить `LLMResponse`, затем закрыть клиент. Внешний API и реальный ключ не использовать.

- [x] **Step 7: Запустить стандартные проверки**

Run: `uv run --frozen ruff check . && uv run --frozen ruff format --check . && uv run --frozen mypy . && uv run --frozen pre-commit run --all-files`
Expected: все команды завершаются с exit code 0.
