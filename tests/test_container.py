import pytest
from openai import AsyncOpenAI

from src.applications.llm.generate_text import ApplicationTextGenerate
from src.domains.llm.exceptions import ExceptionLimitTokensInput
from src.ioc.settings import SettingsLLM
from src.main import create_application
from src.repositories.llm.base.repository import RepositoryLLMBase
from src.repositories.llm.online.settings import ModeAPI, SettingsClientOpenAI


@pytest.mark.usefixtures("offline_tokenizer")
@pytest.mark.parametrize(
    ("mode", "expected_tokens"), [("chat_completions", 23), ("responses", 26)]
)
async def test_container_shares_and_closes_client(
    mode: ModeAPI,
    expected_tokens: int,
) -> None:
    llm = SettingsLLM(model="example", limit_tokens_input=1)
    settings_client = SettingsClientOpenAI(
        url_base="http://127.0.0.1:1/v1",
        key_api="test-key",
        mode_api=mode,
    )
    async with create_application(llm, settings_client) as container:
        client = await container.get(AsyncOpenAI)
        async with container() as first:
            repository = await first.get(RepositoryLLMBase)
            scenario = await first.get(ApplicationTextGenerate)
            with pytest.raises(ExceptionLimitTokensInput) as caught:
                await scenario.run("a", prompt_system="b")
            assert caught.value.count_tokens_actual == expected_tokens
        assert not client.is_closed()
        async with container() as second:
            assert await second.get(RepositoryLLMBase) is repository
            assert await second.get(ApplicationTextGenerate) is not scenario
    assert client.is_closed()


async def test_client_closed_on_error() -> None:
    settings = SettingsClientOpenAI(
        url_base="http://127.0.0.1:1/v1", key_api="test-key"
    )
    with pytest.raises(RuntimeError, match="abort"):
        async with create_application(
            SettingsLLM(model="example"), settings
        ) as container:
            client = await container.get(AsyncOpenAI)
            raise RuntimeError("abort")
    assert client.is_closed()


@pytest.mark.usefixtures("offline_tokenizer")
async def test_history_counts_against_limit() -> None:
    from src.repositories.llm.base.dtos import DTOMessageLLM

    settings = SettingsClientOpenAI(url_base="http://127.0.0.1:1/v1", key_api="test")
    async with (
        create_application(
            SettingsLLM(model="example", limit_tokens_input=33), settings
        ) as container,
        container() as scope,
    ):
        scenario = await scope.get(ApplicationTextGenerate)
        with pytest.raises(ExceptionLimitTokensInput) as caught:
            await scenario.run(
                "a",
                history=(DTOMessageLLM("user", "x"), DTOMessageLLM("assistant", "y")),
            )
        assert caught.value.count_tokens_actual == 35
