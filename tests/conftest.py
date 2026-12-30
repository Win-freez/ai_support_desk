import os

import pytest
import tiktoken


class OfflineEncoding:
    def encode(self, text: str, *, disallowed_special: tuple[()]) -> bytes:
        return text.encode()


@pytest.fixture
def offline_tokenizer(monkeypatch: pytest.MonkeyPatch) -> None:
    # No vocabulary downloads. One byte per token distinguishes system and developer.
    monkeypatch.setattr(tiktoken, "encoding_for_model", lambda model: OfflineEncoding())


@pytest.fixture(autouse=True)
def clear_llm_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in os.environ.copy():
        if name.upper().startswith("LLM_"):
            monkeypatch.delenv(name)
