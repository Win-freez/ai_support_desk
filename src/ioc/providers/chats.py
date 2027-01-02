import asyncio
from collections.abc import AsyncIterator

from dishka import AsyncContainer, Provider, Scope, from_context, provide
from sqlalchemy import Table
from sqlalchemy.ext.asyncio import AsyncEngine

from src.adapters.workers.chats import WorkerChats
from src.applications.chats import (
    ApplicationChatCreate,
    ApplicationChatGet,
    ApplicationChatGetList,
    ApplicationChatProcess,
    ApplicationChatSummarize,
    ApplicationMessageGetList,
    ApplicationMessageSend,
    ApplicationReplyGenerate,
    ApplicationReplyRetry,
)
from src.domains.chats.builder_context import BuilderContext
from src.domains.chats.dtos import DTOPolicyChat
from src.domains.chats.policy_context import PolicyContextChat
from src.domains.chats.service import DomainChats
from src.ioc.settings import SettingsChats, SettingsLLM
from src.repositories.chats.base.repository import (
    RepositoryChatsBase,
    RepositoryJobsChatBase,
)
from src.repositories.chats.postgres.jobs import RepositoryJobsChatPostgres
from src.repositories.chats.postgres.models import Chat, JobChat
from src.repositories.chats.postgres.outbox import OutboxChatPostgres
from src.repositories.chats.postgres.repository import RepositoryChatsPostgres
from src.repositories.llm.base.repository import CounterTokensBase, RepositoryLLMBase
from src.repositories.llm.online.demo import CounterTokensDemo, RepositoryLLMDemo
from src.repositories.memory_chat.base.repository import RepositoryMemoryChatBase
from src.repositories.memory_chat.postgres.repository import (
    RepositoryMemoryChatPostgres,
)
from src.repositories.messages_chat.base.repository import RepositoryMessagesChatBase
from src.repositories.messages_chat.postgres.repository import (
    RepositoryMessagesChatPostgres,
)
from src.utils.postgres.database import create_engine_db
from src.utils.postgres.settings import SettingsPostgres


class ProviderDemo(Provider):
    scope = Scope.APP
    settings_llm = from_context(provides=SettingsLLM)
    repository = provide(RepositoryLLMDemo, provides=RepositoryLLMBase)
    counter = provide(CounterTokensDemo, provides=CounterTokensBase)


class ProviderChats(Provider):
    scope = Scope.APP
    settings = from_context(provides=SettingsChats)

    @provide
    def get_worker_chats(
        self,
        container: AsyncContainer,
        settings: SettingsChats,
    ) -> WorkerChats:
        return WorkerChats(container, settings.workers, settings.interval_poll_seconds)

    @provide
    def get_settings_postgres(self) -> SettingsPostgres:
        return SettingsPostgres()

    @provide
    async def get_engine_db(
        self, settings_postgres: SettingsPostgres
    ) -> AsyncIterator[AsyncEngine]:
        async with create_engine_db(settings_postgres) as engine:
            # Check connectivity during startup, without retaining a connection.
            async with asyncio.timeout(10), engine.connect():
                pass
            yield engine

    @provide
    def get_policy_chat(
        self, settings: SettingsChats, llm: SettingsLLM
    ) -> DTOPolicyChat:
        budget = (
            min(
                llm.limit_tokens_input,
                settings.window_context - llm.limit_tokens_output,
            )
            - settings.margin_safety
        )
        if budget <= 0:
            raise ValueError(
                "No input budget left after reserving output and safety margin"
            )
        return DTOPolicyChat(
            budget=budget,
            debounce_seconds=settings.debounce_seconds,
            timeout_batch_seconds=settings.timeout_batch_seconds,
            threshold_summary=settings.threshold_summary,
            threshold_summary_priority=settings.threshold_summary_priority,
            ratio_budget_memory=settings.ratio_budget_memory,
            limit_history=settings.limit_history,
        )

    policy_context = provide(PolicyContextChat)
    builder_context = provide(BuilderContext)
    chats = provide(RepositoryChatsPostgres, provides=RepositoryChatsBase)

    @provide
    def get_table_chats(self) -> Table:
        """Связь с таблицей владельцев без импортов между репозиториями."""
        return Chat.metadata.tables[Chat.__tablename__]

    jobs = provide(RepositoryJobsChatPostgres, provides=RepositoryJobsChatBase)

    @provide
    def get_messages_chat(
        self, engine: AsyncEngine, table_chats: Table
    ) -> RepositoryMessagesChatBase:
        return RepositoryMessagesChatPostgres(engine, table_chats, OutboxChatPostgres())

    @provide
    def get_memory_chat(
        self, engine: AsyncEngine, table_chats: Table
    ) -> RepositoryMemoryChatBase:
        return RepositoryMemoryChatPostgres(
            engine, table_chats, JobChat.metadata.tables[JobChat.__tablename__]
        )

    service = provide(DomainChats, scope=Scope.REQUEST)
    create = provide(ApplicationChatCreate, scope=Scope.REQUEST)
    get = provide(ApplicationChatGet, scope=Scope.REQUEST)
    listing = provide(ApplicationChatGetList, scope=Scope.REQUEST)
    history = provide(ApplicationMessageGetList, scope=Scope.REQUEST)
    retry = provide(ApplicationReplyRetry, scope=Scope.REQUEST)
    send = provide(ApplicationMessageSend, scope=Scope.REQUEST)
    reply = provide(ApplicationReplyGenerate, scope=Scope.REQUEST)
    summarize = provide(ApplicationChatSummarize, scope=Scope.REQUEST)
    process = provide(ApplicationChatProcess, scope=Scope.REQUEST)
