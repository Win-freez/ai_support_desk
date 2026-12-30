import pytest
from openai import AsyncOpenAI

from src.applications.llm.generate_text import GenerateText
from src.domains.llm.service import InputTokenLimitExceeded
from src.ioc.settings import LLMSettings
from src.main import application
from src.repositories.llm.base.abc import LLMRepository
from src.repositories.llm.online.settings import ApiMode, OpenAIClientSettings


@pytest.mark.usefixtures("offline_tokenizer")
@pytest.mark.parametrize(
    ("mode", "expected_tokens"), [("chat_completions", 23), ("responses", 26)]
)
async def test_container_shares_and_closes_client(
    mode: ApiMode,
    expected_tokens: int,
) -> None:
    llm = LLMSettings(model="example", max_input_tokens=1)
    client_settings = OpenAIClientSettings(
        base_url="http://127.0.0.1:1/v1",
        api_key="test-key",
        api_mode=mode,
    )
    async with application(llm, client_settings) as container:
        client = await container.get(AsyncOpenAI)
        async with container() as first:
            repository = await first.get(LLMRepository)
            scenario = await first.get(GenerateText)
            with pytest.raises(InputTokenLimitExceeded) as caught:
                await scenario.run("a", system_prompt="b")
            assert caught.value.actual_tokens == expected_tokens
        assert not client.is_closed()
        async with container() as second:
            assert await second.get(LLMRepository) is repository
            assert await second.get(GenerateText) is not scenario
    assert client.is_closed()


async def test_client_closed_on_error() -> None:
    settings = OpenAIClientSettings(
        base_url="http://127.0.0.1:1/v1", api_key="test-key"
    )
    with pytest.raises(RuntimeError, match="abort"):
        async with application(LLMSettings(model="example"), settings) as container:
            client = await container.get(AsyncOpenAI)
            raise RuntimeError("abort")
    assert client.is_closed()
