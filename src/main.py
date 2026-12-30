import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from dishka import AsyncContainer
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI

from src.adapters.fastapi.healthcheck.routers import router as router_healthcheck
from src.adapters.fastapi.lifespan import lifespan
from src.adapters.fastapi.v1.chats import router as router_chats
from src.domains.chats.exceptions import (
    ExceptionChatConflict,
    ExceptionChatNotFound,
    ExceptionRequestTooLarge,
)
from src.ioc.container import create_container, create_container_chats
from src.ioc.settings import SettingsChats, SettingsLLM
from src.repositories.llm.online.settings import SettingsClientOpenAI
from src.utils.fastapi.handlers import (
    handle_exception_chat_conflict,
    handle_exception_chat_not_found,
    handle_exception_request_too_large,
    handle_exception_value_error,
)


@asynccontextmanager
async def create_application(
    settings: SettingsLLM, settings_client: SettingsClientOpenAI
) -> AsyncIterator[AsyncContainer]:
    """Keep one root container for the lifetime of the application."""
    container = create_container(settings, settings_client)
    try:
        yield container
    finally:
        await container.close()


@asynccontextmanager
async def create_application_chats(
    settings: SettingsChats,
    llm: SettingsLLM | None = None,
    client: SettingsClientOpenAI | None = None,
) -> AsyncIterator[AsyncContainer]:
    container = create_container_chats(settings, llm, client)
    try:
        yield container
    finally:
        await container.close()


def create_app() -> FastAPI:
    settings = SettingsChats()
    keys = settings.get_keys_api()
    client = None
    llm = None
    if not settings.is_demo:
        llm = SettingsLLM()
        mode = os.getenv("OPENAI_API_MODE", "chat_completions")
        if mode not in ("chat_completions", "responses"):
            raise ValueError("Invalid OPENAI_API_MODE")
        client = SettingsClientOpenAI(
            url_base=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            key_api=os.environ["OPENAI_API_KEY"],
            mode_api="responses" if mode == "responses" else "chat_completions",
        )
    container = create_container_chats(settings, llm, client)

    app = FastAPI(title="AI Support Desk", lifespan=lifespan)
    app.state.keys = keys
    app.state.is_demo = settings.is_demo
    app.include_router(router_healthcheck)
    app.include_router(router_chats)
    setup_dishka(container, app)

    app.add_exception_handler(ExceptionChatNotFound, handle_exception_chat_not_found)
    app.add_exception_handler(ExceptionChatConflict, handle_exception_chat_conflict)
    app.add_exception_handler(
        ExceptionRequestTooLarge, handle_exception_request_too_large
    )
    app.add_exception_handler(ValueError, handle_exception_value_error)

    return app
