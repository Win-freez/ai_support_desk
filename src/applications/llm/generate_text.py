from src.domains.llm.service import DomainLLM
from src.repositories.llm.base.dtos import DTOMessageLLM, DTORequestLLM, DTOResponseLLM
from src.utils.fastapi.application import Application


class ApplicationTextGenerate(Application[str, DTOResponseLLM]):
    def __init__(
        self,
        service: DomainLLM,
        *,
        model: str,
        temperature: float | None,
        top_p: float | None,
    ) -> None:
        self._service = service
        self._model = model
        self._temperature = temperature
        self._top_p = top_p

    def build_request(
        self,
        prompt: str,
        *,
        prompt_system: str | None = None,
        limit_tokens_output: int | None = None,
        history: tuple[DTOMessageLLM, ...] = (),
    ) -> DTORequestLLM:
        return DTORequestLLM(
            history=history,
            model=self._model,
            prompt=prompt,
            prompt_system=prompt_system,
            limit_tokens_output=(
                self._service.limit_tokens_output
                if limit_tokens_output is None
                else limit_tokens_output
            ),
            temperature=self._temperature,
            top_p=self._top_p,
        )

    def count_tokens(
        self,
        prompt: str,
        *,
        prompt_system: str | None = None,
        history: tuple[DTOMessageLLM, ...] = (),
    ) -> int:
        return self._service.count_tokens(
            self.build_request(prompt, prompt_system=prompt_system, history=history)
        )

    async def run(
        self,
        prompt: str,
        *,
        prompt_system: str | None = None,
        limit_tokens_output: int | None = None,
        history: tuple[DTOMessageLLM, ...] = (),
    ) -> DTOResponseLLM:
        request = self.build_request(
            prompt,
            prompt_system=prompt_system,
            limit_tokens_output=limit_tokens_output,
            history=history,
        )
        return await self._service.generate(request)
