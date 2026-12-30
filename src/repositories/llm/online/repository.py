import asyncio
import logging

from openai import AsyncOpenAI, OpenAIError, omit
from openai.types.chat import ChatCompletionMessageParam
from openai.types.responses import ResponseInputParam

from src.repositories.llm.base.dtos import DTORequestLLM, DTOResponseLLM
from src.repositories.llm.base.exceptions import ExceptionLLMRequest
from src.repositories.llm.base.repository import RepositoryLLMBase
from src.repositories.llm.online.mapper_error import MapperErrorOpenAI
from src.repositories.llm.online.mapper_response import (
    MapperResponseOpenAI,
    ResponseRaw,
)
from src.repositories.llm.online.settings import SettingsClientOpenAI

logger = logging.getLogger(__name__)


class RepositoryLLMOpenAI(RepositoryLLMBase):
    def __init__(self, client: AsyncOpenAI, settings: SettingsClientOpenAI) -> None:
        self._client = client
        self._settings = settings
        self._semaphore = asyncio.Semaphore(settings.limit_requests_concurrent)

    async def generate(self, request: DTORequestLLM) -> DTOResponseLLM:
        try:
            async with self._semaphore:
                response_raw = await self._send_request(request)
        except OpenAIError as error:
            raise MapperErrorOpenAI.map(error) from error

        response = MapperResponseOpenAI(response_raw).map(self._settings.mode_api)
        logger.info(
            "LLM request completed: model=%s prompt_tokens=%s "
            "completion_tokens=%s total_tokens=%s",
            response.model,
            response.tokens_prompt,
            response.tokens_completion,
            response.tokens_total,
        )
        return response

    async def _send_request(self, request: DTORequestLLM) -> ResponseRaw:
        temperature = request.temperature if request.temperature is not None else omit
        top_p = request.top_p if request.top_p is not None else omit
        if self._settings.mode_api == "responses":
            if request.limit_tokens_output < 16:
                raise ExceptionLLMRequest(
                    "Responses requires at least 16 output tokens"
                )
            inputs: ResponseInputParam = [
                {"role": message.role, "content": message.content}
                for message in request.messages
            ]
            return await self._client.responses.with_raw_response.create(
                model=request.model,
                instructions=request.prompt_system
                if request.prompt_system is not None
                else omit,
                input=inputs if request.history else request.prompt,
                max_output_tokens=request.limit_tokens_output,
                temperature=temperature,
                top_p=top_p,
                store=False,
            )

        messages: list[ChatCompletionMessageParam] = []
        if request.prompt_system is not None:
            if self._settings.role_instruction_effective == "developer":
                messages.append({"role": "developer", "content": request.prompt_system})
            else:
                messages.append({"role": "system", "content": request.prompt_system})
        for message in request.messages:
            if message.role == "assistant":
                messages.append({"role": "assistant", "content": message.content})
            else:
                messages.append({"role": "user", "content": message.content})
        return await self._client.chat.completions.with_raw_response.create(
            model=request.model,
            messages=messages,
            max_completion_tokens=request.limit_tokens_output,
            temperature=temperature,
            top_p=top_p,
        )
