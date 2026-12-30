from dishka import Provider, Scope, provide

from src.domains.llm.service import LLMService
from src.ioc.settings import LLMSettings
from src.repositories.llm.base.abc import LLMRepository, TokenCounter


class DomainProvider(Provider):
    @provide(scope=Scope.REQUEST)
    def llm_service(
        self, repository: LLMRepository, counter: TokenCounter, settings: LLMSettings
    ) -> LLMService:
        return LLMService(
            repository,
            counter,
            max_input_tokens=settings.max_input_tokens,
            max_output_tokens=settings.max_output_tokens,
        )
