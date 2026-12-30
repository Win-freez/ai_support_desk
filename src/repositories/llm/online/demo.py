"""Offline demo. No SDK requests or tokenizer downloads."""

import json

from src.repositories.llm.base.dtos import DTORequestLLM, DTOResponseLLM
from src.repositories.llm.base.repository import CounterTokensBase, RepositoryLLMBase


class CounterTokensDemo(CounterTokensBase):
    def count_tokens_request(self, request: DTORequestLLM) -> int:
        return (
            3
            + len((request.prompt_system or "").encode())
            + sum(
                4 + len(message.role) + len(message.content.encode())
                for message in request.messages
            )
        )


class RepositoryLLMDemo(RepositoryLLMBase):
    async def generate(self, request: DTORequestLLM) -> DTOResponseLLM:
        if request.prompt_system and request.prompt_system.startswith("Обнови сводку"):
            data = json.loads(request.prompt)
            seq = data["messages"][-1]["seq"]
            content = json.dumps(
                {"summary": f"Демо. Обработано сообщений: {seq}", "facts": []},
                ensure_ascii=False,
            )
        else:
            content = f"Демо. Сообщений в контексте: {len(request.history)}. Получено: {request.prompt[:200]}"
        return DTOResponseLLM(content, request.model, "stop", None, None, None)
