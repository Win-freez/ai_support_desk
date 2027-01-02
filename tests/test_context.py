from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.domains.chats.builder_context import BuilderContext
from src.domains.chats.enums import StrategyContextChat
from src.domains.chats.exceptions import (
    ExceptionMemoryInvalid,
    ExceptionRequestTooLarge,
)
from src.domains.chats.memory import MemoryConversation
from src.domains.chats.policy_context import PolicyContextChat
from src.ioc.providers.chats import ProviderChats
from src.ioc.settings import SettingsChats, SettingsLLM
from src.main import create_application_chats
from src.repositories.memory_chat.base.dtos import DTOFact, DTOMemory
from src.repositories.messages_chat.base.dtos import DTOMessage

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def create_builder(budget: int, limit_history: int = 128) -> BuilderContext:
    settings = ProviderChats().get_policy_chat(
        SettingsChats(margin_safety=0, limit_history=limit_history),
        SettingsLLM(model="demo", limit_tokens_input=budget),
    )
    return BuilderContext(PolicyContextChat(settings))


def message(seq: int, content: str) -> DTOMessage:
    return DTOMessage(
        uuid4(), uuid4(), seq, "user" if seq % 2 else "assistant", content, 1, None, NOW
    )


def test_selects_only_complete_recent_turns() -> None:
    history = [
        message(1, "old"),
        message(2, "reply"),
        message(3, "abc"),
        message(4, "def"),
    ]
    builder = create_builder(10)
    result = builder.build(
        history,
        "last",
        DTOMemory(),
        lambda prompt, history: len(prompt) + sum(len(text) for _, text in history),
    )
    assert result.history == (("user", "abc"), ("assistant", "def"))
    assert result.count_tokens == 10
    assert result.has_history_dropped
    assert result.strategy is StrategyContextChat.SUMMARIZE_BEFORE_REPLY
    with pytest.raises(ExceptionRequestTooLarge):
        builder.build([], "x" * 11, DTOMemory(), lambda p, h: len(p))


def test_memory_keeps_current_prompt_and_source() -> None:
    memory = DTOMemory("prior", (DTOFact("browser", "Safari", 1, NOW),), 2, 1)
    result = create_builder(500).build(
        [message(3, "test"), message(4, "ok")],
        "now",
        memory,
        lambda p, h: len(p) + sum(len(text) for _, text in h),
    )
    assert result.history[0][0] == "user"
    assert "prior" in result.history[0][1] and "Safari" in result.history[0][1]
    assert result.history[-1] == ("assistant", "ok")


def test_memory_replaces_corrected_fact_and_rejects_bad_sources() -> None:
    old = DTOMemory("prior", (DTOFact("browser", "Safari", 1, NOW),), 2, 1)
    batch = [message(3, "Chrome"), message(4, "ok")]
    reply = '{"summary":"now Chrome","facts":[{"key":"browser","value":"Chrome","seq_source":3}]}'
    memory = MemoryConversation(old)
    updated = memory.apply_summary(reply, batch).snapshot
    assert updated.facts == (DTOFact("browser", "Chrome", 3, NOW),)
    assert updated.seq_summarized == 4 and updated.version == 2
    for invalid in (
        "oops",
        "{}",
        reply.replace(":3", ":77"),
        reply.replace(":3", ":1"),
    ):
        with pytest.raises(ExceptionMemoryInvalid):
            memory.apply_summary(invalid, batch)


def test_latest_exchange_wins_when_memory_would_displace_it() -> None:
    result = create_builder(100).build(
        [message(3, "Which browser are you using?"), message(4, "A or B?")],
        "B",
        DTOMemory("x" * 27, (), 2, 1),
        lambda prompt, history: len(prompt) + sum(len(text) for _, text in history),
    )
    assert result.history[-1] == ("assistant", "A or B?")
    assert not result.has_history_dropped
    assert result.strategy is StrategyContextChat.CONTINUE


def test_context_thresholds() -> None:
    builder = create_builder(100)
    for size, strategy in [
        (69, StrategyContextChat.CONTINUE),
        (70, StrategyContextChat.SUMMARIZE_AFTER_REPLY),
        (85, StrategyContextChat.SUMMARIZE_BEFORE_REPLY),
    ]:
        result = builder.build(
            [], "x" * size, DTOMemory(), lambda text, history: len(text)
        )
        assert result.count_tokens == size
        assert not result.has_history_dropped
        assert result.strategy is strategy


@pytest.mark.parametrize(
    ("limit_history", "text_first"), [(2, "old"), (3, "old"), (128, "x" * 100)]
)
def test_prioritizes_omitted_history_even_if_remaining_input_is_small(
    limit_history: int,
    text_first: str,
) -> None:
    messages = [
        message(1, text_first),
        message(2, "reply"),
        message(3, "a"),
        message(4, "b"),
    ]
    builder = create_builder(100, limit_history)
    context = builder.build(
        messages[-builder.limit_messages_recent :],
        "c",
        DTOMemory(),
        lambda prompt, history: len(prompt) + sum(len(text) for _, text in history),
    )
    assert context.history == (("user", "a"), ("assistant", "b"))
    assert context.count_tokens == 3
    assert context.has_history_dropped
    assert context.strategy is StrategyContextChat.SUMMARIZE_BEFORE_REPLY


def test_settings_keep_deployment_environment_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DESK_MAX_WAIT_SECONDS", "8")
    monkeypatch.setenv("DESK_CONTEXT_WINDOW", "8192")
    monkeypatch.setenv("DESK_SAFETY_MARGIN", "250")
    monkeypatch.setenv("LLM_MODEL", "example")
    monkeypatch.setenv("LLM_MAX_OUTPUT_TOKENS", "300")
    settings = SettingsChats()
    assert settings.timeout_batch_seconds == 8
    assert settings.window_context == 8192
    assert settings.margin_safety == 250
    assert SettingsLLM().limit_tokens_output == 300


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DESK_SUMMARY_THRESHOLD", "0"),
        ("DESK_SUMMARY_THRESHOLD", "0.85"),
        ("DESK_SUMMARY_PRIORITY_THRESHOLD", "0.69"),
        ("DESK_SUMMARY_PRIORITY_THRESHOLD", "1.01"),
        ("DESK_SUMMARY_PRIORITY_THRESHOLD", "nan"),
        ("DESK_MEMORY_BUDGET_RATIO", "-0.1"),
        ("DESK_MEMORY_BUDGET_RATIO", "1.01"),
        ("DESK_MEMORY_BUDGET_RATIO", "inf"),
        ("DESK_HISTORY_LIMIT", "0"),
        ("DESK_HISTORY_LIMIT", "1.5"),
    ],
)
def test_rejects_invalid_context_settings(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        SettingsChats()


async def test_default_context_policy() -> None:
    async with create_application_chats(SettingsChats()) as container:
        policy = await container.get(PolicyContextChat)
        assert policy.settings.limit_history == 128
        assert policy.limit_memory == 2534
        assert (
            policy.get_strategy(5375, has_history_dropped=False)
            is StrategyContextChat.CONTINUE
        )
        for count in (5376, 6527):
            assert (
                policy.get_strategy(count, has_history_dropped=False)
                is StrategyContextChat.SUMMARIZE_AFTER_REPLY
            )
        assert (
            policy.get_strategy(6528, has_history_dropped=False)
            is StrategyContextChat.SUMMARIZE_BEFORE_REPLY
        )
        assert (
            policy.get_strategy(1, has_history_dropped=True)
            is StrategyContextChat.SUMMARIZE_BEFORE_REPLY
        )


async def test_configured_context_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DESK_SUMMARY_THRESHOLD", "0.29")
    monkeypatch.setenv("DESK_SUMMARY_PRIORITY_THRESHOLD", "0.55")
    monkeypatch.setenv("DESK_MEMORY_BUDGET_RATIO", "0.29")
    monkeypatch.setenv("DESK_HISTORY_LIMIT", "15")
    async with create_application_chats(
        SettingsChats(margin_safety=0),
        SettingsLLM(model="demo", limit_tokens_input=100),
    ) as container:
        policy = await container.get(PolicyContextChat)
        assert policy.settings.limit_history == 15
        assert policy.limit_memory == 29
        assert (
            policy.get_strategy(28, has_history_dropped=False)
            is StrategyContextChat.CONTINUE
        )
        assert (
            policy.get_strategy(29, has_history_dropped=False)
            is StrategyContextChat.SUMMARIZE_AFTER_REPLY
        )
        assert (
            policy.get_strategy(55, has_history_dropped=False)
            is StrategyContextChat.SUMMARIZE_BEFORE_REPLY
        )
