from dishka import Provider, Scope, provide

from src.applications.llm.generate_text import GenerateText
from src.domains.llm.service import LLMService
from src.ioc.settings import LLMSettings


class ApplicationProvider(Provider):
    @provide(scope=Scope.REQUEST)
    def generate_text(self, service: LLMService, settings: LLMSettings) -> GenerateText:
        return GenerateText(
            service,
            model=settings.model,
            temperature=settings.temperature,
            top_p=settings.top_p,
        )
