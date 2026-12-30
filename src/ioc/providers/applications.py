from dishka import Provider, Scope, provide

from src.applications.llm.generate_text import ApplicationTextGenerate
from src.domains.llm.service import DomainLLM
from src.ioc.settings import SettingsLLM


class ProviderApplications(Provider):
    @provide(scope=Scope.REQUEST)
    def get_application_text_generate(
        self, service: DomainLLM, settings: SettingsLLM
    ) -> ApplicationTextGenerate:
        return ApplicationTextGenerate(
            service,
            model=settings.model,
            temperature=settings.temperature,
            top_p=settings.top_p,
        )
