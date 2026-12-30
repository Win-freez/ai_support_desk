import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from src.applications.llm.generate_text import GenerateText
from src.ioc.settings import LLMSettings
from src.main import application
from src.repositories.llm.base.dto import LLMResponse
from src.repositories.llm.base.errors import (
    EmptyLLMResponseError,
    LLMAccessError,
    LLMBillingError,
    LLMInvalidResponseError,
    LLMProviderError,
    LLMRateLimitError,
    LLMRequestError,
)
from src.repositories.llm.online.settings import (
    ApiMode,
    InstructionRole,
    OpenAIClientSettings,
)

pytestmark = pytest.mark.usefixtures("offline_tokenizer")


@dataclass
class Endpoint:
    url: str = ""
    status: int = 200
    reply: dict[str, object] = field(default_factory=dict)
    requests: list[tuple[str, dict[str, object]]] = field(default_factory=list)


@pytest.fixture
def endpoint() -> Iterator[Endpoint]:
    api = Endpoint()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            api.requests.append((self.path, payload))
            self.send_response(api.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("X-Request-ID", "req-42")
            self.send_header("Retry-After", "12")
            self.end_headers()
            self.wfile.write(json.dumps(api.reply).encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        api.url = f"http://127.0.0.1:{server.server_port}/v1"
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            yield api
        finally:
            server.shutdown()
            thread.join()


async def generate(
    api: Endpoint,
    mode: ApiMode = "chat_completions",
    *,
    limit: int = 32,
    role: InstructionRole = "system",
) -> LLMResponse:
    settings = OpenAIClientSettings(
        base_url=api.url,
        api_key="test-key",
        max_retries=0,
        api_mode=mode,
        instruction_role=role,
    )
    llm = LLMSettings(
        model="example",
        max_input_tokens=256,
        max_output_tokens=64,
        temperature=None,
        top_p=None,
    )
    async with application(llm, settings) as container, container() as request:
        scenario = await request.get(GenerateText)
        return await scenario.run("Hi", system_prompt="Short", max_output_tokens=limit)


def chat_reply() -> dict[str, object]:
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 1,
        "model": "example-v2",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": "Hello"},
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12},
    }


@pytest.mark.parametrize("role", ["system", "developer"])
async def test_chat_completion(endpoint: Endpoint, role: InstructionRole) -> None:
    endpoint.reply = chat_reply()
    result = await generate(endpoint, role=role)
    assert result == LLMResponse("Hello", "example-v2", "stop", 10, 2, 12)
    assert endpoint.requests == [
        (
            "/v1/chat/completions",
            {
                "model": "example",
                "max_completion_tokens": 32,
                "messages": [
                    {"role": role, "content": "Short"},
                    {"role": "user", "content": "Hi"},
                ],
            },
        )
    ]


@pytest.mark.parametrize(
    ("reason", "finish"),
    [
        (None, "stop"),
        ("max_output_tokens", "length"),
        ("content_filter", "content_filter"),
    ],
)
async def test_responses(endpoint: Endpoint, reason: str | None, finish: str) -> None:
    endpoint.reply = {
        "id": "resp-1",
        "object": "response",
        "created_at": 1,
        "model": "example-v2",
        "status": "incomplete" if reason else "completed",
        "error": None,
        "incomplete_details": {"reason": reason} if reason else None,
        "output": [
            {
                "id": "msg-1",
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [
                    {"type": "output_text", "text": "Hello", "annotations": []}
                ],
            }
        ],
        "usage": {
            "input_tokens": 10,
            "output_tokens": 2,
            "total_tokens": 12,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
        },
    }
    result = await generate(endpoint, "responses")
    assert result == LLMResponse("Hello", "example-v2", finish, 10, 2, 12)
    assert endpoint.requests == [
        (
            "/v1/responses",
            {
                "model": "example",
                "input": "Hi",
                "instructions": "Short",
                "store": False,
                "max_output_tokens": 32,
            },
        )
    ]


async def test_responses_rejects_small_limit_before_http(endpoint: Endpoint) -> None:
    with pytest.raises(LLMRequestError):
        await generate(endpoint, "responses", limit=15)
    assert endpoint.requests == []


@pytest.mark.parametrize(
    ("status", "code", "error_type"),
    [
        (400, "bad_request", LLMRequestError),
        (401, "bad_key", LLMAccessError),
        (403, "denied", LLMAccessError),
        (402, "payment_required", LLMBillingError),
        (429, "insufficient_quota", LLMBillingError),
        (429, "rate_limit", LLMRateLimitError),
        (503, "unavailable", LLMProviderError),
    ],
)
async def test_provider_error_diagnostics(
    endpoint: Endpoint, status: int, code: str, error_type: type[LLMProviderError]
) -> None:
    endpoint.status = status
    endpoint.reply = {"error": {"code": code, "type": "api_error", "message": "failed"}}
    with pytest.raises(error_type) as caught:
        await generate(endpoint)
    error = caught.value
    assert type(error) is error_type
    assert (error.status_code, error.provider_code) == (status, code)
    assert (error.request_id, error.retry_after) == ("req-42", "12")


async def test_empty_choices(endpoint: Endpoint) -> None:
    endpoint.reply = {**chat_reply(), "choices": []}
    with pytest.raises(EmptyLLMResponseError) as caught:
        await generate(endpoint)
    assert caught.value.request_id == "req-42"


async def test_invalid_usage(endpoint: Endpoint) -> None:
    endpoint.reply = {
        **chat_reply(),
        "usage": {"prompt_tokens": -1, "completion_tokens": 2, "total_tokens": 1},
    }
    with pytest.raises(LLMInvalidResponseError):
        await generate(endpoint)


async def test_sampling_and_default_limit_without_instructions(
    endpoint: Endpoint,
) -> None:
    endpoint.reply = chat_reply()
    llm = LLMSettings(model="example", max_output_tokens=48, temperature=0.1, top_p=0.8)
    settings = OpenAIClientSettings(
        base_url=endpoint.url, api_key="test-key", max_retries=0
    )
    async with application(llm, settings) as container, container() as request:
        scenario = await request.get(GenerateText)
        await scenario.run("Hi")
    assert endpoint.requests == [
        (
            "/v1/chat/completions",
            {
                "model": "example",
                "messages": [{"role": "user", "content": "Hi"}],
                "max_completion_tokens": 48,
                "temperature": 0.1,
                "top_p": 0.8,
            },
        )
    ]


async def test_responses_failure_with_http_success(endpoint: Endpoint) -> None:
    endpoint.reply = {
        "id": "resp-1",
        "object": "response",
        "created_at": 1,
        "model": "example-v2",
        "status": "failed",
        "output": [],
        "usage": None,
        "error": {"code": "server_error", "message": "failed"},
    }
    with pytest.raises(LLMProviderError) as caught:
        await generate(endpoint, "responses")
    assert caught.value.provider_code == "server_error"
    assert caught.value.status_code == 200
    assert caught.value.request_id == "req-42"


async def test_quota_in_error_type(endpoint: Endpoint) -> None:
    endpoint.status = 429
    endpoint.reply = {
        "error": {"type": "insufficient_quota", "code": None, "message": "quota"}
    }
    with pytest.raises(LLMBillingError):
        await generate(endpoint)


def test_invalid_client_settings() -> None:
    with pytest.raises(ValueError):
        OpenAIClientSettings(base_url=" ", api_key="test-key")
    with pytest.raises(ValueError):
        OpenAIClientSettings(base_url="http://localhost", api_key=" ")
    with pytest.raises(ValueError):
        OpenAIClientSettings(
            base_url="http://localhost", api_key="test-key", max_concurrent_requests=0
        )
