import pytest

from src.applications.llm.generate_text import GenerateText
from src.domains.llm.service import InputTokenLimitExceeded, LLMService
from src.ioc.settings import LLMSettings
from src.repositories.llm.base.abc import LLMRepository, TokenCounter
from src.repositories.llm.base.dto import LLMRequest, LLMResponse


class RecordingRepository(LLMRepository):
    def __init__(self) -> None:
        self.requests: list[LLMRequest] = []

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        return LLMResponse("Done", request.model, "stop", None, None, None)


class CharacterCounter(TokenCounter):
    def count_request_tokens(self, request: LLMRequest) -> int:
        return len(request.prompt) + len(request.system_prompt or "")


@pytest.fixture
def repository() -> RecordingRepository:
    return RecordingRepository()


@pytest.fixture
def generate_text(repository: RecordingRepository) -> GenerateText:
    settings = LLMSettings(
        model="example",
        max_input_tokens=5,
        max_output_tokens=32,
        temperature=0.1,
        top_p=None,
    )
    service = LLMService(
        repository,
        CharacterCounter(),
        max_input_tokens=settings.max_input_tokens,
        max_output_tokens=settings.max_output_tokens,
    )
    return GenerateText(
        service,
        model=settings.model,
        temperature=settings.temperature,
        top_p=settings.top_p,
    )


@pytest.mark.parametrize(("limit", "expected"), [(None, 32), (1, 1), (32, 32)])
async def test_exact_input_limit_and_output_override(
    generate_text: GenerateText,
    repository: RecordingRepository,
    limit: int | None,
    expected: int,
) -> None:
    result = await generate_text.run("abc", system_prompt="de", max_output_tokens=limit)
    assert result.content == "Done"
    assert repository.requests == [
        LLMRequest("example", "abc", "de", expected, 0.1, None)
    ]


async def test_rejects_excess_tokens_before_generation(
    generate_text: GenerateText, repository: RecordingRepository
) -> None:
    with pytest.raises(InputTokenLimitExceeded) as caught:
        await generate_text.run("abc", system_prompt="def")
    assert (caught.value.actual_tokens, caught.value.token_limit) == (6, 5)
    assert repository.requests == []


@pytest.mark.parametrize(
    ("prompt", "system_prompt", "limit"),
    [
        ("  ", None, 1),
        ("abc", "\n ", 1),
        ("abc", None, 0),
        ("abc", None, -1),
        ("abc", None, 33),
    ],
)
async def test_invalid_requests_never_reach_repository(
    generate_text: GenerateText,
    repository: RecordingRepository,
    prompt: str,
    system_prompt: str | None,
    limit: int,
) -> None:
    with pytest.raises(ValueError):
        await generate_text.run(
            prompt, system_prompt=system_prompt, max_output_tokens=limit
        )
    assert repository.requests == []


def test_settings_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "  example ")
    monkeypatch.setenv("LLM_MAX_INPUT_TOKENS", "100")
    monkeypatch.setenv("LLM_TEMPERATURE", "null")
    monkeypatch.setenv("LLM_TOP_P", "null")
    settings = LLMSettings()
    assert settings.model == "example"
    assert settings.max_input_tokens == 100
    assert settings.temperature is None and settings.top_p is None


def test_invalid_settings() -> None:
    with pytest.raises(ValueError):
        LLMSettings(model=" ")
    with pytest.raises(ValueError):
        LLMSettings(model="example", max_input_tokens=0)
    with pytest.raises(ValueError):
        LLMSettings(model="example", max_output_tokens=-1)
