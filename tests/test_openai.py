import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from src.applications.llm.generate_text import ApplicationTextGenerate
from src.ioc.settings import SettingsLLM
from src.main import create_application
from src.repositories.llm.base.dtos import DTOResponseLLM
from src.repositories.llm.base.exceptions import (
    ExceptionLLMAccess,
    ExceptionLLMBilling,
    ExceptionLLMProvider,
    ExceptionLLMRateLimit,
    ExceptionLLMRequest,
    ExceptionLLMResponseEmpty,
    ExceptionLLMResponseInvalid,
)
from src.repositories.llm.online.settings import (
    ModeAPI,
    RoleInstruction,
    SettingsClientOpenAI,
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
    mode: ModeAPI = "chat_completions",
    *,
    limit: int = 32,
    role: RoleInstruction = "system",
) -> DTOResponseLLM:
    settings = SettingsClientOpenAI(
        url_base=api.url,
        key_api="test-key",
        limit_retries=0,
        mode_api=mode,
        role_instruction=role,
    )
    llm = SettingsLLM(
        model="example",
        limit_tokens_input=256,
        limit_tokens_output=64,
        temperature=None,
        top_p=None,
    )
    async with create_application(llm, settings) as container, container() as request:
        scenario = await request.get(ApplicationTextGenerate)
        return await scenario.run(
            "Hi", prompt_system="Short", limit_tokens_output=limit
        )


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
async def test_chat_completion(endpoint: Endpoint, role: RoleInstruction) -> None:
    endpoint.reply = chat_reply()
    result = await generate(endpoint, role=role)
    assert result == DTOResponseLLM("Hello", "example-v2", "stop", 10, 2, 12)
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
    assert result == DTOResponseLLM("Hello", "example-v2", finish, 10, 2, 12)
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
    with pytest.raises(ExceptionLLMRequest):
        await generate(endpoint, "responses", limit=15)
    assert endpoint.requests == []


@pytest.mark.parametrize(
    ("status", "code", "type_error"),
    [
        (400, "bad_request", ExceptionLLMRequest),
        (401, "bad_key", ExceptionLLMAccess),
        (403, "denied", ExceptionLLMAccess),
        (402, "payment_required", ExceptionLLMBilling),
        (429, "insufficient_quota", ExceptionLLMBilling),
        (429, "rate_limit", ExceptionLLMRateLimit),
        (503, "unavailable", ExceptionLLMProvider),
    ],
)
async def test_provider_error_diagnostics(
    endpoint: Endpoint, status: int, code: str, type_error: type[ExceptionLLMProvider]
) -> None:
    endpoint.status = status
    endpoint.reply = {"error": {"code": code, "type": "api_error", "message": "failed"}}
    with pytest.raises(type_error) as caught:
        await generate(endpoint)
    error = caught.value
    assert type(error) is type_error
    assert (error.status_code, error.code_provider) == (status, code)
    assert (error.id_request, error.retry_after) == ("req-42", "12")


async def test_empty_choices(endpoint: Endpoint) -> None:
    endpoint.reply = {**chat_reply(), "choices": []}
    with pytest.raises(ExceptionLLMResponseEmpty) as caught:
        await generate(endpoint)
    assert caught.value.id_request == "req-42"


async def test_invalid_usage(endpoint: Endpoint) -> None:
    endpoint.reply = {
        **chat_reply(),
        "usage": {"prompt_tokens": -1, "completion_tokens": 2, "total_tokens": 1},
    }
    with pytest.raises(ExceptionLLMResponseInvalid):
        await generate(endpoint)


async def test_sampling_and_default_limit_without_instructions(
    endpoint: Endpoint,
) -> None:
    endpoint.reply = chat_reply()
    llm = SettingsLLM(
        model="example", limit_tokens_output=48, temperature=0.1, top_p=0.8
    )
    settings = SettingsClientOpenAI(
        url_base=endpoint.url, key_api="test-key", limit_retries=0
    )
    async with create_application(llm, settings) as container, container() as request:
        scenario = await request.get(ApplicationTextGenerate)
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
    with pytest.raises(ExceptionLLMProvider) as caught:
        await generate(endpoint, "responses")
    assert caught.value.code_provider == "server_error"
    assert caught.value.status_code == 200
    assert caught.value.id_request == "req-42"


async def test_quota_in_error_type(endpoint: Endpoint) -> None:
    endpoint.status = 429
    endpoint.reply = {
        "error": {"type": "insufficient_quota", "code": None, "message": "quota"}
    }
    with pytest.raises(ExceptionLLMBilling):
        await generate(endpoint)


def test_invalid_client_settings() -> None:
    with pytest.raises(ValueError):
        SettingsClientOpenAI(url_base=" ", key_api="test-key")
    with pytest.raises(ValueError):
        SettingsClientOpenAI(url_base="http://localhost", key_api=" ")
    with pytest.raises(ValueError):
        SettingsClientOpenAI(
            url_base="http://localhost", key_api="test-key", limit_requests_concurrent=0
        )


@pytest.mark.parametrize("mode", ["chat_completions", "responses"])
async def test_history_keeps_roles_and_instructions_separate(
    endpoint: Endpoint, mode: ModeAPI
) -> None:
    from src.repositories.llm.base.dtos import DTOMessageLLM

    endpoint.reply = (
        chat_reply()
        if mode == "chat_completions"
        else {
            "id": "r1",
            "object": "response",
            "model": "example",
            "status": "completed",
            "error": None,
            "usage": None,
            "output": [
                {
                    "id": "m1",
                    "type": "message",
                    "role": "assistant",
                    "status": "completed",
                    "content": [
                        {"type": "output_text", "text": "Hello", "annotations": []}
                    ],
                }
            ],
        }
    )
    settings = SettingsClientOpenAI(
        url_base=endpoint.url, key_api="test-key", mode_api=mode
    )
    async with (
        create_application(SettingsLLM(model="example"), settings) as container,
        container() as scope,
    ):
        scenario = await scope.get(ApplicationTextGenerate)
        history = (
            DTOMessageLLM("user", "Question"),
            DTOMessageLLM("assistant", "Answer"),
        )
        await scenario.run("More", history=history, prompt_system="Help")
    body = endpoint.requests[0][1]
    expected = [
        {"role": "user", "content": "Question"},
        {"role": "assistant", "content": "Answer"},
        {"role": "user", "content": "More"},
    ]
    if mode == "responses":
        assert body["instructions"] == "Help"
        assert body["input"] == expected
    else:
        assert body["messages"] == [{"role": "system", "content": "Help"}, *expected]


@pytest.mark.usefixtures("database")
async def test_chat_replays_only_its_own_memory_after_restart(
    endpoint: Endpoint,
) -> None:
    from src.applications.chats import (
        ApplicationChatCreate,
        ApplicationChatProcess,
        ApplicationMessageSend,
        DTOMessageIncoming,
    )
    from src.ioc.settings import SettingsChats
    from src.main import create_application_chats
    from src.repositories.memory_chat.base.repository import RepositoryMemoryChatBase

    settings = SettingsChats(is_demo=False, debounce_seconds=0)
    llm = SettingsLLM(model="example", limit_tokens_input=4000)
    client = SettingsClientOpenAI(
        url_base=endpoint.url, key_api="test-key", limit_retries=0
    )
    endpoint.reply = chat_reply()
    async with (
        create_application_chats(settings, llm, client) as container,
        container() as scope,
    ):
        create = await scope.get(ApplicationChatCreate)
        send = await scope.get(ApplicationMessageSend)
        process = await scope.get(ApplicationChatProcess)
        chat = await create.run("alice")
        other = await create.run("alice")
        for text in ("browser: Safari " + "x" * 1050, "followup " + "y" * 1050):
            await send.run(DTOMessageIncoming("alice", chat.id, text))
            assert await process.run()
        endpoint.reply = {
            **chat_reply(),
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {
                        "role": "assistant",
                        "content": json.dumps(
                            {
                                "summary": "Browser issue",
                                "facts": [
                                    {
                                        "key": "browser",
                                        "value": "Safari",
                                        "seq_source": 1,
                                    }
                                ],
                            }
                        ),
                    },
                }
            ],
        }
        assert await process.run()
        memory = await scope.get(RepositoryMemoryChatBase)
        saved = await memory.get_memory("alice", chat.id)
        assert saved.seq_summarized == 2 and saved.facts[0].value == "Safari"
    endpoint.reply = chat_reply()
    async with (
        create_application_chats(settings, llm, client) as container,
        container() as scope,
    ):
        send = await scope.get(ApplicationMessageSend)
        process = await scope.get(ApplicationChatProcess)
        for current in (chat, other):
            await send.run(DTOMessageIncoming("alice", current.id, "next"))
            assert await process.run()
        old_messages = endpoint.requests[-2][1]["messages"]
        assert isinstance(old_messages, list)
        assert (
            "Safari" in old_messages[1]["content"] and old_messages[1]["role"] == "user"
        )
        assert "x" * 500 not in json.dumps(old_messages)
        assert "followup" in old_messages[2]["content"]
        assert old_messages[-1] == {"role": "user", "content": "next"}
        assert "Safari" not in json.dumps(endpoint.requests[-1])
