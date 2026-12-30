import pytest

from src.applications.llm.generate_text import ApplicationTextGenerate
from src.domains.llm.exceptions import ExceptionLimitTokensInput
from src.domains.llm.service import DomainLLM
from src.ioc.settings import SettingsLLM
from src.repositories.llm.base.dtos import DTORequestLLM, DTOResponseLLM
from src.repositories.llm.base.repository import CounterTokensBase, RepositoryLLMBase


class RepositoryLLMRecording(RepositoryLLMBase):
    def __init__(self) -> None:
        self.requests: list[DTORequestLLM] = []

    async def generate(self, request: DTORequestLLM) -> DTOResponseLLM:
        self.requests.append(request)
        return DTOResponseLLM("Done", request.model, "stop", None, None, None)


class CounterCharacters(CounterTokensBase):
    def count_tokens_request(self, request: DTORequestLLM) -> int:
        return len(request.prompt) + len(request.prompt_system or "")


@pytest.fixture
def repository() -> RepositoryLLMRecording:
    return RepositoryLLMRecording()


@pytest.fixture
def generate_text(repository: RepositoryLLMRecording) -> ApplicationTextGenerate:
    settings = SettingsLLM(
        model="example",
        limit_tokens_input=5,
        limit_tokens_output=32,
        temperature=0.1,
        top_p=None,
    )
    service = DomainLLM(
        repository,
        CounterCharacters(),
        limit_tokens_input=settings.limit_tokens_input,
        limit_tokens_output=settings.limit_tokens_output,
    )
    return ApplicationTextGenerate(
        service,
        model=settings.model,
        temperature=settings.temperature,
        top_p=settings.top_p,
    )


@pytest.mark.parametrize(("limit", "expected"), [(None, 32), (1, 1), (32, 32)])
async def test_exact_input_limit_and_output_override(
    generate_text: ApplicationTextGenerate,
    repository: RepositoryLLMRecording,
    limit: int | None,
    expected: int,
) -> None:
    result = await generate_text.run(
        "abc", prompt_system="de", limit_tokens_output=limit
    )
    assert result.content == "Done"
    assert repository.requests == [
        DTORequestLLM("example", "abc", "de", expected, 0.1, None)
    ]


async def test_rejects_excess_tokens_before_generation(
    generate_text: ApplicationTextGenerate, repository: RepositoryLLMRecording
) -> None:
    with pytest.raises(ExceptionLimitTokensInput) as caught:
        await generate_text.run("abc", prompt_system="def")
    assert (caught.value.count_tokens_actual, caught.value.limit_tokens) == (6, 5)
    assert repository.requests == []


@pytest.mark.parametrize(
    ("prompt", "prompt_system", "limit"),
    [
        ("  ", None, 1),
        ("abc", "\n ", 1),
        ("abc", None, 0),
        ("abc", None, -1),
        ("abc", None, 33),
    ],
)
async def test_invalid_requests_never_reach_repository(
    generate_text: ApplicationTextGenerate,
    repository: RepositoryLLMRecording,
    prompt: str,
    prompt_system: str | None,
    limit: int,
) -> None:
    with pytest.raises(ValueError):
        await generate_text.run(
            prompt, prompt_system=prompt_system, limit_tokens_output=limit
        )
    assert repository.requests == []


def test_settings_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "  example ")
    monkeypatch.setenv("LLM_MAX_INPUT_TOKENS", "100")
    monkeypatch.setenv("LLM_TEMPERATURE", "null")
    monkeypatch.setenv("LLM_TOP_P", "null")
    settings = SettingsLLM()
    assert settings.model == "example"
    assert settings.limit_tokens_input == 100
    assert settings.temperature is None and settings.top_p is None


def test_invalid_settings() -> None:
    with pytest.raises(ValueError):
        SettingsLLM(model=" ")
    with pytest.raises(ValueError):
        SettingsLLM(model="example", limit_tokens_input=0)
    with pytest.raises(ValueError):
        SettingsLLM(model="example", limit_tokens_output=-1)
