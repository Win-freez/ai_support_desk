import asyncio
import logging

from openai import AsyncOpenAI, OpenAIError, omit
from openai.types.chat import ChatCompletionMessageParam

from src.repositories.llm.base.abc import LLMRepository
from src.repositories.llm.base.dto import LLMRequest, LLMResponse
from src.repositories.llm.base.errors import LLMRequestError
from src.repositories.llm.online.error_mapper import map_openai_error
from src.repositories.llm.online.response_mapper import RawResponse, map_response
from src.repositories.llm.online.settings import OpenAIClientSettings

logger = logging.getLogger(__name__)


class OpenAILLMRepository(LLMRepository):
    def __init__(self, client: AsyncOpenAI, settings: OpenAIClientSettings) -> None:
        self._client = client
        self._settings = settings
        self._semaphore = asyncio.Semaphore(settings.max_concurrent_requests)

    async def generate(self, request: LLMRequest) -> LLMResponse:
        try:
            async with self._semaphore:
                raw_response = await self._send_request(request)
        except OpenAIError as error:
            raise map_openai_error(error) from error

        response = map_response(raw_response, self._settings.api_mode)
        logger.info(
            "LLM request completed: model=%s prompt_tokens=%s "
            "completion_tokens=%s total_tokens=%s",
            response.model,
            response.prompt_tokens,
            response.completion_tokens,
            response.total_tokens,
        )
        return response

    async def _send_request(self, request: LLMRequest) -> RawResponse:
        temperature = request.temperature if request.temperature is not None else omit
        top_p = request.top_p if request.top_p is not None else omit
        if self._settings.api_mode == "responses":
            if request.max_output_tokens < 16:
                raise LLMRequestError("Responses requires at least 16 output tokens")
            return await self._client.responses.with_raw_response.create(
                model=request.model,
                instructions=request.system_prompt
                if request.system_prompt is not None
                else omit,
                input=request.prompt,
                max_output_tokens=request.max_output_tokens,
                temperature=temperature,
                top_p=top_p,
                store=False,
            )

        messages: list[ChatCompletionMessageParam] = []
        if request.system_prompt is not None:
            if self._settings.effective_instruction_role == "developer":
                messages.append({"role": "developer", "content": request.system_prompt})
            else:
                messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})
        return await self._client.chat.completions.with_raw_response.create(
            model=request.model,
            messages=messages,
            max_completion_tokens=request.max_output_tokens,
            temperature=temperature,
            top_p=top_p,
        )
