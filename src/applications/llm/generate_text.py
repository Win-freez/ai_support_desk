from src.domains.llm.service import LLMService
from src.repositories.llm.base.dto import LLMRequest, LLMResponse
from src.utils.fastapi.application import Application


class GenerateText(Application[str, LLMResponse]):
    def __init__(
        self,
        service: LLMService,
        *,
        model: str,
        temperature: float | None,
        top_p: float | None,
    ) -> None:
        self._service = service
        self._model = model
        self._temperature = temperature
        self._top_p = top_p

    async def run(
        self,
        prompt: str,
        *,
        system_prompt: str | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        request = LLMRequest(
            model=self._model,
            prompt=prompt,
            system_prompt=system_prompt,
            max_output_tokens=(
                self._service.max_output_tokens
                if max_output_tokens is None
                else max_output_tokens
            ),
            temperature=self._temperature,
            top_p=self._top_p,
        )
        return await self._service.generate(request)
