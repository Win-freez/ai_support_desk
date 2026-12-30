from dishka import Provider, Scope, provide

from src.domains.llm.service import DomainLLM
from src.ioc.settings import SettingsLLM
from src.repositories.llm.base.repository import CounterTokensBase, RepositoryLLMBase


class ProviderDomains(Provider):
    @provide(scope=Scope.REQUEST)
    def get_domain_llm(
        self,
        repository: RepositoryLLMBase,
        counter: CounterTokensBase,
        settings: SettingsLLM,
    ) -> DomainLLM:
        return DomainLLM(
            repository,
            counter,
            limit_tokens_input=settings.limit_tokens_input,
            limit_tokens_output=settings.limit_tokens_output,
        )
